"""Compare full-turn tree work on identical official inputs and equal wall-clock budgets."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import statistics
import subprocess
from tempfile import TemporaryDirectory

from build_c1 import BASE, DIGEST, ROOT, build
from measure_c1 import FLAGS, GAMES, fixture, original_replay
from bench_time_budget import replay


def gate_forks(referee, path, work, serial, candidate):
    # Same recorded replies and continuations after each single-turn intervention.
    sidecar = work / "commands.txt"
    changed = [i for i in range(1,len(serial)) if serial[i] != candidate[i]]
    stats = dict(changed=len(changed), candidate_better=0, serial_better=0, equal=0,
                 earlier_own_gate=0, later_own_gate=0)
    if not changed:
        return stats
    sidecar.write_text("".join(f"{i} {name} {moves[i]}\n" for i in changed
                               for name,moves in (("serial",serial),("candidate",candidate))),"ascii")
    outcomes = {}
    def visit(turn, name, horizon, ours, theirs, winner, gained, lost):
        outcomes[turn,name] = (ours, theirs)
    result = replay(referee,path,gate_joint_candidates=sidecar,observe_gate_joint=visit)
    if not result["same_duration"] or not result["same_winner"]:
        raise ValueError("Changed factual replay in gate fork")
    for i in changed:
        old, new = outcomes[i,"serial"], outcomes[i,"candidate"]
        a, b = old[1]-old[0], new[1]-new[0]
        stats["candidate_better" if b>a else "serial_better" if b<a else "equal"] += 1
        stats["earlier_own_gate"] += new[0] < old[0]
        stats["later_own_gate"] += new[0] > old[0]
    return stats

def instrument(code, batch):
    before, after = "int 樞=槤 n;", "int 樛 椏 int 模="
    if code.count(before) != 1 or code.count(after) != 1:
        raise ValueError("Missing work counters")
    code = "static int addedVisits;\n" + code.replace(after, "addedVisits=剈->n-樞;" + after)
    end = code.rindex("fflush(stdout 椢}")
    counters = "virtualBatch::fullGroups,virtualBatch::scalarLeaves,virtualBatch::visits" if batch else "0,0,0"
    reset = "virtualBatch::fullGroups=virtualBatch::scalarLeaves=virtualBatch::visits=0;" if batch else ""
    return code[:end] + f"""
        fflush(stdout);
        fprintf(stderr,"%d %d %.6f %d %d %d\\n",n,addedVisits,勤(),{counters});
        addedVisits=0;{reset}
        for(auto& cmd:剉)if(scanf("%lf%lf%d",&cmd.卅,&cmd.卆,&cmd.匽)!=3)return 3;
    }}}}
    """

def run(args):
    compiler = args.compiler.resolve()
    env = {**os.environ,"PATH":str(compiler.parent)+os.pathsep+os.environ["PATH"]}
    inputs = {gid:fixture(args.referee.resolve(),original_replay(args.replays,gid),64) for gid in GAMES}
    candidate = build(True)
    out = {}
    with TemporaryDirectory() as td:
        tmp = Path(td)
        bots = {}
        for name in ("serial", "cross_branch", "audit"):
            cpp, exe = tmp / (name+".cpp"), tmp / (name+".exe")
            cpp.write_bytes(instrument(BASE.read_text("utf8") if name == "serial" else candidate, name != "serial").encode())
            checks = ["-DC1_CHECK_LEAVES"] if name == "audit" else []
            subprocess.run([compiler,*FLAGS,"-DC1_TRACE",*checks,cpp,"-o",exe],env=env,check=True)
            bots[name] = exe
        def measure(name, budget, first, data, turns):
            run_env = {**env,"MPR_BUDGET":str(budget),"MPR_BUDGET1":str(first)}
            p = subprocess.run([bots[name]],input=data.encode(),capture_output=True,check=True,timeout=120,env=run_env)
            rows = [tuple(map(float,line.split())) for line in p.stderr.splitlines()]
            if [r[0] for r in rows] != list(range(1,turns+1)) or len(p.stdout.splitlines()) != 2*turns:
                raise ValueError(f"Incomplete {name} run")
            commands = p.stdout.decode("ascii").splitlines()
            moves = [" ".join(commands[i:i+2]) for i in range(0,len(commands),2)]
            return rows, moves
        audited = sum(int(row[3])*4 for data, turns in inputs.values()
                      for row in measure("audit",8.5,130,data,turns)[0])
        if not audited:
            raise ValueError("No cross-branch leaves checked")
        for budget, first in ((8.5,130),(38,550)):
            totals = {name:[] for name in ("serial","cross_branch")}
            games = {str(g):{} for g in GAMES}
            wins, pairs = 0, []
            decisions = {}
            for rep in range(2):
                for ix,(gid,(data,turns)) in enumerate(inputs.items()):
                    counts = {}
                    for name in list(totals)[::(-1 if (ix+rep)%2 else 1)]:
                        trace,moves = measure(name,budget,first,data,turns)
                        rows = trace[1:]
                        if rep == 0:
                            decisions[gid,name] = moves
                        totals[name].extend(rows)
                        counts[name]=sum(r[1] for r in rows)
                        games[str(gid)].setdefault(name,[]).append(int(counts[name]))
                    ratio = counts["cross_branch"] / counts["serial"]
                    wins += ratio > 1
                    pairs.append(ratio)
            forks = {str(gid):gate_forks(args.referee.resolve(),original_replay(args.replays,gid),tmp,
                                         decisions[gid,"serial"],decisions[gid,"cross_branch"]) for gid in GAMES}
            out[str(budget)] = dict(games=games,paired_runs_faster=wins,
                                    median_paired_visit_ratio=statistics.median(pairs), changed_action_forks=forks,
                                    fork_totals={k:sum(r[k] for r in forks.values()) for k in next(iter(forks.values()))})
            for name,rows in totals.items():
                times=sorted(r[2] for r in rows)
                full=sum(r[3]*4 for r in rows); scalar=sum(r[4] for r in rows)
                out[str(budget)][name]=dict(ordinary_turns=len(rows),visits=int(sum(r[1] for r in rows)),
                    median_ms=statistics.median(times),p95_ms=times[int(.95*(len(times)-1))],
                    max_ms=max(times), batched_leaves=int(full),scalar_fallback_leaves=int(scalar),
                    full_batch_fraction=full/(full+scalar) if full+scalar else None)
    return dict(baseline_sha256=DIGEST,candidate_sha256=sha256(candidate.encode()).hexdigest(),
                candidate_utf16=len(candidate.encode("utf-16-le"))//2,
                checked_batched_leaves=audited, budgets=out)

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler","referee","output"):
        cli.add_argument(name,type=Path)
    cli.add_argument("--replays",type=Path,default=ROOT/"bin/v105_research")
    args=cli.parse_args()
    report=run(args)
    args.output.write_text(json.dumps(report,indent=2)+"\n","utf8",newline="\n")
    print(report["checked_batched_leaves"], {b:v["median_paired_visit_ratio"] for b,v in report["budgets"].items()})
