"""Measure both teams' gate times and the opponent's straight-coast commands in replays."""
import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "local"))
from replay import replay


def measure(referee, recording):
    raw = json.loads(recording.read_bytes())
    game = raw.get("log", raw)
    seat = next(a["index"] for a in game["agents"] if a.get("me"))
    opponent = 1 - seat
    commands = [f["stdout"].splitlines() for f in game["frames"]
                if f.get("agent") == opponent and "stdout" in f]
    gate_times = [[], []]
    last_gate = [None] * 4
    passed = [0] * 4
    last_shield = [-10, -10]
    count = coasts = near_coasts = 0

    def observe(turn, pods):
        nonlocal count, coasts, near_coasts
        for j, pod in enumerate(pods):
            if last_gate[j] is not None and last_gate[j] != pod[5]:
                passed[j] += 1
            last_gate[j] = pod[5]
        for team in (0, 1):
            if max(passed[team*2:team*2+2]) > len(gate_times[team]):
                gate_times[team].append(turn)
        if turn >= len(commands):
            return
        for k, line in enumerate(commands[turn][:2]):
            x, y, power = line.split()[:3]
            if power.upper() == "SHIELD":
                last_shield[k] = turn
            pod = pods[2 * opponent + k]
            if turn == 0 or pod[4] < 0 or turn - last_shield[k] <= 4:
                continue
            count += 1
            direction = math.degrees(math.atan2(int(y) - pod[1], int(x) - pod[0]))
            if power == "0" and abs((direction - pod[4] + 180) % 360 - 180) <= 2:
                coasts += 1
                near_coasts += any(math.hypot(p[0]-pod[0], p[1]-pod[1]) < 1800
                                   for p in pods[2*seat:2*seat+2])

    result = replay(referee, recording, observe_turn=observe)
    scores = game["scores"]
    options = dict(line.split("=", 1) for line in game["game_options"].splitlines() if "=" in line)
    geometry = " ".join(options["map"].split())
    return dict(game_id=game.get("game_id", recording.stem), seat=seat, seed=int(options["seed"]),
                course_sha256=hashlib.sha256(geometry.encode("ascii")).hexdigest(),
                outcome="W" if scores[seat] > scores[opponent] else
                        "L" if scores[seat] < scores[opponent] else "D",
                verified=result["same_duration"] and result["same_winner"],
                reason=result["local_ending"], gate_turns_us=gate_times[seat],
                gate_turns_them=gate_times[opponent], opponent_observations=count,
                straight_coasts=coasts, straight_coasts_near_us=near_coasts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("referee", type=Path)
    parser.add_argument("recordings", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = [measure(args.referee, f) for f in sorted(args.recordings.glob("*.json"))]
    if not rows:
        parser.error("No replay JSONs in the input directory")
    args.output.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
