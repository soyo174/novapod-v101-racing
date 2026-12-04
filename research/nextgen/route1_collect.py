"""Collect reproducible V110 self-play with both bots and the referee in each worker."""
import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime
from hashlib import sha256
import importlib.util
from itertools import islice
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEFAULT = ROOT / "bin/nextgen/route1"
SEED_FILES = ("eval_seeds_base25.json", "eval_seeds_holdout20.json")
PLAN_SEED = 2026120401
FIRST_MOVE_MS = 15_000
MOVE_MS = 5_000
RACE_TIMEOUT_S = 300


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def log(text, directory):
    row = f"[{datetime.now().strftime('%H:%M:%S')}] {text}"
    print(row, flush=True)
    with (directory / "run.log").open("a", encoding="utf-8") as stream:
        stream.write(row + "\n")


def build_source(slot):
    from build_v110_pace import build as v110, once

    code = v110(1400, 16000)
    hook = (HERE / "route1_capture.cpp").read_text("utf-8")
    hook = once(hook, "constexpr int slot = 0;", f"constexpr int slot = {slot};")
    code = once(code, "F 劲(N&X,I d)", hook + "\nF 劲(N&X,I d)")
    code = once(code, "椎 榇 歶 椔,歶 椘)<=(22))",
                "route1::anchor(f,d,(d&1)?-X.v:X.v);椎 榇 歶 椔,歶 椘)<=(22))")
    code = once(code, "if(卄==1&&b1>=100)primeOpeningMatrix(b1);",
                "if(卄==1&&b1>=100)primeOpeningMatrix(b1);route1::explore(*剈);")
    code = once(code, "int 樛 椏 int 模=劕(樛)", "route1::record(*剈);int 樛 椏 int 模=劕(樛)")
    code = once(code, "剗. init(刲,刽,剡);", "剗. init(刲,刽,剡);route1::init();")
    code = once(code, "visitCap=n==1?16000:1400;", "route1::startTurn(n);visitCap=n==1?route1::opening:route1::regular;")
    return "#include <array>\n#include <string>\n#include <vector>\n" + code


def build_modules(args, directory):
    from build_v110_pace import once

    recipe = importlib.util.spec_from_file_location("resident_builder", HERE.parent / "v51_spar/resident/build.py")
    builder = importlib.util.module_from_spec(recipe)
    recipe.loader.exec_module(builder)
    compiler = str(args.compiler.resolve())
    os.environ["PATH"] = str(Path(compiler).parent) + os.pathsep + os.environ["PATH"]
    worker_name = "worker.exe" if os.name == "nt" else "worker"
    shutil.copy2(args.worker / worker_name, directory / worker_name)

    def compile_seat(slot):
        source = build_source(slot)
        wrapped = builder.sb_wrapper(source, compiler)
        wrapped = once(wrapped, 'extern "C" __declspec(dllexport) void bot_end() {}',
                       'extern "C" __declspec(dllexport) void bot_end() {route1::finish();}')
        if os.name != "nt":
            wrapped = '#define __declspec(x) __attribute__((visibility("default")))\n' + wrapped
        cpp = directory / f"search-{slot}.cpp"
        cpp.write_bytes(wrapped.encode("utf-8"))
        suffix = ".dll" if os.name == "nt" else ".so"
        temp = directory / f"search-{slot}{suffix}"
        flags = ["-std=gnu++17", "-O3", "-DNDEBUG", "-shared"]
        flags += ["-static", "-s", "-Wl,--no-insert-timestamp"] if os.name == "nt" else ["-fPIC", "-s"]
        subprocess.run([compiler, *flags, cpp, "-o", temp], check=True)
        name = "m" + digest(temp)
        temp.replace(directory / (name + suffix))
        return {"module": name, "source": sha256(source.encode("utf-8")).hexdigest()}

    with ThreadPoolExecutor(2) as threads:
        modules = list(threads.map(compile_seat, (0, 1)))
    meta = {"modules": modules, "worker": digest(directory / worker_name), "plan_seed": PLAN_SEED}
    (directory / "actors.json").write_text(json.dumps(meta, indent=2) + "\n", "utf-8")
    return meta


def forbidden_maps(referee):
    seeds = set()
    for name in SEED_FILES:
        seeds.update(json.loads((HERE.parent / "v105_pipeline" / name).read_bytes())["seeds"])
    masks = set()
    for seed in sorted(seeds):
        p = subprocess.run([referee], input=f"###Seed {seed}\n###Start 2\n".encode(),
                           capture_output=True, check=True, timeout=15,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        rows = p.stdout.decode().splitlines()
        if rows[0] != "###Input 0":
            raise ValueError(f"Missing map for evaluation seed {seed}")
        course = tuple(int(v) for line in rows[3:3 + int(rows[2])] for v in line.split())
        masks.add(course)
    return seeds, masks


def plans(count, forbidden):
    rng = random.Random(PLAN_SEED)
    used = set(forbidden)
    plan = []
    while len(plan) < count:
        seed = rng.randrange(1, 2**31)
        if seed not in used:
            used.add(seed)
            plan.append(seed)
    return plan


def matrix(path, width):
    data = np.fromfile(path, dtype="<f4")
    if len(data) % width or not np.isfinite(data).all():
        raise ValueError(f"Invalid sample stream: {path.name}")
    return data.reshape(-1, width)


def collect_one(directory, worker, modules, index, seed, parallel, masks):
    deep = (index // 2) % 4 == 3
    with TemporaryDirectory(prefix="race-", dir=directory / "scratch") as scratch:
        env = {**os.environ, "MPR_ROUTE1_DUMP": scratch, "MPR_ROUTE1_SEED": str(seed),
               "MPR_ROUTE1_DEEP": str(int(deep)), "GOMAXPROCS": "2" if parallel else "1"}
        request = {"Seed": seed, "Bots": modules, "Parallel": parallel,
                   "FirstMS": FIRST_MOVE_MS, "TurnMS": MOVE_MS}
        for attempt in (1, 2):
            try:
                result = subprocess.run([worker], input=(json.dumps(request) + "\n").encode(),
                                        env=env, capture_output=True, check=True, timeout=RACE_TIMEOUT_S,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except subprocess.TimeoutExpired:
                if attempt == 2:
                    raise
                log(f"Self-play game {index} (seed {seed}) exceeded {RACE_TIMEOUT_S}s; retrying.", directory)
                continue
            r = json.loads(result.stdout)
            if not any(r["Slow"]):
                break
            if attempt == 2:
                raise RuntimeError(f"Repeated self-play timeout for {index} (seed {seed}): {r['FirstMS']=}, {r['MaxMS']=}")
            log(f"Self-play game {index} (seed {seed}) hit a move timeout; retrying.", directory)
        if r["Error"] or not r["Reason"]:
            raise RuntimeError(f"Invalid self-play game {seed}: {r['Error'] or r['Reason']}")
        if tuple(r["Map"]) in masks:
            raise ValueError(f"Evaluation course appeared in self-play: {seed}")
        samples, anchors = [], []
        for side in (0, 1):
            m = matrix(Path(scratch) / f"root{side}.bin", 325)
            if not len(m) or np.any(np.abs(np.maximum(m[:, 224:322], 0).reshape(-1, 2, 49).sum(axis=2) - 1) > 1e-4):
                raise ValueError(f"Invalid action distribution for {seed}, seat {side}")
            m[:, 323] = 0 if r["Winner"] < 0 else 1 if r["Winner"] == side else -1
            samples.append(m)
            anchors.append(matrix(Path(scratch) / f"anchor{side}.bin", 226))
        root_rows = np.concatenate(samples).astype(np.float16)
        anchor_rows = np.concatenate(anchors).astype(np.float16)
    split = "valid" if index % 15 == 0 else "train"
    path = directory / "games" / f"{index:05d}-{split}.npz"
    draft = path.with_suffix(".tmp")
    with draft.open("wb") as stream:
        np.savez_compressed(stream, root=root_rows, anchor=anchor_rows, seed=seed, course=r["Map"],
                            winner=r["Winner"], reason=r["Reason"], depth=int(deep), turns=r["Turns"],
                            wall_ms=r["WallMS"], state=r["StateSHA"])
    draft.replace(path)
    return len(root_rows), len(anchor_rows)


def cpu_budget():
    available = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
    quota = Path("/sys/fs/cgroup/cpu.max")
    if quota.is_file():
        limit, period = quota.read_text().split()
        if limit != "max":
            available = min(available, max(1, int(limit) // int(period)))
    return max(1, available)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=DEFAULT)
    p.add_argument("--worker", type=Path, default=ROOT / "bin/nextgen/resident", help="Directory containing the referee worker")
    p.add_argument("--referee", type=Path, default=ROOT / "bin/nextgen/referee.exe")
    p.add_argument("--compiler", type=Path, help="GCC executable for compiling the two actors")
    p.add_argument("--games", type=int, required=True, help="Upper bound of the shared game index plan")
    p.add_argument("--jobs", type=int, default=0, help="0 uses the available CPU budget")
    p.add_argument("--parallel-seats", action="store_true")
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--stride", type=int, default=1)
    p.add_argument("--exclude-range", type=int, nargs=2, metavar=("START", "END"),
                   help="Skip the half-open index range assigned to another worker")
    args = p.parse_args()
    if args.games < 1 or args.jobs < 0 or args.stride < 1 or not 0 <= args.start < args.games:
        p.error("Invalid game range or concurrency")
    if args.exclude_range and not args.start <= args.exclude_range[0] < args.exclude_range[1] <= args.games:
        p.error("Excluded range must be inside the game range")
    directory = args.out.resolve()
    for sub in ("actors", "scratch", "games"):
        (directory / sub).mkdir(parents=True, exist_ok=True)
    actors = directory / "actors"
    meta = build_modules(args, actors) if args.compiler else json.loads((actors / "actors.json").read_bytes())
    worker = actors / ("worker.exe" if os.name == "nt" else "worker")
    if digest(worker) != meta["worker"]:
        raise ValueError("Referee worker has changed")
    seeds, masks = forbidden_maps(args.referee.resolve())
    full_plan = plans(args.games, seeds)
    done = {int(path.name.split("-")[0]) for path in (directory / "games").glob("*.npz")}
    indices = list(range(args.start, args.games, args.stride))
    if args.exclude_range:
        first, last = args.exclude_range
        indices = [i for i in indices if i < first or i >= last]
    missing = [i for i in indices if i not in done]
    modules = [actor["module"] for actor in meta["modules"]]
    jobs = args.jobs or max(1, cpu_budget() // (2 if args.parallel_seats else 1))
    log(f"Self-play: {len(missing)}/{len(indices)} games pending, {jobs} workers, parallel seats={args.parallel_seats}, {len(seeds)} evaluation seeds and {len(masks)} courses held out.", directory)
    log(f"Self-play watchdog: {FIRST_MOVE_MS}ms opening, {MOVE_MS}ms subsequent moves, {RACE_TIMEOUT_S}s per game.", directory)
    started = time.monotonic()
    played = rows = anchors = 0
    remaining = iter(missing)
    with ThreadPoolExecutor(jobs) as pool:
        def submit(i):
            return pool.submit(collect_one, directory, worker, modules, i, full_plan[i], args.parallel_seats, masks)

        pending = {submit(i) for i in islice(remaining, jobs)}
        while pending:
            finished, pending = wait(pending, return_when=FIRST_COMPLETED)
            for future in finished:
                m, a = future.result()
                i = next(remaining, None)
                if i is not None:
                    pending.add(submit(i))
                rows += m
                anchors += a
                played += 1
                if played % 12 == 0 or played == len(missing):
                    elapsed = time.monotonic() - started
                    eta = (len(missing) - played) * elapsed / played
                    log(f"Self-play {len(indices) - len(missing) + played}/{len(indices)} | {rows:,} new roots | {anchors:,} anchors | {played * 60 / elapsed:.1f} games/min | ETA {eta / 60:.1f} min.", directory)


if __name__ == "__main__":
    main()
