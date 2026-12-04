"""Compare RHEA variants on paired windows from verified ladder losses."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from math import dist
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from measure_rhea_eta import FLAGS, build, once, replay
from rhea_eta_windows import WINDOW, window


def pick_anchor(ref, path, log, seat, course, recorded_contacts=None):
    # Use the first close approach after turn 24. Keep one window per loss.
    turns = min(sum(f.get("agent") == s and "stdout" in f for f in log["frames"]) for s in (0, 1))
    latest = turns - WINDOW
    progress = [0] * 4
    previous = None
    anchor = None

    def observe(t, pods):
        nonlocal previous, anchor
        nxt = [p[5] for p in pods]
        if previous:
            for i in range(4):
                progress[i] += nxt[i] != previous[i]
        previous = nxt
        if anchor is not None or not 24 <= t <= latest:
            return
        def rank(i):
            return progress[i], -dist(pods[i][:2], course[nxt[i]])
        runner = max((2*seat, 2*seat+1), key=rank)
        blocker = min((2*(1-seat), 2*(1-seat)+1), key=rank)
        r, b = pods[runner][:2], pods[blocker][:2]
        gate = course[nxt[runner]]
        if dist(r,b) <= 2200 or (dist(r,gate) <= 4300 and dist(b,gate) <= 2200):
            anchor = t

    check = replay(ref, path, observe_turn=observe)
    if not (check["same_duration"] and check["same_winner"]):
        raise ValueError(f"Official replay mismatch: {path}")
    if recorded_contacts is not None:
        first = next(((t,loss) for t,loss in recorded_contacts if 60<=t<=latest+2),None)
        return (first[0]-2,"recorded_contact") if first else (None,"no_late_contact")
    if latest < 24:
        raise ValueError(f"Too short for the prescribed window: {path}")
    return (anchor, "close") if anchor is not None else (24, "fallback")


def run(args):
    cc, ref = args.compiler.resolve(), args.referee.resolve()
    env = {**os.environ, "PATH": str(cc.parent)+os.pathsep+os.environ["PATH"]}
    hashes = {}
    contact_games = {}
    if args.contacts:
        contact_games = {g["game"]:g for g in json.loads(args.contacts.read_bytes())["games"]}
    with TemporaryDirectory() as td:
        programs = {}
        for name in ("eta", *args.models):
            source = build(True, None if name in ("eta","pace") else name, pace=name=="pace")
            hashes[name] = sha256(source.encode()).hexdigest()
            source = once(source, "while(勤()<limit-.25)", f"while(trials<{args.trials})")
            source = once(source, "fflush(stdout);}}", '''fflush(stdout);int forced;if(scanf("%d",&forced)!=1)return 3;
                if(forced)for(auto& cmd:剉)if(scanf("%lf%lf%d",&cmd.卅,&cmd.卆,&cmd.匽)!=3)return 3;}}''')
            cpp = Path(td)/(name+".cpp")
            cpp.write_bytes(source.encode())
            programs[name] = cpp.with_suffix(".exe")
            subprocess.run([cc,*FLAGS,cpp,"-o",programs[name]],env=env,check=True)

        def compare(path):
            raw = json.loads(path.read_bytes())
            log = raw.get("log", raw)
            mine = next(a for a in log["agents"] if a.get("me"))
            enemy = next(a for a in log["agents"] if not a.get("me"))
            seat = mine["index"]
            if log["game_id"] != int(path.stem) or log["scores"][seat] >= log["scores"][1-seat]:
                raise ValueError(f"Not the named original loss: {path}")
            coords = next(s[4:].split() for s in log["game_options"].splitlines() if s.startswith("map="))
            course = list(zip(map(int,coords[::2]),map(int,coords[1::2])))
            contact = contact_games.get(log["game_id"])
            if args.contacts and (not contact or contact["archive_sha256"]!=sha256(path.read_bytes()).hexdigest()):
                raise ValueError(f"Missing matching contact trace for {path}")
            anchors = contact["slowing_contacts"] if contact else None
            anchor, kind = pick_anchor(ref,path,log,seat,course,anchors)
            row = dict(game=log["game_id"], seat=seat, opponent=enemy["name"], enemy=enemy["agent_id"],
                       agent=mine["agent_id"], course=sha256(" ".join(coords).encode()).hexdigest(),
                       anchor=anchor, trigger=kind)
            if anchor is None:
                return row
            for name, exe in programs.items():
                row[name] = window(ref,exe,env,log,anchor)
            print(row["game"],anchor,{name:row[name] for name in programs},flush=True)
            return row

        with ThreadPoolExecutor(max_workers=3) as pool:
            rows = list(pool.map(compare, args.games))
    report = dict(source_sha256=hashes, trials=args.trials, window=WINDOW, rows=rows)
    args.output.write_text(json.dumps(report, indent=2)+"\n","utf8",newline="\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("compiler","referee","output"):
        p.add_argument(key,type=Path)
    p.add_argument("games",type=Path,nargs="+")
    p.add_argument("--models",nargs="+",choices=("geometry","intercept","pace"),default=["intercept"])
    p.add_argument("--trials",type=int,default=256)
    p.add_argument("--contacts",type=Path,help="Anchor just before the first slowing contact at turn 60 or later")
    run(p.parse_args())
