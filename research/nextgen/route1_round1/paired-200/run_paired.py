"""Evaluate the two Route 1 networks with the original V110 search."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading


ROOT = Path.cwd()
OUT = Path(__file__).resolve().parent
WORKER = OUT / "resident"
RESIDENT = ROOT / "research/v51_spar/resident"
TRAINING = OUT.parent
SOURCE = ROOT / "versions/novapod_v110_12000.cpp"
TRAIN_LOG = TRAINING.parent / "run.log"
PLAN = OUT / "plan.json"
PYTHON = [sys.executable, "-X", "utf8", "-u"]
CASES = [(candidate, opponent) for candidate in ("route1-v110", "route1-v65")
         for opponent in ("original-v110", "sb-v65")]
log_lock = threading.Lock()


def log(message):
    line = f"[{datetime.now():%H:%M:%S}] Route 1 arena | {message}"
    with log_lock:
        print(line, flush=True)
        for path in (OUT / "run.log", TRAIN_LOG):
            with path.open("a", encoding="utf8") as stream:
                stream.write(line + "\n")


def make_sources():
    original = SOURCE.read_bytes().decode("utf8")
    matches = list(re.finditer(r'NN_WEIGHTS\s*\[\s*\]\s*=\s*"([^"\r\n]*)"', original))
    if len(matches) != 1:
        raise ValueError("Could not locate the unique original V110 weight literal")
    left, right = matches[0].span(1)
    directory = OUT / "sources"
    directory.mkdir(exist_ok=True)
    variants = {}
    for label, trained in (("route1-v110", "v110"), ("route1-v65", "v65-expanded")):
        payload = (TRAINING / trained / "weights.txt").read_text("utf8").rstrip("\r\n")
        if not payload.startswith("~") or any(c in payload for c in ('\r', '\n', '"', '\\')):
            raise ValueError(f"Invalid trained weight literal for {label}")
        source = directory / f"{label}.cpp"
        source.write_bytes((original[:left] + payload + original[right:]).encode("utf8"))
        variants[label] = source
        log(f"{source.name} embeds weights {sha256(payload.encode('utf8')).hexdigest()[:12]}.")
    return variants


def build_module(label, source, compiler):
    subprocess.run([*PYTHON, str(RESIDENT / "build.py"), "--out", str(WORKER),
                    "bot", str(source), label, "--compiler", str(compiler)], check=True)


def run_case(candidate, opponent):
    case = OUT / f"{candidate}-vs-{opponent}"
    case.mkdir(exist_ok=True)
    command = [*PYTHON, str(RESIDENT / "panel.py"), candidate, opponent, str(case),
               "--directory", str(WORKER), "--plan", str(PLAN), "--jobs", "1",
               "--turn-watchdog-ms", "1000", "--first-watchdog-ms", "3000"]
    with (case / "process.log").open("a", encoding="utf8") as output:
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf8", errors="replace") as process:
            for line in process.stdout:
                output.write(line)
                output.flush()
                match = re.match(r"(\d+)/50 played", line)
                if match and (int(match[1]) == 1 or int(match[1]) % 5 == 0):
                    log(f"{candidate} vs {opponent}: {line.strip()}")
            if process.wait():
                raise subprocess.CalledProcessError(process.returncode, command)
    return case


def summarize(cases, plan):
    planned = {(p["seed"], seat) for p in plan for seat in (0, 1)}
    maps = {}
    result = []
    for (candidate, opponent), case in zip(CASES, cases):
        rows = [json.loads(line) for line in (case / "matches.jsonl").read_bytes().splitlines()]
        if len(rows) != 50 or {(r["seed"], r["seat"]) for r in rows} != planned:
            raise ValueError(f"Missing or duplicate games in {case.name}")
        for seed, seat in planned:
            game = json.loads((case / "games" / f"{seed}-{seat}.json").read_bytes())
            if maps.setdefault(seed, game["map"]) != game["map"]:
                raise ValueError(f"Mismatched course for seed {seed}")
        wins = sum(r["won"] for r in rows)
        draws = sum(r["draw"] for r in rows)
        losses = 50 - wins - draws
        timeouts = sum(r["end"] == "timeout" for r in rows)
        gate_losses = sum(r["reason"] == "checkpoint_timeout" and not r["won"] and not r["draw"]
                          for r in rows)
        result.append(dict(candidate=candidate, opponent=opponent, wins=wins, draws=draws,
                           losses=losses, win_rate=wins / 50, runtime_timeouts=timeouts,
                           checkpoint_timeout_losses=gate_losses))
        log(f"{candidate} vs {opponent}: {wins}W-{draws}D-{losses}L ({wins / 50:.0%}), "
            f"runtime timeouts={timeouts}, lost by checkpoint timeout={gate_losses}.")
    (OUT / "summary.json").write_text(json.dumps(result, indent=2) + "\n", "utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v65", type=Path, required=True)
    parser.add_argument("--compiler", type=Path, required=True)
    args = parser.parse_args()
    WORKER.mkdir(exist_ok=True)
    for file in ("worker.exe", "worker.json"):
        shutil.copy2(ROOT / "bin/nextgen/resident" / file, WORKER / file)
    seeds = json.loads((ROOT / "research/v105_pipeline/eval_seeds_base25.json").read_bytes())["seeds"]
    if len(seeds) != 25 or len(set(seeds)) != 25:
        raise ValueError("Expected the 25 distinct base evaluation tracks")
    plan = [dict(seed=s, rate_permille=1000, tier="native") for s in seeds]
    PLAN.write_text(json.dumps(plan, indent=2) + "\n", "utf8")
    sources = {**make_sources(), "original-v110": SOURCE, "sb-v65": args.v65.resolve(strict=True)}
    with ThreadPoolExecutor(4) as pool:
        builds = [pool.submit(build_module, label, source, args.compiler.resolve(strict=True))
                  for label, source in sources.items()]
        for job in builds:
            job.result()
    log("Starting four local workers, with serial bot turns in each resident match.")
    with ThreadPoolExecutor(4) as pool:
        panels = [pool.submit(run_case, *case) for case in CASES]
        results = [job.result() for job in panels]
    summarize(results, plan)


if __name__ == "__main__":
    main()
