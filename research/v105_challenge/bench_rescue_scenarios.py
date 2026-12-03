"""Compare which emergency opponent scenarios get searched on recorded states."""
import argparse
import csv
import os
from pathlib import Path
import subprocess
import tempfile

from bench_time_budget import fixture
from build_candidate import ROOT, once


def instrument(path):
    s = path.read_bytes().decode("utf8")
    s = once(s, "I r16(", "int expanded[3],solutions[3];I r16(")
    s = once(s, "劤(q 汫", "++expanded[s];劤(q 汫")
    s = once(s, "I m=剿", "for(int i=0;i<3;++i)for(auto& pod:剓)for(auto& act:pod)"
             "solutions[i]+=act[i]>0;I m=剿")
    keep, tail = s.split("M m 椡,e 椡;", 1)
    if tail.count("樀(n,m,e)") != 1:
        raise ValueError("Unexpected submission main loop")
    # Keep production state tracking. Reconcile each observation with the real
    # commands from that game. Call only the emergency planner on eligible turns.
    return keep + """
if(n>1&&分.凇[0]<26){
    int action=-1,candidates[2]={-1,-1};float value=0;M enemy[2];
    for(int i=0;i<3;++i)expanded[i]=solutions[i]=0;
    auto start=勤();r16(action,candidates,value,enemy);
    printf("%d %d %d %d %d %d %d %.4f\\n",n,expanded[0],expanded[1],expanded[2],
           solutions[0],solutions[1],solutions[2],勤()-start);
}
for(auto& command:剉)
    if(scanf("%lf%lf%d",&command.卅,&command.卆,&command.匽)!=3)return 3;
}}
"""


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("compiler", type=Path)
    p.add_argument("referee", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("recordings", type=Path, nargs="+")
    a = p.parse_args()
    env = os.environ.copy()
    env["PATH"] = str(a.compiler.parent) + os.pathsep + env["PATH"]
    observations = [(r.stem, fixture(a.referee, r, 501)[0]) for r in a.recordings]
    sources = [("baseline", "novapod_v105_1_time_candidate.cpp"),
               ("shared", "novapod_v105_rescue_share.cpp")]
    with tempfile.TemporaryDirectory() as tmp, a.output.open("x", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["variant", "game", "turn", "nodes0", "nodes1", "nodes2",
                         "paths0", "paths1", "paths2", "ms"])
        bots = {}
        for name, source in sources:
            cpp = Path(tmp) / (name + ".cpp")
            cpp.write_text(instrument(ROOT / "experiments" / source), encoding="utf8")
            bots[name] = cpp.with_suffix(".exe")
            subprocess.run([a.compiler, "-std=c++17", "-O3", "-march=native", cpp, "-o", bots[name]],
                           check=True, env=env)
        for i, (game, data) in enumerate(observations):
            for name in list(bots)[::(-1 if i % 2 else 1)]:
                run = subprocess.run([bots[name]], input=data, text=True, capture_output=True,
                                     timeout=45, env=env, check=True)
                for row in run.stdout.splitlines():
                    writer.writerow([name, game, *row.split()])


if __name__ == "__main__":
    main()
