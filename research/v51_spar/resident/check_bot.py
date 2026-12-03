"""Compare a fixture-clock controller's CLI and in-process entry points."""
import argparse
import ctypes
from _ctypes import FreeLibrary
import json
from pathlib import Path
import subprocess
import sys

from build import OUT, ROOT, digest, write_json

sys.path.insert(0,str(ROOT/'local'))
from replay import replay


def commands(data):
    moves=[]
    specials={'SHIELD':-1,'BOOST':-2}
    for line in data.decode('ascii').splitlines():
        x,y,power,*_=line.split()
        moves.append((int(x),int(y),int(specials.get(power,power))))
    return moves


def compare(library, standalone, referee, path, turn_limit):
    game=json.loads(path.read_bytes())
    game=game.get('log',game)
    opts=dict(row.split('=',1) for row in game['game_options'].splitlines() if '=' in row)
    coords=list(map(int,opts['map'].split()))
    observations=[]
    replay(referee,path,observe_turn=lambda _,pods:observations.append(pods))
    if not observations:
        raise ValueError(f'Missing observations in {path}')
    observations=observations[:turn_limit]
    scores=[]
    for seat in (0,1):
        frames=[row if seat==0 else row[2:]+row[:2] for row in observations]
        launch=['3',str(len(coords)//2),' '.join(map(str,coords))]
        for row in frames:
            launch.extend(' '.join(map(str,pod)) for pod in row)
        output=subprocess.run([standalone],input=('\n'.join(launch)+'\n').encode(),capture_output=True,
                              check=True,timeout=90).stdout
        expected=commands(output)
        if len(expected)!=2*len(frames):
            raise ValueError(f'Missing CLI output in {path}, seat {seat}')
        strategy=ctypes.CDLL(str(library))
        try:
            initial=(ctypes.c_int32*len(coords))(*coords)
            if strategy.bot_reset(3,len(coords)//2,initial):
                raise ValueError(f'Could not start {library.name}')
            for turn,frame in enumerate(frames):
                input_=(ctypes.c_int32*24)(*(value for pod in frame for value in pod))
                output=(ctypes.c_int32*6)()
                if strategy.bot_turn(input_,output) or [tuple(output[:3]),tuple(output[3:])]!=expected[2*turn:2*turn+2]:
                    raise ValueError(f'CLI and resident commands differ in {path}, seat {seat}, turn {turn}')
            strategy.bot_end()
        finally:
            FreeLibrary(strategy._handle)
        scores.append(dict(seat=seat,turns=len(frames),commands=len(expected)))
    return dict(game=path.stem,seats=scores)


def main(args):
    meta=json.loads((args.directory/(args.label+'.json')).read_bytes())
    library=(args.directory/(meta['module']+'.dll')).resolve()
    standalone=args.standalone.resolve()
    if meta['mode']!='fixture' or 'm'+digest(library)!=meta['module'] or digest(standalone)!=meta['reference']:
        raise ValueError('Fixture builds have changed')
    games=[compare(library,standalone,args.referee.resolve(),path,args.turns) for path in args.games]
    count=sum(s['commands'] for game in games for s in game['seats'])
    write_json(args.output,dict(source=meta['source'],module=meta['module'],reference=meta['reference'],
                                fixture_clock=True,commands=count,games=games))
    print(f'{args.label} matched {count} commands',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('label')
    for key in ('standalone','referee','output'):
        parser.add_argument(key,type=Path)
    parser.add_argument('games',nargs='+',type=Path)
    parser.add_argument('--turns',type=int,default=120)
    parser.add_argument('--directory',type=Path,default=OUT)
    args=parser.parse_args()
    if args.turns<1:
        parser.error('At least one turn is required')
    main(args)
