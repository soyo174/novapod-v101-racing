"""Replay the server's public inputs and executed own commands; compare search work."""
import argparse
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from timing import parse


def telemetry(stderr):
    lines=stderr.splitlines()
    perf=[line for line in lines if line.startswith('perf ')]
    queue=[line for line in lines if line.startswith('queue ')]
    if len(perf)!=1 or len(queue)!=1:raise ValueError('Expected one perf line and one queue line')
    stats,state=parse(perf[0])
    tick,pred_nodes,resp_nodes,pred_live,pred_slots,resp_live,resp_slots=map(int,queue[0].split()[1:])
    if tick!=stats['turn'] or pred_nodes+resp_nodes!=stats['nodes']:
        raise ValueError('Inconsistent phase/node counters')
    stats.update(pred_nodes=pred_nodes,response_nodes=resp_nodes,
                 forecast_live_nodes=pred_live,forecast_edge_slots=pred_slots,
                 response_live_nodes=resp_live,response_edge_slots=resp_slots)
    return stats,state


def read_trace(path,seat=None):
    game=json.loads(path.read_bytes())
    game=game.get('log',game)
    if seat is None:
        seat=next(player['index'] for player in game['agents'] if player.get('me'))
    options=dict(line.split('=',1) for line in game['game_options'].splitlines() if '=' in line)
    coords=options['map'].split()
    header=[options.get('laps','3'),str(len(coords)//2),' '.join(coords)]
    online=[];moves_by_turn=[];logged={};chunks=[]
    for frame in game['frames']:
        if frame.get('agent')!=seat:continue
        chunks.append(frame.get('stderr',''))
        moves=[s.split()[:3] for s in frame.get('stdout','').splitlines() if s.strip()]
        if not moves:continue
        if len(moves)!=2 or any(len(m)!=3 for m in moves):raise ValueError('Incomplete recorded move')
        moves_by_turn.append(moves)
    # The platform can divide stderr inside an integer or between fields and
    # remove a gutter newline between completed frames. The two explicit
    # markers and their turn numbers delimit the original numeric records.
    stream=''.join(chunks)
    fragments=re.split(r'(?=(?:perf|queue) )',stream)
    for fragment in fragments:
        line=fragment.strip()
        if not line.startswith(('perf ','queue ')):continue
        fields=line.split(maxsplit=2)
        key=(fields[0],int(fields[1]))
        if key in logged and logged[key]!=line:raise ValueError(f'Conflicting measurement {key}')
        logged[key]=line
    for tick,moves in enumerate(moves_by_turn):
        record,state=telemetry(logged[('perf',tick)]+'\n'+logged[('queue',tick)])
        command=' '.join({'SHIELD':'-1','BOOST':'-2'}.get(v,v) for m in moves for v in m)
        online.append((record,state,command))
    if len(online)<2:raise ValueError('No complete telemetry in this replay')
    return dict(game=game.get('game_id',path.stem),seed=options.get('seed'),seat=seat),header,online


def replay_game(path,binary,seat=None):
    meta,lines,online=read_trace(path,seat)
    for _,state,command in online:
        lines.extend((' '.join(map(str,state)),command))
    result=subprocess.run([binary],input='\n'.join(lines)+'\n',text=True,capture_output=True,
                          check=True,timeout=max(60,len(online)*.3))
    logs=result.stderr.splitlines()
    local=[]
    for i,line in enumerate(logs):
        if line.startswith('perf '):
            pair=telemetry('\n'.join(logs[i:i+2]))
            if pair[0]['turn']!=len(local):raise ValueError('Local turn numbering differs')
            local.append(pair)
    if len(local)!=len(online) or any(a[1]!=b[1] for a,b in zip(local,online)):
        raise ValueError('Local and server public observations differ')
    return dict(**meta,turns=[dict(server=s[0],local=l[0]) for s,l in zip(online,local)])


def summarize(pairs):
    regular=[r for r in pairs if r['server']['turn']>0]
    summary={'regular_turns':len(regular)}
    for key in ('iterations','pred','response','nodes','pred_nodes','response_nodes','us',
                'forecast_live_nodes','forecast_edge_slots','response_live_nodes','response_edge_slots'):
        s=[r['server'][key] for r in regular]
        l=[r['local'][key] for r in regular]
        summary[key]=dict(server_median=median(s),local_median=median(l),
                          server_to_local=sum(s)/max(1,sum(l)))
    return summary


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('binary',type=Path)
    ap.add_argument('output',type=Path)
    ap.add_argument('games',nargs='+',type=Path)
    ap.add_argument('--seat',type=int,choices=(0,1))
    ap.add_argument('--both',action='store_true',help='Measure both seats of a telemetry self-play game')
    args=ap.parse_args()
    seats=(0,1) if args.both else (args.seat,)
    runs=[replay_game(path,args.binary.resolve(),seat) for path in args.games for seat in seats]
    summary=summarize([turn for run in runs for turn in run['turns']])
    balanced=[turn for run in runs for turn in run['turns']
              if turn['server']['turn']>0 and all(turn[k]['nodes']>=turn[k]['iterations']*.5 for k in ('server','local'))]
    args.output.write_text(json.dumps(dict(summary=summary,
        expansion_dominated=summarize(balanced) if balanced else {},games=runs),indent=2),'utf8')
    print(json.dumps(summary,indent=2))
