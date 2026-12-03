"""Replay a public opening and time receipt of both submitted pod commands."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'local'))
from replay import replay


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('referee',type=Path)
    ap.add_argument('binary',type=Path)
    ap.add_argument('game',type=Path)
    ap.add_argument('--seat',type=int,choices=(0,1),required=True)
    ap.add_argument('--times',type=int,default=5)
    args=ap.parse_args()
    log=json.loads(args.game.read_bytes())
    options=dict(line.split('=',1) for line in log['game_options'].splitlines())
    coords=options['map'].split()
    states=[]
    check=replay(args.referee.resolve(),args.game,observe_turn=lambda t,p:states.append(p) if not t else None)
    if not check['same_winner'] or not check['same_duration']:raise ValueError(check)
    pods=states[0]
    if args.seat:pods=pods[2:]+pods[:2]
    setup='\n'.join([options.get('laps','3'),str(len(coords)//2),' '.join(coords)])+'\n'
    tick='\n'.join(' '.join(map(str,p)) for p in pods)+'\n'
    elapsed=[]
    for _ in range(args.times):
        with subprocess.Popen([args.binary.resolve()],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,bufsize=0) as process:
            process.stdin.write(setup.encode())
            start=perf_counter()
            process.stdin.write(tick.encode())
            if not process.stdout.readline().strip() or not process.stdout.readline().strip():raise ValueError('Missing move')
            elapsed.append(round(1000*(perf_counter()-start),2))
            process.stdin.close()
    print(json.dumps(dict(seed=options['seed'],seat=args.seat,first_turn_ms=elapsed)))
