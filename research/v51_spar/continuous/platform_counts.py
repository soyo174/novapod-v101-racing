"""Collect three independent official F2B workload traces between scored fixtures."""
from argparse import ArgumentParser
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import random
import sys
import time

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from platform_series import create, poll, result, save

SOURCE='76eec50346d30313d73916baf9557b0285a54f8d3408a84d6ef1e67472837d60'
PANEL='novapod-f2b-work-prep-dec02-a'


def align(reply,seed):
    game=reply['log']
    options=dict(l.split('=',1) for l in game['game_options'].splitlines() if '=' in l)
    if int(options['seed'])!=seed:
        raise ValueError('Unexpected telemetry map')
    side=next(a['index'] for a in game['agents'] if a.get('me'))
    frames=[f for f in game['frames'] if f.get('agent')==side]
    # The platform can deliver the tail of one stderr write in the next
    # frame, including splits inside a coordinate. Join physical stream
    # fragments first, then re-associate records by their own turn numbers.
    stream=''
    for frame in frames:
        fragment=frame.get('stderr','')
        if fragment.startswith(('perf ','queue ')):
            stream+='\n'
        stream+=fragment
    records={}
    for line in stream.splitlines():
        words=line.split()
        if not words or words[0] not in ('perf','queue'):
            continue
        kind=words[0]
        if len(words)!=(32 if kind=='perf' else 8):
            continue
        tick=int(words[1])
        if (tick,kind) in records and records[tick,kind]!=line:
            raise ValueError('Conflicting workload records')
        records[tick,kind]=line
    clean=deepcopy(reply)
    normal=[f for f in clean['log']['frames'] if f.get('agent')==side and f.get('stdout','').strip()]
    complete=0
    changed=0
    for tick,frame in enumerate(normal):
        if len(frame['stdout'].splitlines())!=2:
            raise ValueError('Incomplete pod commands')
        if (tick,'perf') not in records or (tick,'queue') not in records:
            break
        aligned=records[tick,'perf']+'\n'+records[tick,'queue']
        changed+=frame.get('stderr','')!=aligned
        frame['stderr']=aligned
        complete+=1
    if complete<2 or complete!=len(normal):
        raise ValueError('Insufficient telemetry')
    row=dict(seed=seed,game=game['game_id'],seat=side,turns=complete,aligned_frames=changed,map=options['map'])
    return row,clean


def main(a):
    token=a.token.read_text('utf-8-sig').strip()
    note=lambda event,**detail:print(event,detail,flush=True)
    tickets=[p for p in a.gate.glob('*.id') if not p.with_suffix('.json').exists()]
    if len(tickets)>1:
        raise ValueError('Expected at most one running official test')
    if tickets:
        ticket=tickets[0]
        seed,seat=map(int,ticket.stem.split('-'))
        reply=poll(token,int(ticket.read_text()),{'status':'running'},note)
        if reply['status']!='done':
            raise RuntimeError(reply.get('failure',reply['status']))
        row=result(reply,seat,seed,'F2B')
        records=json.loads((a.gate/'scores.json').read_bytes())
        if any((x['seed'],x['seat'])==(seed,seat) for x in records):
            raise ValueError('Duplicate official result')
        save(ticket.with_suffix('.json'),reply)
        save(a.gate/'scores.json',records+[row])
        print('Archived official fixture',ticket.stem,row['game'],flush=True)
    source=a.source.read_bytes()
    if sha256(source).hexdigest()!=SOURCE:
        raise ValueError('Different telemetry build')
    seeds=random.Random(PANEL).sample(range(1,2**31),3)
    if set(seeds)&set(json.loads((a.gate/'gate-seeds.json').read_bytes())['seeds']):
        raise ValueError('Telemetry map overlaps the official gate')
    a.out.mkdir(parents=True,exist_ok=True)
    manifest=dict(panel=PANEL,seeds=seeds,source_sha256=SOURCE,opponent='me')
    if (a.out/'manifest.json').exists() and json.loads((a.out/'manifest.json').read_bytes())!=manifest:
        raise ValueError('Different existing telemetry run')
    save(a.out/'manifest.json',manifest)
    summary=[]
    for seed in seeds:
        path=a.out/f'{seed}.json'
        ticket=path.with_suffix('.id')
        while not path.exists():
            if ticket.exists():
                gid=int(ticket.read_text())
                response={'status':'running'}
            else:
                body=dict(language='C++',code=source.decode(),opponents=['me'],game_options=f'seed={seed}',
                          show_in_ide=False,overwrite_ide_code=False,overwrite_ide_game_parameters=False)
                response=create(token,body,seed,0,None,note,lambda r:align(r,seed))
                gid=response['test_game_id']
                save(ticket,gid)
            response=poll(token,gid,response,note)
            if response['status']!='done':
                failure=str(response.get('failure','')).lower()
                if 'code machine' in failure and ('busy' in failure or 'available' in failure):
                    save(a.out/f'{seed}-unavailable-{gid}.json',response)
                    ticket.unlink()
                    time.sleep(90)
                    continue
                raise RuntimeError(response.get('failure',response['status']))
            save(path,response)
        row,clean=align(json.loads(path.read_bytes()),seed)
        save(a.out/f'aligned-{seed}.json',clean)
        summary.append(row)
        save(a.out/'counts.json',summary)
        print('Telemetry',len(summary),row['game'],row['turns'],flush=True)


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    for arg in ('source','gate','out','token'):
        p.add_argument(arg,type=Path)
    main(p.parse_args())
