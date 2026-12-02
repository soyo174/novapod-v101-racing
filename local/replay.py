"""Replay CodinGame API JSON with the local Legend referee, including seat order."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess


def replay(referee, path, observe_turn=None, observe_contact=None, observe_choice=None, observe_shield=None,
           observe_effect=None, observe_gate=None, effect_seat=None, observe_transfer=None,
           observe_gate_power=None, observe_gate_power_counts=None, gate_joint_candidates=None,
           observe_gate_joint=None, below_normal=False, observe_end_passes=None, timeout=15):
    game = json.loads(path.read_bytes())
    game = game.get("log", game)
    coords = next(s[4:] for s in game["game_options"].splitlines() if s.startswith("map=")).split()
    init = [f"{x} {y}" for x, y in zip(coords[::2], coords[1::2])]
    turns = [[], []]
    observations = {}
    for frame in game["frames"]:
        if "stdout" not in frame or "agent" not in frame:
            continue
        seat = frame["agent"]
        index = len(turns[seat])
        turns[seat].append(frame["stdout"].splitlines())
        for line in frame.get("stderr", "").splitlines():
            if line.startswith("obs "):
                observations[seat, index] = list(map(int, line.split()[1:]))
    commands = ["###Validate", str(len(init)), *init]
    for a, b in zip(*turns):
        commands.extend(a[:2] + b[:2])
    command = [referee, "-contacts"] if observe_contact else [referee]
    if observe_choice:
        seat = next(a["index"] for a in game["agents"] if a.get("me"))
        command = [referee, f"-audit{seat}"]
    if observe_shield:
        seat = next(a["index"] for a in game["agents"] if a.get("me"))
        command = [referee, f"-shield{seat}"]
    if observe_effect or observe_gate or observe_transfer:
        seat = effect_seat if effect_seat is not None else next(a["index"] for a in game["agents"] if a.get("me"))
        if seat not in (0, 1):
            raise ValueError("The physical seat must be 0 or 1")
        command = [referee, f"-{'transfers' if observe_transfer else 'effects'}{seat}"]
    if observe_gate_power or observe_gate_power_counts or gate_joint_candidates is not None:
        seat = effect_seat if effect_seat is not None else next(a["index"] for a in game["agents"] if a.get("me"))
        if seat not in (0, 1):
            raise ValueError("The physical seat must be 0 or 1")
        if gate_joint_candidates is not None:
            command = [referee, f"-gate-joints{seat}", gate_joint_candidates]
        else:
            command = [referee, f"-gate-powers{seat}"]
    flags = getattr(subprocess,"CREATE_NO_WINDOW",0)
    if below_normal:
        flags |= getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0)
    proc = subprocess.run(command, input="\n".join(commands)+"\n", text=True,
                          capture_output=True, encoding="utf-8", timeout=timeout, check=True,
                          creationflags=flags)
    trace = proc.stderr.splitlines()
    if (observe_effect or observe_gate) and "effects-v1" not in trace:
        raise ValueError(f"{referee} did not confirm event tracing; build the current local/referee/referee.go")
    if observe_transfer and "transfers-v1" not in trace:
        raise ValueError(f"{referee} did not confirm collision transfer tracing")
    if (observe_gate_power or observe_gate_power_counts) and "gate-powers-v1" not in trace:
        raise ValueError(f"{referee} did not confirm gate power labels")
    if gate_joint_candidates is not None and "gate-joints-v1" not in trace:
        raise ValueError(f"{referee} did not confirm gate joint labels")
    lines = proc.stdout.splitlines()
    matched = tested = 0
    mismatch = None
    counts = [0, 0]
    for j, line in enumerate(lines):
        if line.startswith("###Output "):
            seat = int(line.split()[1])
            if observe_turn is not None and seat == 0:
                pods = [tuple(map(int, row.split())) for row in lines[j-4:j]]
                observe_turn(counts[seat], pods)
            expected = observations.get((seat, counts[seat]))
            if expected is not None:
                actual = [int(x) for row in lines[j-4:j] for x in row.split()]
                tested += 1
                if expected == actual:
                    matched += 1
                elif mismatch is None:
                    mismatch = {"turn": counts[seat], "seat": seat, "expected": expected, "actual": actual}
            counts[seat] += 1
    terminal = next((s.split() for s in reversed(lines) if s.startswith("###End ")), None)
    if observe_end_passes is not None:
        if terminal is None or len(terminal) != 15:
            raise ValueError(f"Missing terminal four-pod pass counts for {path}")
        observe_end_passes(tuple(map(int, terminal[11:15])))
    if observe_contact:
        for line in proc.stderr.splitlines():
            if line.startswith("contact "):
                fields = line.split()
                observe_contact(*map(int, fields[1:4]), *map(float, fields[4:]))
    if observe_choice:
        for line in proc.stderr.splitlines():
            if line.startswith("choice "):
                _,turn,mask,actual,hit,clear = line.split()
                observe_choice(int(turn),int(mask),float(actual),float(hit),float(clear))
    if observe_shield:
        for line in proc.stderr.splitlines():
            if line.startswith("shield "):
                _,turn,pod,velocity,position = line.split()
                observe_shield(int(turn),int(pod),float(velocity),float(position))
    if observe_effect:
        for line in proc.stderr.splitlines():
            if line.startswith("effect "):
                observe_effect(*map(int,line.split()[1:]))
    if observe_gate:
        for line in proc.stderr.splitlines():
            if line.startswith("gate "):
                observe_gate(*map(int,line.split()[1:]))
    if observe_transfer:
        for line in proc.stderr.splitlines():
            if line.startswith("transfer "):
                observe_transfer(*map(int,line.split()[1:]))
    if observe_gate_power or observe_gate_power_counts or observe_gate_joint:
        for line in trace:
            if observe_gate_power and line.startswith("gate_power "):
                params = line.split()[1:]
                observe_gate_power(*map(int,params[:4]), params[4]=="true", *map(int,params[5:]))
            elif observe_gate_power_counts and line.startswith("gate_power_counts "):
                observe_gate_power_counts(*map(int,line.split()[1:]))
            elif observe_gate_joint and line.startswith("gate_joint "):
                _, turn, candidate, *params = line.split()
                observe_gate_joint(int(turn), candidate, *map(int,params))
    expected_turns = [len(x) for x in turns]
    winner = int(terminal[1]) if terminal else None
    scores = game.get("scores", [])
    expected_winner = -1 if len(scores) == 2 and scores[0] == scores[1] else game["ranking"][0]
    return {"game": path.stem, "same_winner": winner == expected_winner,
            "same_duration": counts == expected_turns, "online_turns": expected_turns,
            "local_ending": terminal[3] if terminal and len(terminal)>3 else None,
            "local_turns": counts, "observations": tested, "exact_observations": matched,
            "first_mismatch": mismatch}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("referee", type=Path)
    parser.add_argument("games", nargs="+", type=Path)
    parser.add_argument("--jobs", type=int, default=1, help="number of independent referee processes")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(lambda p: replay(args.referee.resolve(), p), args.games))
    print(json.dumps(results, indent=2))
    raise SystemExit(int(any(not (r["same_winner"] and r["same_duration"]) or
                             r["observations"] != r["exact_observations"] for r in results)))
