"""Compare rival forecasts against real commands on already completed games."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'local'))
from replay import replay


def check(path,binary,referee,reverse=False,oracle=False,limit=None):
    log=json.loads(path.read_bytes())
    seat=next(a['index'] for a in log['agents'] if a['me'])^int(reverse)
    input_seat=seat^int(oracle)
    options=dict(line.split('=',1) for line in log['game_options'].splitlines())
    coords=options['map'].split()
    init=[options.get('laps','3'),str(len(coords)//2),' '.join(coords)]
    states=[]
    result=replay(referee,path,observe_turn=lambda t,pods:states.append(pods))
    if not result['same_winner'] or not result['same_duration']:raise ValueError(result)
    if limit is not None:states=states[:limit]
    commands=[[f['stdout'].splitlines() for f in log['frames'] if f.get('agent')==s] for s in (0,1)]
    def triple(line):
        fields=line.split()
        return tuple(int({'BOOST':'-2','SHIELD':'-1'}.get(v,v)) for v in fields[:3])
    for i,pods in enumerate(states):
        if input_seat:pods=pods[2:]+pods[:2]
        init.extend(' '.join(map(str,p)) for p in pods)
        init.extend(' '.join(map(str,triple(line))) for line in commands[input_seat][i])
    run=subprocess.run([binary],input='\n'.join(init)+'\n',text=True,capture_output=True,check=True)
    counts=Counter()
    for line in run.stderr.splitlines():
        if line.startswith('opening '):
            _,pred_nodes,pred_edges,end_nodes,end_edges,ms=line.split()
            counts['opening_forecast_nodes']=int(pred_nodes)
            counts['opening_forecast_edges']=int(pred_edges)
            counts['opening_response_end_nodes']=int(end_nodes)
            counts['opening_response_end_edges']=int(end_edges)
            counts['opening_search_ms']=float(ms)
            continue
        if line.startswith('events '):
            _,turn,detached,chosen,widened=line.split()
            counts['detached']+=int(detached)
            counts['continuous_choices']+=int(chosen)
            counts['widened_turns']+=int(int(widened)>0)
            continue
        if not line.startswith('audit '):continue
        turn,n,*pairs=map(int,line.split()[1:])
        if len(pairs)!=n*6:raise ValueError(line)
        any_match=False
        actual=list(map(triple,commands[1-seat][turn-1]))
        rival=states[turn-1][2*(1-seat):2*(1-seat)+2]
        effective_covered=False
        for row in range(n):
            strength=[];effective=[]
            for pod in range(2):
                x,y,power=pairs[6*row+3*pod:6*row+3*pod+3]
                ox,oy,op=actual[pod]
                px,py,*_=rival[pod]
                h1=math.atan2(y-py,x-px);h2=math.atan2(oy-py,ox-px)
                angle=math.remainder(h1-h2,2*math.pi)
                strength.append(power==op and abs(angle)<math.radians(1.2))
                heading=rival[pod][4]
                if heading>=0:
                    def rotation(h):
                        return max(-math.radians(18),min(math.radians(18),math.remainder(h-math.radians(heading),2*math.pi)))
                    angle=rotation(h1)-rotation(h2)
                effective.append(power==op and abs(angle)<math.radians(1.2))
            if row==0:
                counts['primary_both']+=all(strength);counts['primary_pods']+=sum(strength)
                counts['turn_limited_primary']+=all(effective)
            any_match|=all(strength)
            effective_covered|=all(effective)
        counts['top_four_both']+=any_match
        counts['turn_limited_top_four']+=effective_covered
        counts['turns']+=1
    return dict(counts)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('referee',type=Path)
    ap.add_argument('binary',type=Path)
    ap.add_argument('games',nargs='+',type=Path)
    ap.add_argument('--reverse',action='store_true',help='Forecast the recorded candidate instead of its opponent')
    ap.add_argument('--oracle',action='store_true',help='Offline benchmark with the observed rival in its actual seat and prior commands')
    ap.add_argument('--turns',type=int,help='Limit replayed public inputs from the opening')
    args=ap.parse_args()
    for game in args.games:
        print(game.stem,json.dumps(check(game,args.binary.resolve(),args.referee.resolve(),args.reverse,args.oracle,args.turns)),flush=True)
