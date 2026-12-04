"""Paired first-action forks on new archived maps, with both starting seats."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import statistics
import subprocess
from tempfile import TemporaryDirectory

from build_rhea import build
from build_c1 import BASE, ROOT
from measure_c1 import FLAGS, fixture, original_replay
from measure_scheduler import gate_forks

# Latest available V105.1 seat pair per opponent, excluding the four C1 maps.
GAMES=(934048443,934048444,934045022,934045023,934048060,934048062,934048208,934048209)

def instrument(code, rhea):
    if rhea:
        code=code.replace("previous=elite[fit[1]>fit[0]];","countTrials=trials;previous=elite[fit[1]>fit[0]];")
    end=code.rindex("fflush(stdout);" if rhea else "fflush(stdout 椢}")
    return "static int countTrials;\n"+code[:end]+"""
        fflush(stdout);fprintf(stderr,"%.4f %d\\n",勤(),countTrials);
        for(auto& cmd:剉)if(scanf("%lf%lf%d",&cmd.卅,&cmd.卆,&cmd.匽)!=3)return 3;
    }}
    """

def run(args):
    env={**os.environ,"PATH":str(args.compiler.resolve().parent)+os.pathsep+os.environ["PATH"]}
    candidate=build()
    report=dict(source_sha256=sha256(candidate.encode()).hexdigest(),utf16=len(candidate.encode("utf-16-le"))//2,
                baseline_sha256=sha256(BASE.read_bytes()).hexdigest(),budgets={})
    with TemporaryDirectory() as td:
        work=Path(td)
        for name,code in (("serial",BASE.read_text("utf8")),("rhea",candidate)):
            cpp=work/(name+".cpp")
            cpp.write_bytes(instrument(code,name=="rhea").encode())
            subprocess.run([args.compiler.resolve(),*FLAGS,cpp,"-o",cpp.with_suffix(".exe")],env=env,check=True)
        ref=args.referee.resolve()
        for budget,first in ((8.5,130),(38,550)):
            games={}; elapsed=[]; trials=[]; baseline_time=[]
            for i,gid in enumerate(GAMES):
                path=original_replay(ROOT/"bin/v105_research",gid)
                data,n=fixture(ref,path,64)
                actions={}
                for name in (("serial","rhea") if i%2==0 else ("rhea","serial")):
                    p=subprocess.run([work/(name+".exe")],input=data.encode(),env={**env,
                        "MPR_BUDGET":str(budget),"MPR_BUDGET1":str(first)},capture_output=True,check=True,timeout=90)
                    lines=p.stdout.decode("ascii").splitlines()
                    stats=[row.split() for row in p.stderr.decode("ascii").splitlines()]
                    if len(lines)!=2*n or len(stats)!=n:raise ValueError(f"Incomplete replay {gid}")
                    actions[name]=[" ".join(lines[j:j+2]) for j in range(0,len(lines),2)]
                    target=elapsed if name=="rhea" else baseline_time
                    target.extend(float(ms) for ms,_ in stats[1:])
                    if name=="rhea":trials.extend(int(k) for _,k in stats[1:])
                games[gid]=gate_forks(ref,path,work,actions["serial"],actions["rhea"])
            report["budgets"][budget]=dict(games=games,turns=len(trials),median_trials=statistics.median(trials),
                max_ms=max(elapsed),p95_ms=sorted(elapsed)[int(.95*(len(elapsed)-1))],
                serial_p95_ms=sorted(baseline_time)[int(.95*(len(baseline_time)-1))],
                totals={k:sum(v[k] for v in games.values()) for k in next(iter(games.values()))})
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("compiler","referee","output"):p.add_argument(name,type=Path)
    args=p.parse_args()
    report=run(args)
    args.output.write_text(json.dumps(report,indent=2)+"\n",encoding="utf8",newline="\n")
    print({k:v["totals"] for k,v in report["budgets"].items()})
