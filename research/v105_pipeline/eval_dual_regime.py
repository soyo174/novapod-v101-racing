"""Portable dual-regime benchmark runner (CG-Haswell simulated low-node 8.5ms + Desktop full-budget 38.0ms).
Uses repo-local local/series.py and frozen eval seed panels (eval_seeds_base25.json / eval_seeds_holdout20.json)."""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SERIES = ROOT / "local" / "series.py"


def eval_regime(label, ref_exe, cand_exe, opps, weights_file, seeds_json, maps, bud_ms, bud1_ms, jobs, out_dir, tag):
    env = os.environ.copy()
    if bud_ms is not None:
        env["MPR_BUDGET"] = str(bud_ms)
        env["MPR_BUDGET1"] = str(bud1_ms)
    if weights_file:
        env["MPR_WEIGHTS_FILE"] = str(weights_file)
    out_dir.mkdir(parents=True, exist_ok=True)
    rep = out_dir / f"dual_{tag}_{label}.json"
    t0 = time.time()
    subprocess.run([
        sys.executable, str(SERIES),
        str(rep), str(cand_exe), *[str(o) for o in opps],
        "--maps", str(maps), "--same-maps-as", str(seeds_json),
        "--jobs", str(jobs), "--active-turns", str(jobs),
        "--referee", str(ref_exe), "--replay-dir", str(out_dir / f"replays_{tag}_{label}"),
    ], env=env, check=True, stdout=subprocess.DEVNULL)
    dt = time.time() - t0
    d = json.loads(rep.read_text(encoding="utf-8"))
    print(f"\n[{tag} | {label}] ({dt:.0f}s)", flush=True)
    for opp in [o.stem for o in opps]:
        ms = [m for m in d["matches"] if m["opponent"] == opp]
        w = sum(bool(m["won"]) for m in ms)
        dr = sum(bool(m.get("draw")) for m in ms)
        l = len(ms) - w - dr
        by_seed = {}
        for m in ms:
            by_seed.setdefault(m["seed"], []).append(m)
        ah = ev = bh = 0
        for pair in by_seed.values():
            sc = sum(1 if x["won"] else (0.5 if x.get("draw") else 0) for x in pair)
            if sc > 1: ah += 1
            elif sc == 1: ev += 1
            else: bh += 1
        cp_me = sum(1 for m in ms if not m["won"] and m.get("reason") == "checkpoint_timeout")
        cp_op = sum(1 for m in ms if m["won"] and m.get("reason") == "checkpoint_timeout")
        to_c = sum(1 for m in ms if not m["won"] and m.get("end") != "referee")
        max_ms = max(m["max_turn_ms"][m["seat"]] for m in ms)
        wr = 100.0 * (w + 0.5 * dr) / max(1, len(ms))
        print(f"  vs {opp:<18}: {w:2d}W-{dr}D-{l:2d}L ({wr:5.1f}%) | paired {ah:2d}/{ev:2d}/{bh:2d} | CPTO me={cp_me:2d} opp={cp_op:2d} | TO={to_c} | max_ms={max_ms:.1f}", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cand", type=Path, required=True, help="Candidate bot executable")
    ap.add_argument("--opponents", type=Path, nargs="+", required=True, help="Opponent bot executable(s)")
    ap.add_argument("--referee", type=Path, required=True, help="Compiled Go referee executable")
    ap.add_argument("--weights", type=Path, default=None, help="Optional MPR_WEIGHTS_FILE override")
    ap.add_argument("--tag", default="eval")
    ap.add_argument("--panel", choices=["base25", "holdout20"], default="base25")
    ap.add_argument("--slow-ms", type=float, default=8.5, help="Simulated CG-Haswell budget in ms")
    ap.add_argument("--full-ms", type=float, default=38.0, help="Desktop full budget in ms")
    ap.add_argument("--skip-desktop", action="store_true")
    ap.add_argument("--skip-slow", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--out-dir", type=Path, default=ROOT / "bin" / "v105_eval")
    args = ap.parse_args()

    seeds = HERE / ("eval_seeds_base25.json" if args.panel == "base25" else "eval_seeds_holdout20.json")
    maps = 25 if args.panel == "base25" else 20

    if not args.skip_slow:
        eval_regime("CG_Haswell_slow", args.referee, args.cand, args.opponents, args.weights, seeds, maps, args.slow_ms, 130, args.jobs, args.out_dir, args.tag)
    if not args.skip_desktop:
        eval_regime("Desktop_38ms", args.referee, args.cand, args.opponents, args.weights, seeds, maps, args.full_ms, 550, args.jobs, args.out_dir, args.tag)


if __name__ == "__main__":
    main()
