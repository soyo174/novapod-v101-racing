"""Demand equal public commands from two builds on the same deterministic clock."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'local'))
from replay import replay

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ('referee','expanded','packed'):ap.add_argument(key,type=Path)
    ap.add_argument('games',nargs='+',type=Path)
    ap.add_argument('--turns',type=int,default=28)
    ap.add_argument('--baseline',type=Path,help='Original independent executable for a marked two-controller build')
    ap.add_argument('--candidate-seat',type=int,choices=(0,1),default=0)
    ap.add_argument('--label',default='F2')
    args=ap.parse_args()
    total=0
    for game in args.games:
        log=json.loads(game.read_bytes())
        log=log.get('log',log)
        opts=dict(line.split('=',1) for line in log['game_options'].splitlines())
        coords=opts['map'].split()
        states=[]
        replay(args.referee.resolve(),game,observe_turn=lambda t,p:states.append(p) if t<args.turns else None)
        for seat in (0,1):
            lines=[opts.get('laps','3'),str(len(coords)//2),' '.join(coords)]
            for pods in states:
                if seat:pods=pods[2:]+pods[:2]
                lines.extend(' '.join(map(str,p)) for p in pods)
            data=('\n'.join(lines)+'\n').encode()
            reference=args.baseline if args.baseline and seat!=args.candidate_seat else args.expanded
            outputs=[subprocess.run([p.resolve()],input=data,capture_output=True,check=True).stdout
                     for p in (reference,args.packed)]
            if args.baseline:
                lines=outputs[1].splitlines()
                label=args.label if seat==args.candidate_seat else 'V51a'
                if any(line.split()[3:]!=[label.encode()] for line in lines[:2]) or any(len(line.split())!=3 for line in lines[2:]):
                    raise ValueError(f'Wrong role label on {game} seat {seat}')
                outputs=[b'\n'.join(b' '.join(line.split()[:3]) for line in stream.splitlines()) for stream in outputs]
            if outputs[0]!=outputs[1] or len(outputs[0].splitlines())!=2*len(states):
                raise ValueError(f'Output differs on {game.stem} seat {seat}')
            total+=2*len(states)
    print('Identical pod commands',total)
