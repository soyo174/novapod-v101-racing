"""Portable end-to-end NovaZero Gen-8 (or Gen-N) flywheel runner.

Runs all stages sequentially from the repository root with zero hardcoded local paths:
  1. Compile novazero_sp_v114 (500-turn official limit + min(t)<=55 deadlock enrichment) if needed
  2. Self-play data generation using full 18-bit weights (default: Legend #2 Gen-7b)
  3. Shard quality audit (NaN=0, z_mean balance, low_t fraction, max_turn)
  4. PyTorch GPU training via train_novazero_g7.py (pure new-engine mix, low_timer_weight=1.0)
  5. Quantization grid search & <100K UTF-16 packing via pack_v115b_quantize.py
  6. Local GCC compile + 20-turn wall-clock timing safety check (max < 62ms)
  7. Optional CodinGame real GCC 11.2.0 VM check (--verify) or live submit (--submit)

Example (Gen-8 continuation after V115b Legend #2 / 53.21):
  python research/novazero_v114/scripts/run_gen8_pipeline.py \
      --work-dir ./novazero_work \
      --prev-shards ./novazero_work/gen6_35k_v113.f16 ./novazero_work/gen7_40k_v114.f16 \
      --prev-weights 0.10 0.35 --new-weight 0.55 \
      --games 45000 --threads 10 --deep-vis 1280 --verify
"""

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
RDIR = SCRIPT_DIR.parent
REPO_ROOT = RDIR.parent.parent


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def find_compiler(user_cxx: str) -> str:
    if user_cxx:
        return user_cxx
    for cand in ("g++", "clang++"):
        p = shutil.which(cand)
        if p:
            return p
    raise RuntimeError("No g++/clang++ found in PATH; pass --cxx /path/to/g++")


def main() -> None:
    ap = argparse.ArgumentParser(description="Portable NovaZero Gen-8+ self-play -> train -> pack -> verify pipeline.")
    ap.add_argument("--work-dir", required=True, help="Directory for shards, models, binaries, and output submission.")
    ap.add_argument("--tag", default="nz_g8_nb3_5b", help="Model tag for training outputs.")
    ap.add_argument("--out-shard", default="gen8_45k_v115b.f16", help="Filename of generated self-play shard.")
    ap.add_argument("--out-cpp", default="novapod_v116_g8_submit.cpp", help="Filename of packed <100K submission.")
    ap.add_argument(
        "--init-weights",
        default=str(RDIR / "weights" / "nz_g7b_clean_nb3_weights.txt"),
        help="Full 18-bit weights used for self-play and warm-start.",
    )
    ap.add_argument("--prev-shards", nargs="*", default=[], help="Earlier .f16 shards to mix during training.")
    ap.add_argument("--prev-weights", nargs="*", type=float, default=[], help="Sampling weights for --prev-shards.")
    ap.add_argument("--new-weight", type=float, default=0.55, help="Sampling weight for the newly generated shard.")
    ap.add_argument("--games", type=int, default=45000, help="Self-play games to generate.")
    ap.add_argument("--threads", type=int, default=10, help="CPU threads for self-play.")
    ap.add_argument("--fast-vis", type=int, default=256, help="Fast-turn MCTS visits.")
    ap.add_argument("--deep-vis", type=int, default=1280, help="Deep-turn MCTS visits.")
    ap.add_argument("--deep-prob", type=float, default=0.25, help="Deep search probability on normal turns.")
    ap.add_argument("--cf-prob", type=float, default=0.06, help="Counterfactual exploration probability.")
    ap.add_argument("--seed", type=int, default=2026120988, help="Self-play RNG seed.")
    ap.add_argument("--epochs", type=int, default=15, help="Training epochs.")
    ap.add_argument("--qat-start", type=int, default=10, help="Epoch to enable QAT.")
    ap.add_argument("--steps-per-ep", type=int, default=1100, help="Steps per epoch.")
    ap.add_argument("--batch-size", type=int, default=1024, help="Training batch size.")
    ap.add_argument("--lr-trunk", type=float, default=5.5e-5, help="Trunk learning rate.")
    ap.add_argument("--lr-head", type=float, default=1.6e-4, help="Head learning rate.")
    ap.add_argument("--low-timer-weight", type=float, default=1.0, help="Keep 1.0 when shard already enriches low_t.")
    ap.add_argument("--cxx", default="", help="Path to g++/clang++ compiler.")
    ap.add_argument("--skip-selfplay", action="store_true", help="Reuse existing --out-shard without regenerating.")
    ap.add_argument("--verify", action="store_true", help="Run CodinGame real GCC 11.2.0 VM check (no submit).")
    ap.add_argument("--submit", action="store_true", help="Run CodinGame VM check AND live submit.")
    args = ap.parse_args()

    if len(args.prev_shards) != len(args.prev_weights):
        raise ValueError("--prev-shards and --prev-weights must have the same length.")

    work = Path(args.work_dir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    cxx = find_compiler(args.cxx)
    exe_ext = ".exe" if os.name == "nt" else ""
    sp_bin = work / f"novazero_sp_v114{exe_ext}"
    sp_src = RDIR / "src" / "novazero_sp_v114.cpp"

    # 1. Compile novazero_sp_v114 if not present
    if not sp_bin.exists():
        log(f"Compiling {sp_src.name} -> {sp_bin.name} with {cxx}...")
        subprocess.run(
            [cxx, "-std=gnu++17", "-O3", "-march=native", "-mavx2", "-mfma", "-mbmi2", "-pthread", str(sp_src), "-o", str(sp_bin)],
            check=True,
        )

    # 2. Self-play generation
    shard = work / args.out_shard
    if not args.skip_selfplay:
        log(f"Running self-play: {args.games} games (deep_vis={args.deep_vis}) -> {shard.name}")
        subprocess.run(
            [
                str(sp_bin),
                "--weights", str(Path(args.init_weights).resolve()),
                "--out", str(shard),
                "--games", str(args.games),
                "--threads", str(args.threads),
                "--fast-vis", str(args.fast_vis),
                "--deep-vis", str(args.deep_vis),
                "--deep-prob", str(args.deep_prob),
                "--cf-prob", str(args.cf_prob),
                "--seed", str(args.seed),
            ],
            check=True,
        )
    assert shard.exists() and shard.stat().st_size > 100_000_000, f"Shard missing or too small: {shard}"

    # 3. Audit generated shard
    mm = np.memmap(shard, dtype=np.float16, mode="r").reshape(-1, 550)
    n_rec = len(mm)
    idx = np.linspace(0, n_rec - 1, min(n_rec, 100000), dtype=np.int64)
    a = np.array(mm[idx], dtype=np.float32)
    nan_cnt = int(np.isnan(a).sum() + np.isinf(a).sum())
    z_m = float(a[:, 547].mean())
    vm_m = float(a[:, 546].mean())
    corr = float(np.corrcoef(a[:, 546], a[:, 547])[0, 1])
    low_f = float((np.maximum(a[:, 5], a[:, 6]) >= 0.45).mean())
    max_t = float(a[:, 549].max())
    del mm
    log(
        f"SHARD AUDIT: recs={n_rec:,} bytes={shard.stat().st_size:,} NaN={nan_cnt} "
        f"z_mean={z_m:+.4f} vm_mean={vm_m:+.4f} corr={corr:.4f} low_t={low_f*100:.2f}% max_turn={max_t:.0f}"
    )
    assert nan_cnt == 0 and abs(z_m) < 0.08, "Shard audit failed!"

    # 4. GPU training
    models_dir = work / f"models_{args.tag}"
    models_dir.mkdir(parents=True, exist_ok=True)
    all_shards = [str(Path(p).resolve()) for p in args.prev_shards] + [str(shard)]
    if args.prev_weights:
        all_w = [str(w) for w in args.prev_weights] + [str(args.new_weight)]
    else:
        all_w = ["1.0"]

    log(f"Training {args.tag} on {len(all_shards)} shard(s) with weights={all_w}...")
    subprocess.run(
        [
            sys.executable, str(SCRIPT_DIR / "train_novazero_g7.py"),
            "--tag", args.tag,
            "--shards", *all_shards,
            "--shard-weights", *all_w,
            "--init-weights", str(Path(args.init_weights).resolve()),
            "--nb", "3", "--l0-qmax", "127", "--inner-qmax", "15", "--pol-qmax", "31",
            "--epochs", str(args.epochs), "--qat-start", str(args.qat_start),
            "--steps-per-ep", str(args.steps_per_ep), "--batch-size", str(args.batch_size),
            "--lr-trunk", str(args.lr_trunk), "--lr-head", str(args.lr_head),
            "--z-blend", "0.65", "--val-weight", "4.0", "--low-timer-weight", str(args.low_timer_weight),
            "--out-dir", str(models_dir),
        ],
        check=True,
    )

    # 5. Quantize & pack <100K UTF-16 submission
    out_cpp = work / args.out_cpp
    out_q_txt = models_dir / f"{args.tag}_packed_b16_weights.txt"
    log(f"Quantizing and packing {out_cpp.name} (<100K UTF-16, 800ms/60ms)...")
    subprocess.run(
        [
            sys.executable, str(SCRIPT_DIR / "pack_v115b_quantize.py"),
            "--weights-18", str(models_dir / f"{args.tag}_weights.txt"),
            "--pt", str(models_dir / f"{args.tag}.pt"),
            "--eval-shard", str(shard),
            "--out-cpp", str(out_cpp),
            "--out-weights", str(out_q_txt),
        ],
        check=True,
    )

    # 6. Local GCC compile + 20-turn timing safety check
    test_bin = work / f"{out_cpp.stem}{exe_ext}"
    subprocess.run(
        [cxx, "-std=gnu++17", "-O3", "-march=native", "-mavx2", "-mfma", "-mbmi2", "-finput-charset=UTF-8", str(out_cpp), "-o", str(test_bin)],
        check=True,
    )
    proc = subprocess.Popen(
        [str(test_bin)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1
    )
    assert proc.stdin is not None and proc.stdout is not None
    proc.stdin.write("3\n4\n4000 4000\n12000 4000\n12000 8000\n4000 8000\n")
    proc.stdin.flush()
    times = []
    for turn in range(1, 21):
        t0 = time.perf_counter()
        ang = -1 if turn == 1 else 0
        x0 = 4000 + turn * 250
        proc.stdin.write(
            f"{x0} 3500 250 0 {ang} 1\n{x0} 4500 250 0 {ang} 1\n"
            f"{x0} 2500 250 0 {ang} 1\n{x0} 5500 250 0 {ang} 1\n"
        )
        proc.stdin.flush()
        l1 = proc.stdout.readline().strip()
        l2 = proc.stdout.readline().strip()
        dt = (time.perf_counter() - t0) * 1000.0
        assert l1 and l2 and len(l1.split()) == 3 and len(l2.split()) == 3, f"Bad output on turn {turn}"
        times.append(dt)
    proc.stdin.close()
    proc.wait(timeout=5)
    t2 = times[1:]
    log(f"20-TURN TIMING PASS: t1={times[0]:.1f}ms | t2..20 mean={sum(t2)/len(t2):.2f}ms max={max(t2):.2f}ms")
    assert max(t2) < 62.0, f"Turn wall clock too high: {max(t2):.2f}ms"

    # 7. Optional CodinGame real VM check / live submit
    if args.verify or args.submit:
        cmd = [sys.executable, str(SCRIPT_DIR / "verify_cg_vm.py"), str(out_cpp)]
        if args.submit:
            cmd.append("--submit")
        log("Running CodinGame VM verification" + (" + LIVE SUBMIT..." if args.submit else "..."))
        subprocess.run(cmd, check=True)

    log("PIPELINE COMPLETE!")


if __name__ == "__main__":
    main()
