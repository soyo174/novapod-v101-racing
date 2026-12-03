"""Measure V105.1 variants with the same clock calls and recorded race inputs."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import sys
from tempfile import TemporaryDirectory

from profile import ROOT, compile_source, single

sys.path.insert(0,str(ROOT/'research/v105_challenge'))
from bench_time_budget import fixture, instrument


CLOCK=r'''#define NOMINMAX
#include <windows.h>
#include <bits/stdc++.h>
#include <immintrin.h>
using WorkshopClock=std::chrono::steady_clock;
long long wallStart,cyclesStart;
long long realMicros(){
    return std::chrono::duration_cast<std::chrono::microseconds>(WorkshopClock::now().time_since_epoch()).count();
}
long long threadCycles(){
    unsigned long long count=0;
    QueryThreadCycleTime(GetCurrentThread(),&count);
    return count;
}
namespace std::chrono {
struct ReplayClock{
    using time_point=steady_clock::time_point;
    static time_point now(){
        static int64_t calls=0;
        return time_point(microseconds(++calls*TICK_MICROS));
    }
};
}
#define steady_clock ReplayClock
'''


def source(path, tick):
    code=instrument(path.read_text('utf8'),candidate=True)
    code=single(code,'benchCount=0;benchTarget=0;',
                'benchCount=0;benchTarget=0;wallStart=realMicros();cyclesStart=threadCycles();')
    code=single(code,r'fprintf(stderr,"%d %d %.2f %.4f\n",n,benchCount,benchTarget,勤());',
                r'fprintf(stderr,"%d %d %.2f %.4f %lld %lld\n",n,benchCount,benchTarget,勤(),'
                r'realMicros()-wallStart,threadCycles()-cyclesStart);')
    return CLOCK.replace('TICK_MICROS',str(tick))+'\n'+code


def run(exe, data, turns):
    result=subprocess.run([exe],input=data.encode(),capture_output=True,check=True,timeout=180)
    marks=[line.split() for line in result.stderr.splitlines()]
    moves=result.stdout.splitlines()
    if len(marks)!=turns or len(moves)!=2*turns:
        raise ValueError('Incomplete fixed-input replay')
    work=[tuple(float(v) for v in row[1:4]) for row in marks]
    timings=[tuple(int(v) for v in row[4:]) for row in marks]
    return moves,work,timings


def summary(rows):
    values=sorted(elapsed/1000 for elapsed,_ in rows)
    return dict(samples=len(values),median_ms=round(statistics.median(values),3),
                p95_ms=round(values[int((len(values)-1)*.95)],3),
                median_cycles=int(statistics.median(cycles for _,cycles in rows)))


def main(args):
    replays=[(p.stem,*fixture(args.referee.resolve(),p,args.turns)) for p in args.games]
    controls={'base':args.original,'candidate':args.candidate}
    timings={name:{} for name in controls}
    agreed={}
    with TemporaryDirectory() as folder:
        exes={name:Path(folder)/(name+'.exe') for name in controls}
        for name,path in controls.items():
            compile_source(source(path,args.tick_us),exes[name],args.compiler)
        for name,_,_ in replays:
            for bot in timings:
                timings[bot][name]=[]
        for repeat in range(args.repeats):
            for index,(name,data,turns) in enumerate(replays):
                labels=list(controls)
                if (repeat+index)%2:
                    labels.reverse()
                pair={}
                for bot in labels:
                    moves,work,stats=run(exes[bot],data,turns)
                    pair[bot]=(moves,work)
                    timings[bot][name].append(stats)
                if pair['base']!=pair['candidate']:
                    raise ValueError(f'Commands or work differ on {name}')
                agreed[name]=dict(turns=turns,ordinary_iterations=sum(w[0] for w in work[1:]))
            print(f'{repeat+1}/{args.repeats} repeats matched',flush=True)
    evidence={name:summary([r for reps in games.values() for trace in reps for r in trace[1:]])
              for name,games in timings.items()}
    result=dict(source={n:hashlib.sha256(p.read_bytes()).hexdigest() for n,p in controls.items()},
                tick_us=args.tick_us,repeats=args.repeats,replays=agreed,ordinary=evidence,
                per_game={bot:{game:summary([r for trace in reps for r in trace[1:]])
                               for game,reps in games.items()} for bot,games in timings.items()})
    args.output.write_text(json.dumps(result,indent=2)+'\n','utf8')
    print(evidence,flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('original','candidate','referee','output'):
        p.add_argument(name,type=Path)
    p.add_argument('games',nargs='+',type=Path)
    p.add_argument('--compiler',default='g++')
    p.add_argument('--tick-us',type=int,default=12)
    p.add_argument('--turns',type=int,default=64)
    p.add_argument('--repeats',type=int,default=3)
    a=p.parse_args()
    if min(a.tick_us,a.repeats)<1 or a.turns<2:
        p.error('Use a positive clock tick and repeat count and at least two turns')
    main(a)
