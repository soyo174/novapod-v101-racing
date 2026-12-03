"""Check both test-game roles against the standalone bots using a fixed clock."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'local'))
from replay import replay


def run(args):
    game=json.loads(args.game.read_bytes())
    game=game.get('log',game)
    coords=next(l[4:] for l in game['game_options'].splitlines() if l.startswith('map=')).split()
    turns=[]
    replay(args.referee.resolve(),args.game,observe_turn=lambda _,p:turns.append(p))
    out=[]
    for seat in (0,1):
        lines=['3',str(len(coords)//2),' '.join(coords)]
        for pods in turns[:args.turns]:
            if seat: pods=pods[2:]+pods[:2]
            for p in pods: lines.append(' '.join(map(str,p)))
        data=('\n'.join(lines)+'\n').encode()
        def decisions(exe):
            result=subprocess.run([exe.resolve()],input=data,capture_output=True,check=True)
            moves=[line.split() for line in result.stdout.splitlines()]
            if len(moves)!=2*min(args.turns,len(turns)):
                raise ValueError(f'Missing output from {exe}')
            return moves
        candidate=decisions(args.candidate)
        spar=decisions(args.spar)
        if args.expanded and candidate!=decisions(args.expanded):
            raise ValueError(f'Packed and expanded candidate diverged at seat {seat}')
        for candidate_seat,dual in enumerate((args.dual0,args.dual1)):
            standalone=args.candidate if candidate_seat==seat else args.spar
            marked=decisions(dual)
            if args.label:
                expected=args.label if candidate_seat==seat else 'V51a'
                if [r[3:] for r in marked[:2]]!=[[expected.encode()]]*2:
                    raise ValueError(f'Incorrect role marker on seat {seat} in {dual.name}')
            left=[line[:3] for line in (candidate if candidate_seat==seat else spar)]
            right=[line[:3] for line in marked]
            if left!=right:
                i=next(i for i,(a,b) in enumerate(zip(left,right)) if a!=b)
                raise ValueError(f'{standalone.name} and {dual.name} diverged at seat {seat}, turn {i//2}')
            out.append(dict(seat=seat,role='candidate' if candidate_seat==seat else 'spar',
                            commands=len(left),sha256=sha256(b'\n'.join(b' '.join(l) for l in left)).hexdigest()))
    args.output.write_text(json.dumps(out,indent=2),'utf8')
    print(f'All {sum(r["commands"] for r in out)} individual pod commands match.')


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    for name in ('game','referee','candidate','spar','dual0','dual1','output'):
        ap.add_argument(name,type=Path)
    ap.add_argument('--turns',type=int,default=100)
    ap.add_argument('--expanded',type=Path,help='Equivalent standalone executable built from readable source')
    ap.add_argument('--label',help='Expected initial candidate role marker')
    run(ap.parse_args())
