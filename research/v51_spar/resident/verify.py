"""Verify every in-memory command and observation against the independent CLI referee."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess

from build import digest, write_json


def rows(path):
    return [json.loads(line) for line in (path/'matches.jsonl').read_bytes().splitlines()]


def power(value):
    if value=='SHIELD':
        return -1
    if value=='BOOST':
        return -2
    return int(value)


def replay(referee, maps, frames, observe_checkpoints=None):
    lines=['###Validate',str(len(maps)//2)]
    lines.extend(f'{x} {y}' for x,y in zip(maps[::2],maps[1::2]))
    for frame in frames:
        for x,y,p in frame:
            lines.append(f'{x} {y} '+{-2:'BOOST',-1:'SHIELD'}.get(p,str(p)))
    raw=subprocess.run([referee],input=('\n'.join(lines)+'\n').encode(),
                       capture_output=True,check=True,timeout=30).stdout.splitlines()
    state=sha256()
    snapshots=[0,0]
    for i,line in enumerate(raw):
        if line.startswith(b'###Output '):
            seat=int(line.split()[1])
            observation=[int(v) for p in raw[i-4:i] for v in p.split()]
            state.update(struct.pack('<24i',*observation))
            if observe_checkpoints is not None and seat==0:
                observe_checkpoints(snapshots[0],observation[5::6])
            snapshots[seat]+=1
    end=next(line for line in reversed(raw) if line.startswith(b'###End ')).split()
    return state.hexdigest(),snapshots,int(end[1]),end[3].decode()


def check(incore, process, referee):
    originals={(r['seed'],r['seat']):r for r in rows(process)}
    summary=[]
    for row in rows(incore):
        key=row['seed'],row['seat']
        name=f'{key[0]}-{key[1]}.json'
        base=originals[key]
        if any(row[k]!=base[k] for k in ('end','reason','turns','won','tier','rate_permille','final_passes')):
            raise ValueError(f'Game or budget disagrees on {name}')
        old=json.loads((process/'replays'/name).read_bytes())
        options=dict(x.split('=',1) for x in old['game_options'].splitlines() if '=' in x)
        log=json.loads((incore/'games'/name).read_bytes())
        if list(map(int,options['map'].split()))!=log['map']:
            raise ValueError(f'Map disagrees on {name}')
        if len(old['frames'])!=2*len(log['actions']):
            raise ValueError(f'Frame count disagrees on {name}')
        for turn,frame in enumerate(log['actions']):
            original=old['frames'][2*turn:2*turn+2]
            if [p['agent'] for p in original]!=[0,1]:
                raise ValueError(f'Unexpected seat order on {name}')
            moves=[[int(x),int(y),power(p)] for t in original for x,y,p in
                   (line.split()[:3] for line in t['stdout'].splitlines())]
            if frame!=moves:
                raise ValueError(f'Bot commands disagree on {name}, turn {turn}')
        state,counts,winner,reason=replay(referee,log['map'],log['actions'])
        if (state!=row['state_sha256'] or counts!=[row['turns']]*2 or
            (winner==row['seat'])!=row['won'] or reason!=row['reason']):
            raise ValueError(f'Public states or referee outcome disagree on {name}')
        summary.append(dict(seed=key[0],seat=key[1],turns=row['turns'],state_sha256=state,
                            tier=row['tier'],rate_permille=row['rate_permille']))
    if not summary:
        raise ValueError('No finished games to verify')
    turns=sum(s['turns'] for s in summary)
    return dict(games=len(summary),turns=turns,pod_commands=4*turns,
                team_snapshots=2*turns,games_verified=summary,referee=digest(referee),
                manifest=json.loads((incore/'manifest.json').read_bytes()))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('incore','process','referee','output'):
        p.add_argument(key,type=Path)
    args=p.parse_args()
    data=check(args.incore,args.process,args.referee.resolve())
    write_json(args.output,data)
    print(data['games'],data['turns'],data['pod_commands'],data['team_snapshots'])
