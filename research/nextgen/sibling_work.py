"""Measure how many newly evaluated siblings a four-leaf batch could reuse."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from build_c1 import BASE, DIGEST, ROOT
from measure_c1 import FLAGS, GAMES, fixture, original_replay

def source():
    if sha256(BASE.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Unexpected V105.1 source")
    code = BASE.read_text("utf8")
    marker = "F 劲(N&X,I d)"
    hook = "楇 劲(Z,d);"
    if code.count(marker) != 1 or code.count(hook) != 1:
        raise ValueError("Missing search expansion")
    code = code.replace(marker, "static unsigned short childCount[刃];static int touched[刃],used;\n" + marker)
    code = code.replace(hook, """else {
        int parent = int(&X - 剈);
        if (!childCount[parent]) touched[used++] = parent;
        ++childCount[parent];
        劲(Z,d);
    }""")
    end = code.rindex("fflush(stdout 椢}")
    return code[:end] + """
        int leaves=0,batches=0,singles=0;
        for(int at=0;at<used;++at){
            int p=touched[at],count=childCount[p];childCount[p]=0;
            leaves+=count;batches+=(count+3)/4;singles+=count==1;
        }
        fprintf(stderr,"%d %d %d %d %d\\n",n,used,leaves,batches,singles);used=0;
        for(auto& cmd:剉)if(scanf("%lf%lf%d",&cmd.卅,&cmd.卆,&cmd.匽)!=3)return 3;
    }}
    """


def run(args):
    compiler = args.compiler.resolve()
    env = {**os.environ, "PATH": str(compiler.parent) + os.pathsep + os.environ["PATH"]}
    results = {}
    with TemporaryDirectory() as td:
        cpp, exe = Path(td) / "siblings.cpp", Path(td) / "siblings.exe"
        cpp.write_bytes(source().encode("utf8"))
        subprocess.run([compiler,*FLAGS,cpp,"-o",exe],env=env,check=True)
        for budget, first in ((8.5,130), (38,550)):
            rows = {}
            for gid in GAMES:
                data, n = fixture(args.referee.resolve(), original_replay(args.replays, gid), 64)
                proc = subprocess.run([exe], env={**env, "MPR_BUDGET":str(budget), "MPR_BUDGET1":str(first)},
                                      capture_output=True, input=data.encode(), check=True, timeout=120)
                trace = [list(map(int,line.split())) for line in proc.stderr.splitlines()]
                if [row[0] for row in trace] != list(range(1,n+1)) or len(proc.stdout.splitlines())!=n*2:
                    raise ValueError(f"Incomplete decisions on {gid}")
                parents, leaves, batches, singles = map(sum, zip(*(row[1:] for row in trace[1:])))
                rows[str(gid)] = dict(turns=n-1, parents=parents, leaves=leaves, batches=batches,
                                      single_child_parents=singles)
            totals = {k:sum(row[k] for row in rows.values()) for k in next(iter(rows.values()))}
            totals["occupied_fraction"] = totals["leaves"] / (4*totals["batches"])
            totals["useful_children_per_batch"] = totals["leaves"] / totals["batches"]
            results[str(budget)] = dict(games=rows, totals=totals)
    return dict(baseline_sha256=DIGEST, excluded="opening turns, terminal children and previously cached children",
                counting="New nonterminal children grouped by same parent per decision; perfect hindsight grouping.",
                budgets=results)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "referee", "output"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--replays", type=Path, default=ROOT / "bin/v105_research")
    args = cli.parse_args()
    result = run(args)
    args.output.write_text(json.dumps(result, indent=2) + "\n", "utf8", newline="\n")
    print({k:v["totals"] for k,v in result["budgets"].items()})
