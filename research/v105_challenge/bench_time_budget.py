"""Compare two decision loops on identical recorded observations and commands."""
import argparse
import csv
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from build_candidate import ROOT, once

sys.path.insert(0, str(ROOT / "local"))
from replay import replay


def fixture(referee, recording, limit):
    game = json.loads(recording.read_bytes())
    game = game.get("log", game)
    seat = next(a["index"] for a in game["agents"] if a.get("me"))
    coords = next(s[4:] for s in game["game_options"].splitlines() if s.startswith("map="))
    commands = [f["stdout"].splitlines()[:2] for f in game["frames"]
                if f.get("agent") == seat and "stdout" in f]
    lines = ["3", str(len(coords.split()) // 2), coords]

    def observe(turn, pods):
        if turn >= limit:
            return
        pods = pods[2:] + pods[:2] if seat else pods
        lines.extend(" ".join(map(str, pod)) for pod in pods)
        for action in commands[turn]:
            x, y, power = action.split()[:3]
            power = {"SHIELD": "-1", "BOOST": "-2"}.get(power.upper(), power)
            lines.append(f"{x} {y} {power}")

    result = replay(referee, recording, observe_turn=observe)
    if not result["same_duration"] or not result["same_winner"]:
        raise ValueError(f"Replay differs from official result for {recording.stem}")
    return "\n".join(lines) + "\n", min(limit, result["online_turns"][seat])


def instrument(source, candidate):
    source = "int benchStart,benchCount;double benchTarget;\n" + source
    source = once(source, "int 樞=槤 n;", "benchStart=槤 n;int 樞=槤 n;")
    source = once(source, "int 樛 椏 int 模=", "benchCount=槤 n-benchStart;benchTarget=橘;int 樛 椏 int 模=")
    source = once(source, "剒=勲(", "benchCount=0;benchTarget=0;剒=勲(")
    # Restore the recorded command after measuring each decision, so the next
    # observation is reconciled against what the archived bot actually did.
    end = "}}" if candidate else "fflush(stdout 椢}"
    if not source.rstrip().endswith(end):
        raise ValueError("Unrecognized end of the turn loop")
    before = source.rstrip()[:-len(end)]
    if not candidate:
        before += "fflush(stdout);"
    return before + """
fprintf(stderr,"%d %d %.2f %.4f\\n",n,benchCount,benchTarget,勤());
for(auto& cmd:剉)if(scanf("%lf%lf%d",&cmd.卅,&cmd.卆,&cmd.匽)!=3)return 3;
}}
"""


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--referee", type=Path, required=True)
    p.add_argument("--compiler", type=Path, required=True)
    p.add_argument("--turns", type=int, default=80)
    p.add_argument("--repeats", type=int, default=2)
    p.add_argument("--csv", type=Path, required=True)
    p.add_argument("recordings", nargs="+", type=Path)
    args = p.parse_args()
    env = os.environ.copy()
    for key in ("MPR_BUDGET", "MPR_BUDGET1"):
        env.pop(key, None)
    gcc = args.compiler.resolve()
    env["PATH"] = str(gcc.parent) + os.pathsep + env["PATH"]
    sources = {"baseline": ROOT / "versions/novapod_v105_1.cpp",
               "candidate": ROOT / "experiments/novapod_v105_1_time_candidate.cpp"}
    recordings = [(p.stem, *fixture(args.referee.resolve(), p, args.turns)) for p in args.recordings]
    with tempfile.TemporaryDirectory() as work, args.csv.open("x", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["game", "repeat", "version", "turn", "iterations", "target_ms", "elapsed_ms"])
        for name, path in sources.items():
            src = Path(work, name + ".cpp")
            src.write_bytes(instrument(path.read_text(encoding="utf8"), name == "candidate").encode())
            subprocess.run([gcc, "-std=c++17", "-O3", "-finput-charset=UTF-8", "-fexec-charset=UTF-8",
                            src, "-o", src.with_suffix(".exe")], env=env, check=True)
        for rep in range(args.repeats):
            for ix, (game, replay_input, count) in enumerate(recordings):
                versions = list(sources)
                if (rep + ix) % 2:
                    versions.reverse()
                for version in versions:
                    r = subprocess.run([Path(work, version + ".exe")], input=replay_input, env=env,
                                       text=True, capture_output=True, check=True, timeout=count + 30)
                    rows = [line.split() for line in r.stderr.splitlines()]
                    if len(rows) != count or len(r.stdout.splitlines()) != 2 * count:
                        raise ValueError(f"Incomplete observations: {game}, {version}")
                    for row in rows:
                        writer.writerow([game, rep, version, *row])
                    out.flush()


if __name__ == "__main__":
    main()
