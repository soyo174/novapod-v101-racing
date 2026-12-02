"""Replay completed fixtures, compare gate arrival times, and audit opponent forecasts."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "local"))
from replay import replay


def action_matches(predicted, actual, pod):
    x, y, power = actual.split()[:3]
    power = {"BOOST": -2, "SHIELD": -1}.get(power, power)
    px, py, pp = predicted
    angle = math.atan2(int(y) - pod[1], int(x) - pod[0])
    other_angle = math.atan2(py - pod[1], px - pod[0])
    return int(power) == pp and abs(math.remainder(angle - other_angle, 2 * math.pi)) < math.radians(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("report", "replays", "referee", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    data = json.loads(args.report.read_bytes())
    rows, margins, predictions = [], defaultdict(list), Counter()
    for result in data["matches"]:
        if result["end"] != "referee":
            continue
        seed, seat = result["seed"], result["seat"]
        name = f"{seed}-{seat}"
        path = args.replays / (name + ".json")
        gates, states = [], []
        replayed = replay(args.referee.resolve(), path, observe_gate=lambda t, p, g: gates.append((t, p, g)),
                          effect_seat=seat, observe_turn=lambda t, pods: states.append(pods))
        if not (replayed["same_duration"] and replayed["same_winner"]):
            raise ValueError(f"Could not recreate {name}")
        arrivals = [{}, {}]
        for turn, pod, gate in gates:
            arrivals[pod // 2].setdefault(gate, turn + 1)
        for gate in arrivals[0].keys() & arrivals[1].keys():
            margins[gate].append(arrivals[1-seat][gate] - arrivals[seat][gate])
        rows.append(dict(seed=seed, seat=seat, outcome=result.get("reason"), won=result["won"],
                         candidate_gate_turns=arrivals[seat], opponent_gate_turns=arrivals[1-seat]))
        trace = args.replays / (name + ".trace")
        if not trace.exists():
            continue
        moves = [f["stdout"].splitlines() for f in json.loads(path.read_bytes())["frames"]
                 if "stdout" in f and f["agent"] == 1-seat]
        for line in trace.read_text().splitlines():
            if not line.startswith("forecast "):
                continue
            tick, top, second, *commands = map(int, line.split()[1:])
            if not 0 <= tick < len(moves) or len(commands) != 6:
                raise ValueError(f"Bad forecast in {trace}")
            rival = states[tick][2*(1-seat):2*(1-seat)+2]
            own = states[tick][2*seat:2*seat+2]
            near = min((p[0]-q[0])**2+(p[1]-q[1])**2 for p in rival for q in own) <= 1600**2
            correct = [action_matches(commands[3*i:3*i+3], moves[tick][i], rival[i]) for i in range(2)]
            for group in ["all", "near" if near else "separated",
                          "confident" if top > 2 * second else "uncertain"]:
                predictions[group + "_turns"] += 1
                predictions[group + "_pod_hits"] += sum(correct)
                predictions[group + "_joint_hits"] += int(all(correct))
    summary = dict(fixtures=len(rows),
                   lead_turns={g: {"paired_finishes": len(a), "median": median(a)}
                               for g, a in sorted(margins.items())},
                   forecasts=dict(predictions), races=rows)
    args.output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "races"}))


if __name__ == "__main__":
    main()
