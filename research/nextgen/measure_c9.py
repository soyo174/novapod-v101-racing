"""Count additional rescue opportunities on archived V105.1 games, at equal work."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from build_c1 import ROOT, DIGEST
from build_c9 import build
from measure_c1 import FLAGS, original_replay

sys.path.insert(0, str(ROOT / "research/v105_challenge"))
from bench_time_budget import fixture, replay
from build_candidate import once


def instrument(source):
    source = once(source, "I r16(", "int budgetSteps,entered,oldCover,oldAct,newCover,newAct; I r16(")
    source = once(source, "刦|=0?剠>=900:毐>=匝", "刦|=剠>=budgetSteps")
    source = once(source, "int teamAction =", "entered=1;oldCover=創[m];oldAct=剷[m];int teamAction =")
    source = once(source, "椎 剷[m]汰 t<7", "newCover=創[m];newAct=剷[m];椎 剷[m]汰 t<7")
    prefix, _ = source.split("M m 椡,e 椡;", 1)
    return prefix + """
        if(n>1 && 分.凇[0]<26) {
            for(int steps : {900, 3600}) {
                int action=-1, roots[2]={-1,-1};float v=0;M replies[2];
                budgetSteps=steps;entered=oldCover=newCover=0;oldAct=newAct=-1;
                int forced=r16(action,roots,v,replies);
                printf("%d %d %d %d %d %d %d %d %d",n,分.凇[0],steps,
                       entered,oldCover,newCover,oldAct,newAct,forced);
                if (newAct != oldAct) {
                    int raw[4];Y order[4];alignas(64) float f[剁];卻(分,0,f,raw);
                    for(int pod=0;pod<4;++pod)order[pod]=raw[pod];
                    for(int action:{oldAct,newAct}){
                        M command[2];劓(分,order,0,action,command);
                        for(auto move:command)printf(" %.0f %.0f %d",move.卅,move.卆,move.匽);
                    }
                }
                puts("");
            }
        }
        for(auto& cmd:剉) if(scanf("%lf%lf%d",&cmd.卅,&cmd.卆,&cmd.匽)!=3)return 3;
    }}
"""


def fork_reset(referee, path, tmp, turn, flat_commands):
    raw = json.loads(path.read_bytes())
    log = raw.get("log", raw)
    seat = next(a["index"] for a in log["agents"] if a.get("me"))
    frames = [f for f in log["frames"] if f.get("agent") == seat and "stdout" in f]
    horizon = min(16, len(frames) - turn)
    if flat_commands:
        lines = []
        for i in (0, 3):
            x, y, power = flat_commands[i:i + 3]
            lines.append(f"{x} {y} " + {-1:"SHIELD", -2:"BOOST"}.get(power, str(power)))
        frames[turn]["stdout"] = "\n".join(lines)
    local = tmp / "fork.json"
    local.write_text(json.dumps(log), "utf8")
    resets = []
    def crossed(t, pod, gate):
        if pod // 2 == seat and turn <= t < turn + horizon:
            resets.append(t - turn + 1)
    result = replay(referee, local, observe_gate=crossed)
    if not flat_commands and not (result["same_duration"] and result["same_winner"]):
        raise ValueError("Factual fork failed replay verification")
    return dict(horizon=horizon, first_team_gate=min(resets, default=None))


def run(args):
    compiler = args.compiler.resolve()
    env = {**os.environ, "PATH": str(compiler.parent) + os.pathsep + os.environ["PATH"]}
    frozen_seeds = set()
    for panel in ("base25", "holdout20"):
        f = ROOT / f"research/v105_pipeline/eval_seeds_{panel}.json"
        frozen_seeds.update(json.loads(f.read_bytes())["seeds"])
    index = ROOT / "research/v105_challenge/top10_41888853.json"
    games = sorted([r for r in json.loads(index.read_bytes())["matches"] if r["verified"]
                    and r["submission"] == 41887535 and r["opponent"] != "Kamisato111"
                    and r["seed"] not in frozen_seeds], key=lambda r:r["game_id"])
    counters = {900:Counter(), 3600:Counter()}
    changes = []
    turns = 0
    source = build()
    with TemporaryDirectory() as dirname:
        tmp = Path(dirname)
        cpp, exe = tmp / "probe.cpp", tmp / "probe.exe"
        cpp.write_bytes(instrument(source).encode("utf8"))
        subprocess.run([compiler, *FLAGS, cpp, "-o", exe], check=True, env=env)
        for game in games:
            game_id = game["game_id"]
            path = original_replay(args.replays, game_id)
            data, n = fixture(args.referee.resolve(), path, 501)
            turns += n
            output = subprocess.run([exe], input=data.encode(), capture_output=True, env=env,
                                    check=True, timeout=90).stdout
            for line in output.splitlines():
                t, timer, steps, entered, old, new, before, after, forced, *moves = map(int, line.split())
                if len(moves) != (12 if before != after else 0):
                    raise ValueError("Incomplete rescue commands")
                c = counters[steps]
                c["eligible_turns"] += 1
                c["searched_turns"] += entered
                c["any_path"] += old > 0
                c["all_three_before"] += old == 3
                c["all_three_after"] += new == 3
                c["coverage_improved"] += new > old
                c["changed_first_action"] += before != after
                if new > old:
                    change=dict(game=game_id,turn=t,timer=timer,steps=steps,old=old,new=new,
                                before=before,after=after,emergency_override=bool(forced))
                    if moves:
                        change["fixed_command_forks"] = {
                            name:fork_reset(args.referee.resolve(), path, tmp, t-1, cmds)
                            for name, cmds in (("recorded", []),("original_rescue",moves[:6]),("team_rescue",moves[6:]))
                        }
                    changes.append(change)
    return dict(baseline_sha256=DIGEST, candidate_sha256=sha256(source.encode()).hexdigest(),
                replay_index_sha256=sha256(index.read_bytes()).hexdigest(),
                games=[g["game_id"] for g in games], outcomes=dict(Counter(g["outcome"] for g in games)),
                game_count=len(games), turns=turns, budgets=counters, changes=changes,
                condition="Recorded observations and commands; rescue only. Previous tree value defaults to zero.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "referee", "output"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--replays", type=Path, default=ROOT / "bin/v105_research")
    args = cli.parse_args()
    report = run(args)
    args.output.write_text(json.dumps(report, indent=2) + "\n", "utf8", newline="\n")
    print(report["game_count"], report["turns"], report["budgets"])
