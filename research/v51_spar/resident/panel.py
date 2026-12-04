"""Run paired maps concurrently. Each game owns its referee and two private libraries."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import random
import subprocess
import sys

from build import CAL, OUT, digest, write_json
sys.path.insert(0, str(CAL))
from suite import schedule


def load(path):
    return json.loads(path.read_bytes())


def bot_info(directory, label):
    info=load(directory/(label+'.json'))
    library=directory/(info['module']+'.dll')
    if info['module']!='m'+digest(library):
        raise ValueError(f'Library for {label} has changed')
    return info


def play(directory, modules, seed, seat, rate, mode, record=True, parallel=False,
         turn_watchdog_ms=None, first_watchdog_ms=None):
    # A single process lifetime resets all file-scope strategy state, including
    # model arenas and hidden beliefs. Its only IPC is the whole-game request/reply.
    env=dict(os.environ)
    for key in ('RACE_WORK_COLLECT','RACE_WORK_REPLAY','MPR_BUDGET','MPR_BUDGET1'):
        env.pop(key,None)
    env['RACE_WORK_RATE_PERMILLE']=str(rate)
    env['GOMAXPROCS']='2' if parallel else '1'
    teams=modules if seat==0 else modules[::-1]
    first,regular=(15000,5000) if mode=='workload' else (1000,75)
    if first_watchdog_ms is not None:
        first=first_watchdog_ms
    if turn_watchdog_ms is not None:
        regular=turn_watchdog_ms
    request=dict(Seed=seed,Bots=teams,Record=record,Parallel=parallel,FirstMS=first,TurnMS=regular)
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
    if mode=='workload':
        flags|=getattr(subprocess,'BELOW_NORMAL_PRIORITY_CLASS',0)
    p=subprocess.run([directory/'worker.exe'],input=json.dumps(request).encode()+b'\n',
                     capture_output=True,check=True,env=env,timeout=600,
                     creationflags=flags)
    r=json.loads(p.stdout)
    if r['Error']:
        raise RuntimeError(r['Error'])
    offender=[i for i,v in enumerate(r['Slow']) if v]
    end=('workload_watchdog' if mode=='workload' else 'timeout') if offender else 'referee'
    row=dict(seed=seed,seat=seat,rate_permille=rate,won=r['Winner']==seat,draw=r['Winner']<0,
             end=end,reason=r['Reason'],turns=r['Turns'],state_sha256=r['StateSHA'],
             wall_ms=r['WallMS'],first_ms=r['FirstMS'],max_turn_ms=r['MaxMS'],
             final_passes=r['FinalPasses'],offending_seats=offender)
    return row,dict(seed=seed,seat=seat,map=r['Map'],actions=r['Actions'])


def fixtures(args,mode):
    if args.plan:
        result=load(args.plan)
        if not isinstance(result,list):
            raise ValueError('Expected a list of seed and work-rate entries')
    else:
        seeds=random.Random(args.panel).sample(range(1,2**31),args.maps)
        result=(schedule(load(args.tiers),seeds) if mode=='workload'
                else [dict(seed=s,rate_permille=1000,tier='native') for s in seeds])
    if not result or len({r['seed'] for r in result})!=len(result):
        raise ValueError('Each map needs one unique seed')
    return result


def run(args):
    if args.jobs<1:
        raise ValueError('Use at least one worker')
    if args.turn_watchdog_ms is not None and args.turn_watchdog_ms<1:
        raise ValueError('The turn watchdog must be positive')
    if args.first_watchdog_ms is not None and args.first_watchdog_ms<1:
        raise ValueError('The first-turn watchdog must be positive')
    if args.output.exists() and not args.output.is_dir():
        raise ValueError('Expected a directory')
    args.output.mkdir(parents=True,exist_ok=True)
    args.directory=args.directory.resolve()
    bots=[bot_info(args.directory,label) for label in (args.candidate,args.opponent)]
    if bots[0]['mode']!=bots[1]['mode']:
        raise ValueError('Both strategies need the same clock mode')
    mode=bots[0]['mode']
    if mode=='fixture':
        raise ValueError('Use bot fixtures for decision equivalence only')
    plan=fixtures(args,mode)
    manifest=dict(plan=plan,mode=mode,candidate=bots[0],opponent=bots[1],
                  worker=load(args.directory/'worker.json'),parallel_seats=args.parallel_seats)
    if args.turn_watchdog_ms is not None:
        manifest['turn_watchdog_ms']=args.turn_watchdog_ms
    if args.first_watchdog_ms is not None:
        manifest['first_watchdog_ms']=args.first_watchdog_ms
    if digest(args.directory/'worker.exe')!=manifest['worker']['worker']:
        raise ValueError('Worker binary changed')
    dest=args.output/'manifest.json'
    if dest.exists() and load(dest)!=manifest:
        raise ValueError('This result directory already belongs to a different experiment')
    write_json(dest,manifest)
    games=args.output/'games'
    games.mkdir(exist_ok=True)
    cache=args.output/'matches.jsonl'
    rows=[json.loads(line) for line in cache.read_bytes().splitlines()] if cache.exists() else []
    planned={(r['seed'],seat) for r in plan for seat in (0,1)}
    done={(r['seed'],r['seat']) for r in rows}
    if len(done)!=len(rows) or not done<=planned:
        raise ValueError('Unexpected or duplicate result')
    modules=[b['module'] for b in bots]
    def race(fixture,seat):
        row,log=play(args.directory,modules,fixture['seed'],seat,fixture['rate_permille'],
                     mode,parallel=args.parallel_seats,turn_watchdog_ms=args.turn_watchdog_ms,
                     first_watchdog_ms=args.first_watchdog_ms)
        row['tier']=fixture.get('tier')
        return row,log
    with cache.open('a',encoding='utf8') as stream, ThreadPoolExecutor(args.jobs) as pool:
        futures=[pool.submit(race,f,seat) for f in plan for seat in (0,1) if (f['seed'],seat) not in done]
        for future in as_completed(futures):
            row,log=future.result()
            path=games/(str(row['seed'])+'-'+str(row['seat'])+'.json')
            draft=path.with_suffix('.tmp')
            draft.write_text(json.dumps(log,separators=(',',':')),'utf8')
            draft.replace(path)
            print(json.dumps(row,separators=(',',':')),file=stream,flush=True)
            rows.append(row)
            wins=sum(r['end']=='referee' and r['won'] for r in rows)
            print(f'{len(rows)}/{len(planned)} played, {wins} race wins',flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('candidate')
    ap.add_argument('opponent')
    ap.add_argument('output',type=Path)
    ap.add_argument('--directory',type=Path,default=OUT)
    ap.add_argument('--maps',type=int,default=8)
    ap.add_argument('--jobs',type=int,default=4)
    ap.add_argument('--panel',default='novapod-v51-development-v1')
    ap.add_argument('--plan',type=Path)
    ap.add_argument('--tiers',type=Path,default=OUT.parent/'calibration/worker-tiers.json')
    ap.add_argument('--parallel-seats',action='store_true')
    ap.add_argument('--turn-watchdog-ms',type=int,help='Override the local regular-turn watchdog')
    ap.add_argument('--first-watchdog-ms',type=int,help='Override the local first-turn watchdog')
    run(ap.parse_args())
