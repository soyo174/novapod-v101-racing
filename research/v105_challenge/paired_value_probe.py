"""Compare the deployed value estimate on same-map wins and losses at race landmarks."""
import argparse
from collections import defaultdict
import csv
import json
import os
from pathlib import Path
import subprocess
import tempfile

from bench_time_budget import fixture
from build_reply_risk import BASE


def split_pairs(rows):
    groups = defaultdict(list)
    for r in rows:
        if r["verified"]:
            groups[r["submission"], r["opponent_agent"], r["seed"], r["course_sha256"]].append(r)
    for matches in groups.values():
        if (len(matches) == 2 and {r["seat"] for r in matches} == {0, 1}
                and {r["outcome"] for r in matches} == {"W", "L"}):
            yield sorted(matches, key=lambda r: r["outcome"], reverse=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("index", type=Path)
    p.add_argument("cache", type=Path)
    p.add_argument("compiler", type=Path)
    p.add_argument("referee", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    pairs = list(split_pairs(json.loads(args.index.read_bytes())["matches"]))
    needed = {r["game_id"] for pair in pairs for r in pair}
    logs = {}
    for f in args.cache.rglob("*.json"):
        if f.stem.isdigit() and int(f.stem) in needed:
            o = json.loads(f.read_bytes())
            if (o.get("log") or o).get("game_id") == int(f.stem):
                logs[int(f.stem)] = f
    env = os.environ.copy()
    env["PATH"] = str(args.compiler.parent) + os.pathsep + env["PATH"]
    head, _ = BASE.read_text(encoding="utf8").split("M m 椡,e 椡;", 1)
    tail = """
float estimate=0;
for(int side=0;side<2;++side){
    alignas(64) F features[剁],value;
    卻(分,side,features);
    for(int mirror=0;mirror<2;++mirror){
        if(mirror)凯(features);
        NET.劻(features,nullptr,&value);
        estimate+=(side?-value:value);
    }
}
printf("%.8f\\n",estimate*.25f);
for(auto& command:剉)
    if(scanf("%lf%lf%d",&command.卅,&command.卆,&command.匽)!=3)return 3;
}}
"""
    with tempfile.TemporaryDirectory() as tmp, args.output.open("x", newline="") as out:
        code = Path(tmp) / "probe.cpp"
        exe = code.with_suffix(".exe")
        code.write_text(head + tail, encoding="utf8")
        subprocess.run([args.compiler, "-std=c++17", "-O3", "-march=native", code, "-o", exe],
                       env=env, check=True)
        writer = csv.writer(out)
        writer.writerow(["opponent", "submission", "seed", "gate", "win_game", "loss_game",
                         "win_value", "loss_value", "gap_won", "gap_lost"])
        for win, loss in pairs:
            values = []
            count = min(5, *(len(r[k]) for r in (win,loss) for k in ("gate_turns_us","gate_turns_them")))
            if not count:
                continue
            for r in (win, loss):
                # The first team to reach this gate triggers the measurement for both seats.
                turns = [min(a,b) for a,b in zip(r["gate_turns_us"][:count], r["gate_turns_them"][:count])]
                data, _ = fixture(args.referee, logs[r["game_id"]], turns[-1]+1)
                measured = subprocess.run([exe], input=data, text=True, capture_output=True, env=env,
                                          timeout=30, check=True)
                scores = [float(v) for v in measured.stdout.splitlines()]
                values.append([scores[t] for t in turns])
            for i in range(count):
                writer.writerow([win["opponent"], win["submission"], win["seed"], i+1,
                                 win["game_id"], loss["game_id"], values[0][i], values[1][i],
                                 win["gate_turns_us"][i]-win["gate_turns_them"][i],
                                 loss["gate_turns_us"][i]-loss["gate_turns_them"][i]])


if __name__ == "__main__":
    main()
