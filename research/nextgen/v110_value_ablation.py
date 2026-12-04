"""Verify paired V110 races and measure each team's checkpoint droughts."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

from build_v110_pace import build

HERE = Path(__file__).resolve().parent
SPAR = HERE.parent/"v51_spar"
sys.path.insert(0,str(SPAR/"resident"))
sys.path.insert(0,str(SPAR))
from verify import replay, rows

OPENING, REGULAR = 126000, 12000
MODES = ("baseline","network-only","pace-only")
OPPONENTS = ("v20","v65")


def inspect_game(referee, directory, row, course):
    seat, turns = row["seat"],row["turns"]
    archive = json.loads((directory/"games"/f"{row['seed']}-{seat}.json").read_bytes())
    if archive["map"]!=course:
        raise ValueError(f"Changed course for {directory.name}, {row['seed']} seat {seat}")
    result = dict(row,course_sha256=sha256(" ".join(map(str,course)).encode()).hexdigest())
    if row["end"]!="referee":
        return result

    checkpoint_count = len(course)//2
    previous = None
    passed = [0]*4
    crossings = [[],[]]

    def observe(turn, checkpoints):
        nonlocal previous
        if previous is not None:
            advanced = [(a-b)%checkpoint_count for a,b in zip(checkpoints,previous)]
            for i,count in enumerate(advanced):
                passed[i] += count
            for side,events in enumerate(crossings):
                if sum(advanced[side*2:side*2+2]):
                    events.append(turn)
        previous = checkpoints

    state, counts, winner, reason = replay(referee,course,archive["actions"],observe)
    if (state,counts,winner==seat,reason)!=(row["state_sha256"],[turns,turns],row["won"],row["reason"]):
        raise ValueError(f"Referee mismatch for {directory.name}, {row['seed']} seat {seat}")
    final_passes = row["final_passes"]
    if any(b<a for a,b in zip(passed,final_passes)):
        raise ValueError(f"Inconsistent final checkpoint count for {directory.name}")
    for side,events in enumerate(crossings):
        indices = slice(side*2,side*2+2)
        if sum(final_passes[indices])>sum(passed[indices]):
            events.append(turns)

    def progress(events):
        return dict(first_gate=events[0] if events else None,
                    gate_turns=events, final_drought=turns-(events[-1] if events else 0),
                    longest_drought=max(b-a for a,b in zip([0,*events],[*events,turns])))

    return dict(result,replay_verified=True,ours=progress(crossings[seat]),
                theirs=progress(crossings[1-seat]),our_checkpoint_timeout=reason=="checkpoint_timeout" and winner!=seat)


def run(args):
    reference = json.loads((HERE/"v110_spar_20261204.json").read_bytes())
    courses = {int(k):v for k,v in reference["courses"].items()}
    common = set(reference["common_seeds"])
    panels = {}
    for mode in MODES:
        source = build(REGULAR,OPENING,ablation=None if mode=="baseline" else mode)
        source_hash = sha256(source.encode()).hexdigest()
        for opponent in OPPONENTS:
            label = f"{mode}-{opponent}"
            directory = args.races/label
            manifest = json.loads((directory/"manifest.json").read_bytes())
            original = reference["panels"][f"v110-12000-{opponent}"]["manifest"]
            fields = ("opponent","worker","plan","turn_watchdog_ms","first_watchdog_ms")
            if any(manifest[k]!=original[k] for k in fields) or manifest["candidate"]["source"]!=source_hash:
                raise ValueError(f"Changed fixture or build for {label}")
            raw = rows(directory)
            expected = {(seed,seat) for seed in common for seat in (0,1)}
            if len(raw)!=len(expected) or {(r["seed"],r["seat"]) for r in raw}!=expected:
                raise ValueError(f"Missing matched games for {label}")
            games = [inspect_game(args.referee.resolve(),directory,r,courses[r["seed"]])
                     for r in sorted(raw,key=lambda r:(r["seed"],r["seat"]))]
            counts = dict(win=sum(r["end"]=="referee" and r["won"] for r in games),
                          our_checkpoint_timeout=sum(r.get("our_checkpoint_timeout",False) for r in games),
                          watchdog=sum(r["end"]!="referee" for r in games),
                          replay_verified=sum(r.get("replay_verified",False) for r in games))
            panels[label] = dict(manifest=manifest,score=counts,games=games)
            print(label,counts)
    result = dict(opening_visits=OPENING,regular_visits=REGULAR,panels=panels)
    trace = args.races/"visit_traces.json"
    if trace.exists():
        result["visit_trace"] = json.loads(trace.read_bytes())
    args.output.write_text(json.dumps(result,indent=2)+"\n","utf8",newline="\n")


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("referee","races","output"):
        p.add_argument(name,type=Path)
    run(p.parse_args())
