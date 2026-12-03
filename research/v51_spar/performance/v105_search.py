"""Compare tree work and depth on equal wall-clock V105.1 replay budgets."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import statistics
import subprocess
from tempfile import TemporaryDirectory

from v105_fixed import compile_source, fixture, instrument, single


def measured_source(path):
    code=instrument(path.read_text('utf8'),candidate=True)
    code='int treeNodes,treeDepth,depthSum,treeMatched,treeReused;\n'+code
    code=single(code,'benchCount=0;benchTarget=0;',
                'treeNodes=treeDepth=depthSum=treeMatched=treeReused=0;benchCount=0;benchTarget=0;')
    code=single(code,'i=剜 歮 N&Z=剈 検;',
                'i=剜 歮 ++treeNodes;depthSum+=d;treeDepth=max(treeDepth,d);N&Z=剈 検;')
    code=single(code,'児=(卄>1)?勥():-1;椎 児>0)勔(児);',
                '児=(卄>1)?勥():-1;treeMatched=児>0;if(treeMatched)treeReused=勔(児);')
    return single(code,r'fprintf(stderr,"%d %d %.2f %.4f\n",n,benchCount,benchTarget,勤());',
                  r'fprintf(stderr,"%d %d %d %d %d %d %d %d %d %.4f\n",n,benchCount,treeNodes,treeDepth,depthSum,'
                  r'剜?剈->k[0]:0,剜?剈->k[1]:0,treeMatched,treeReused,勤());')


def read(exe,data,turns,env):
    result=subprocess.run([exe],input=data.encode(),env=env,capture_output=True,check=True,timeout=180)
    count=[]
    for line in result.stderr.splitlines():
        fields=line.split()
        if len(fields)!=10:
            raise ValueError(line.decode('utf8',errors='replace'))
        count.append([*map(int,fields[:-1]),float(fields[-1])])
    if len(count)!=turns or len(result.stdout.splitlines())!=turns*2:
        raise ValueError('Incomplete replay')
    return count


def describe(games):
    expanded=[row for samples in games.values() for repeat in samples for row in repeat[1:] if row[2]>0]
    if not expanded:
        raise ValueError('No ordinary expansions')
    regular=[row for samples in games.values() for repeat in samples for row in repeat[1:]]
    if not regular:
        raise ValueError('No ordinary turns')
    elapsed=sorted(row[-1] for row in regular)
    # The copy count includes the current root even when every descendant is dropped.
    warmed=sum(r[8]>0 for r in regular)
    reused=[r[8]-1 for r in regular if r[8]>1]
    return dict(ordinary_turns=len(regular),median_iterations=int(statistics.median(row[1] for row in expanded)),
                median_expansions=int(statistics.median(row[2] for row in expanded)),
                mean_expansion_depth=round(sum(r[4] for r in expanded)/sum(r[2] for r in expanded),3),
                median_deepest=int(statistics.median(row[3] for row in expanded)),
                deepest=max(row[3] for row in expanded),max_root_actions=[max(r[i] for r in regular) for i in (5,6)],
                matching_turns=sum(r[7] for r in regular),warm_start_turns=warmed,reuse_turns=len(reused),
                median_retained_nodes=int(statistics.median(reused)) if reused else 0,
                median_ms=round(statistics.median(elapsed),3),p95_ms=round(elapsed[int((len(elapsed)-1)*.95)],3),
                elapsed_at_least_75ms=sum(value>=75 for value in elapsed))


def main(args):
    configs={p.stem:p for p in args.sources}
    if len(configs)!=len(args.sources):
        raise ValueError('Use distinct source names')
    fixtures=[(p.stem,*fixture(args.referee.resolve(),p,args.turns)) for p in args.games]
    env=dict(os.environ,MPR_BUDGET=str(args.budget_ms),MPR_BUDGET1=str(args.opening_ms))
    samples={bot:{name:[] for name,_,_ in fixtures} for bot in configs}
    with TemporaryDirectory() as scratch:
        compiled={name:Path(scratch)/(name+'.exe') for name in configs}
        for name,path in configs.items():
            compile_source(measured_source(path),compiled[name],args.compiler)
        for repeat in range(args.repeats):
            for ix,(fixture_name,data,turns) in enumerate(fixtures):
                labels=list(compiled)
                shift=(repeat+ix)%len(labels)
                labels=labels[shift:]+labels[:shift]
                for name in labels:
                    samples[name][fixture_name].append(read(compiled[name],data,turns,env))
            print(f'Completed replay round {repeat+1}',flush=True)
    summary={label:describe(games) for label,games in samples.items()}
    result=dict(budget_ms=args.budget_ms,opening_ms=args.opening_ms,summary=summary,turns=samples,
                sources={n:sha256(p.read_bytes()).hexdigest() for n,p in configs.items()})
    args.output.write_text(json.dumps(result,indent=2)+'\n','utf8')
    print(summary,flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--sources',type=Path,nargs='+',required=True)
    p.add_argument('--games',type=Path,nargs='+',required=True)
    p.add_argument('--referee',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--compiler',default='g++')
    p.add_argument('--budget-ms',type=float,default=54)
    p.add_argument('--opening-ms',type=float,default=700)
    p.add_argument('--turns',type=int,default=64)
    p.add_argument('--repeats',type=int,default=2)
    main(p.parse_args())
