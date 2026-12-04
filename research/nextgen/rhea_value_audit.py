"""Check whether the frozen RHEA value agrees across seats and reflected views."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import statistics
import subprocess
from tempfile import TemporaryDirectory

from measure_rhea_eta import FLAGS, build, fixture

PROBE = """
    printf("%d",n);
    for(int side=0;side<2;++side){
        alignas(64) float features[剁];
        float value,mirror;
        卻(分,side,features);
        NET.劻(features,nullptr,&value);
        凯(features);
        NET.劻(features,nullptr,&mirror);
        printf(" %.6f %.6f",value,mirror);
    }
    printf(" %.6f\\n",finishMargin(分));
    for(auto& cmd:剉)if(scanf("%lf%lf%d",&cmd.卅,&cmd.卆,&cmd.匽)!=3)return 3;
}}
"""


def run(args):
    cc, ref = args.compiler.resolve(), args.referee.resolve()
    env = {**os.environ,"PATH":str(cc.parent)+os.pathsep+os.environ["PATH"]}
    source = build(pace=True).split("M m[2];decide(n,m);",1)[0]+PROBE
    games, combined = [], []
    with TemporaryDirectory() as td:
        cpp, exe = Path(td)/"value.cpp", Path(td)/"value.exe"
        cpp.write_bytes(source.encode())
        subprocess.run([cc,*FLAGS,cpp,"-o",exe],env=env,check=True)
        for replay in args.games:
            tape,n = fixture(ref,replay,500)
            text = subprocess.run([exe],input=tape.encode(),stdout=subprocess.PIPE,
                                  env=env,check=True,timeout=30).stdout.splitlines()
            if len(text)!=n:
                raise ValueError(f"Incomplete value trace at {replay}")
            positions = [list(map(float,line.split())) for line in text[1:]]
            combined.extend(positions)
            extremes = sorted(positions,key=lambda v:abs(v[1]+v[3]),reverse=True)[:3]
            games.append(dict(game=int(replay.stem),analysis=measure(positions),examples=extremes))
    report = dict(probe_sha256=sha256(source.encode()).hexdigest(),
                  fields=["turn","own","own_reflected","opponent","opponent_reflected","finish_margin"],
                  all_games=measure(combined),games=games)
    args.output.write_text(json.dumps(report,indent=2)+"\n","utf8",newline="\n")
    print(report["all_games"])


def measure(rows):
    zero_sum = [abs(own+opp) for _,own,_,opp,_,_ in rows]
    reflection = [(abs(own-own_m)+abs(opp-opp_m))/2 for _,own,own_m,opp,opp_m,_ in rows]
    return dict(states=len(rows),mean_zero_sum_error=statistics.mean(zero_sum),
                mean_reflection_error=statistics.mean(reflection),
                same_clear_sign=sum(min(own,opp)>.1 or max(own,opp)<-.1 for _,own,_,opp,_,_ in rows))


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("compiler","referee","output"):
        p.add_argument(key,type=Path)
    p.add_argument("games",type=Path,nargs="+")
    run(p.parse_args())
