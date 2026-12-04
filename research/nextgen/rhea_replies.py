"""Check the two RHEA opponent root replies against observed effective steering and requested power."""
from argparse import ArgumentParser
from collections import Counter
import json
import math
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from build_rhea import build
from measure_rhea import FLAGS, GAMES, ROOT, fixture, original_replay

PROBE="""
    advice(分,rootPolicy);
    for(int j=0;j<2;++j){
        M moves[2];劓(分,rootPolicy.o,1,rootPolicy.c[1][std::min(j,int(rootPolicy.k[1])-1)].a,moves);
        for(auto m:moves)printf("%.0f %.0f %d ",m.卅,m.卆,m.匽);
    }
    puts("");
    for(auto& cmd:剉)if(scanf("%lf%lf%d",&cmd.卅,&cmd.卆,&cmd.匽)!=3)return 3;
}}
"""

def steer(pod,cmd):
    x,y,_,_,angle,_=pod
    if (x,y)==tuple(cmd[:2]):return 0.
    target=math.degrees(math.atan2(cmd[1]-y,cmd[0]-x))
    return max(-18.,min(18.,(target-angle+180)%360-180))

def run(args):
    src=build().split("M m[2];decide(n,m);")[0]+PROBE
    env={**os.environ,"PATH":str(args.compiler.resolve().parent)+os.pathsep+os.environ["PATH"]}
    games={};total=Counter()
    with TemporaryDirectory() as td:
        cpp=Path(td)/"probe.cpp";exe=cpp.with_suffix(".exe");cpp.write_bytes(src.encode())
        subprocess.run([args.compiler.resolve(),*FLAGS,cpp,"-o",exe],env=env,check=True)
        for gid in GAMES:
            path=original_replay(ROOT/"bin/v105_research",gid)
            raw=json.loads(path.read_bytes());log=raw.get("log",raw)
            seat=next(a["index"] for a in log["agents"] if a.get("me"))
            recorded=[f["stdout"].splitlines()[:2] for f in log["frames"] if f.get("agent")==1-seat and "stdout" in f]
            data,n=fixture(args.referee.resolve(),path,64)
            pods=data.splitlines()
            rows=subprocess.run([exe],env=env,input=data.encode(),capture_output=True,check=True).stdout.splitlines()
            if len(rows)!=n:raise ValueError("Incomplete root predictions")
            counts=Counter()
            for t in range(1,n):
                pred=list(map(int,rows[t].split()))
                actual=[]; positions=[]
                for i in range(2):
                    x,y,power=recorded[t][i].split()[:3]
                    actual.append((int(x),int(y),int({"BOOST":"-2","SHIELD":"-1"}.get(power,power))))
                    positions.append(list(map(int,pods[3+6*t+2+i].split())))
                matches=[]
                for j in range(2):
                    good=[]
                    for i in range(2):
                        cmd=pred[6*j+3*i:6*j+3*i+3];truth=actual[i]
                        power=(cmd[2]==truth[2] or min(cmd[2],truth[2])>=0 and abs(cmd[2]-truth[2])<=10)
                        good.append(power and abs(steer(positions[i],cmd)-steer(positions[i],truth))<=2.)
                    matches.append(all(good))
                counts["turns"]+=1;counts["first_match"]+=matches[0];counts["either_match"]+=any(matches)
            games[gid]=dict(counts);total.update(counts)
    return dict(tolerance="both pods within 2 degrees of clipped turn and 10 requested thrust; special commands exact",
                games=games,totals=dict(total))

if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for k in ("compiler","referee","output"):p.add_argument(k,type=Path)
    args=p.parse_args(); report=run(args)
    args.output.write_text(json.dumps(report,indent=2)+"\n","utf8",newline="\n")
    print(report["totals"])
