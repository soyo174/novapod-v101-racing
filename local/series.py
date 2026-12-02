"""Run fresh paired maps against several opponents. Resume only identical binaries."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
import hashlib
import json
import os
import subprocess
from pathlib import Path
from secrets import SystemRandom
from threading import BoundedSemaphore, Condition
from time import perf_counter
from match import play

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class AdaptiveTurns:
    def __init__(self, maximum):
        self.maximum = maximum
        self.limit = maximum
        self.busy = self.safe = self.slow = self.cooldown = 0
        self.by_limit = Counter()
        self.lock = Condition()

    @contextmanager
    def slot(self, regular, turn_ms):
        with self.lock:
            self.lock.wait_for(lambda: self.busy < self.limit)
            self.busy += 1
            self.by_limit[self.limit] += 1
        start = perf_counter()
        try:
            yield
        finally:
            fraction = (perf_counter()-start)*1000/turn_ms
            with self.lock:
                self.busy -= 1
                if regular:
                    self.cooldown = max(0, self.cooldown-1)
                    self.slow = min(10, self.slow+3) if fraction>.83 else max(0,self.slow-1)
                    self.safe = self.safe+1 if fraction<.78 else 0
                    if not self.cooldown and (fraction>=1 or self.slow>=5):
                        self.limit=max(min(4,self.maximum),self.limit-2)
                        self.cooldown=36
                        self.safe=self.slow=0
                    elif self.safe>=150:
                        self.limit=min(self.maximum,self.limit+1)
                        self.safe=0
                self.lock.notify_all()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    p.add_argument("candidate", type=Path)
    p.add_argument("opponents", type=Path, nargs="+")
    p.add_argument("--maps", type=int, required=True)
    p.add_argument("--jobs", type=int, default=12, help="Concurrent matches, capped at the logical CPU count")
    p.add_argument("--active-turns", type=int, help="Maximum bots computing simultaneously across all matches")
    p.add_argument("--adaptive",action="store_true",help="Temporarily reduce active bot turns when deadlines approach")
    p.add_argument("--exclude", type=Path, nargs="*", default=[], help="Prior reports whose seeds must be excluded")
    p.add_argument("--same-maps-as", type=Path, help="Replay the full seed list for a paired control")
    p.add_argument("--checkpoints", type=int, choices=(3,4,5,6), help="Only use referee maps of this size")
    p.add_argument("--referee", type=Path, default=ROOT / "bin/legend-referee.exe")
    p.add_argument("--replay-dir", type=Path, help="Keep each completed match for checkpoint and collision analysis")
    p.add_argument("--trace-candidate",action="store_true",help="Record the instrumented candidate's stderr with each replay")
    a = p.parse_args(argv)
    if a.replay_dir is None:
        a.replay_dir = ROOT/"bin"/"replays"/a.report.stem
    if min(a.maps, a.jobs) < 1:
        p.error("maps and jobs must be positive")
    a.jobs = min(a.jobs, os.cpu_count() or 1)
    active = a.jobs if a.active_turns is None else a.active_turns
    if not 1 <= active <= a.jobs:
        p.error("active-turns must be between 1 and jobs")
    opponents = {f.stem: f.resolve() for f in a.opponents}
    if len(opponents) != len(a.opponents):
        p.error("Use distinct opponent names")
    excluded = {seed for f in a.exclude for seed in json.loads(f.read_text())["seeds"]}
    preset = json.loads(a.same_maps_as.read_text())["seeds"] if a.same_maps_as else None
    if preset is not None and (len(set(preset)) != a.maps or len(preset) != a.maps or excluded.intersection(preset)):
        p.error("Paired control map count or exclusions do not match")
    config = dict(candidate_sha256=digest(a.candidate), referee_sha256=digest(a.referee),
                  opponent_sha256={k:digest(f) for k,f in opponents.items()},
                  maps=a.maps, workers=a.jobs, turn_ms=75, first_turn_ms=1000)
    if active < a.jobs:
        config["active_turns"] = active
    if a.adaptive:
        config["adaptive_turns"] = True
    if a.trace_candidate:
        config["capture_candidate_trace"] = True
    if a.checkpoints:
        config["checkpoints"] = a.checkpoints
    def matching(draw):
        if not a.checkpoints:
            return draw
        sizes = subprocess.run([a.referee.resolve(), "-map-sizes"], input="\n".join(map(str,draw))+"\n",
                               capture_output=True,text=True,check=True,timeout=15)
        counts = list(map(int,sizes.stdout.split()))
        if len(counts) != len(draw):
            raise ValueError("Referee did not report every track size")
        return [s for s,n in zip(draw,counts) if n == a.checkpoints]
    if preset and matching(preset) != preset:
        p.error("Paired maps have the wrong checkpoint count")
    def save():
        a.report.parent.mkdir(parents=True, exist_ok=True)
        tmp = a.report.with_suffix(".tmp")
        tmp.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        tmp.replace(a.report)
    if a.report.exists():
        report = json.loads(a.report.read_text())
        if (config != report["config"] or excluded.intersection(report["seeds"]) or
                (preset is not None and preset != report["seeds"])):
            p.error("Report belongs to different binaries/settings or overlaps an excluded set")
    else:
        seeds = list(preset or [])
        rng = SystemRandom()
        while len(seeds) < a.maps:
            for seed in matching(rng.sample(range(1,2**31), max(16,a.maps-len(seeds)))):
                if seed not in excluded and seed not in seeds:
                    seeds.append(seed)
                if len(seeds) == a.maps:
                    break
        report = dict(config=config, seeds=seeds, matches=[])
        save()
    done = {(r["opponent"],r["seed"],r["seat"]) for r in report["matches"]}
    tasks = [(o,s,i) for s in report["seeds"] for o in opponents for i in (0,1) if (o,s,i) not in done]
    print(f"{len(tasks)} games remaining on {a.maps} maps, {a.jobs} concurrent games, {active} active turns", flush=True)
    slots = AdaptiveTurns(active) if a.adaptive else BoundedSemaphore(active)
    replays = {o: a.replay_dir/o if a.replay_dir else None for o in opponents}
    for directory in replays.values():
        if directory:
            directory.mkdir(parents=True,exist_ok=True)
    with ThreadPoolExecutor(a.jobs) as pool:
        pending = {pool.submit(play, a.referee.resolve(), a.candidate.resolve(), opponents[o], s, i, 75,
                               replay_dir=replays[o], turn_slots=slots,capture_candidate_trace=a.trace_candidate): o
                   for o,s,i in tasks}
        for future in as_completed(pending):
            row = future.result()
            row["opponent"] = pending[future]
            report["matches"].append(row)
            if a.adaptive:
                with slots.lock:
                    report["turns_by_concurrency_limit"] = dict(slots.by_limit)
            save()
            outcome = "draw" if row.get("draw") else "win" if row["won"] else "loss"
            print(f"{len(report['matches'])}: {row['opponent']} seed={row['seed']} seat={row['seat']} "
                  f"{outcome} {row['end']}", flush=True)
    for name in opponents:
        rows = [r for r in report["matches"] if r["opponent"] == name]
        wins = sum(r["won"] for r in rows)
        draws = sum(bool(r.get("draw")) for r in rows)
        points = Counter()
        for row in rows:
            points[row["seed"]] += 2 * row["won"] + bool(row.get("draw"))
        print(f"{name}: {wins}W/{draws}D/{len(rows)-wins-draws}L; "
              f"paired maps ahead/even/behind: {sum(v>2 for v in points.values())}/"
              f"{sum(v==2 for v in points.values())}/{sum(v<2 for v in points.values())}")


if __name__ == "__main__":
    main()
