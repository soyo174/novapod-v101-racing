"""Portable Pure-Nash MCTS training shard generator (325 float32/sample: x[224], pi_us49[49], pi_opp49[49], v_mcts, z, weight).
Automatically excludes all 45 evaluation seeds (eval_seeds_base25.json + eval_seeds_holdout20.json)."""
import argparse
import json
import os
import secrets
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
REC_FLOATS = 325


def play_and_dump(ref_exe, bot_exe, game_idx, seed, seat, opp_name, opp_exe, weights_file, budget_ms, root_noise, tmp_dir):
    dump0 = tmp_dir / f"g{game_idx}_a.bin"
    dump1 = tmp_dir / f"g{game_idx}_b.bin"
    env_base = os.environ.copy()
    env_base["MPR_BUDGET"] = str(budget_ms)
    env_base["MPR_BUDGET1"] = "220"
    if weights_file:
        env_base["MPR_WEIGHTS_FILE"] = str(weights_file)
    if root_noise > 0:
        env_base["MPR_ROOT_NOISE"] = str(root_noise)

    is_selfplay = (opp_name == "self")
    env_cand = env_base.copy()
    env_cand["MPR_DUMP_FILE"] = str(dump0)

    env_opp = os.environ.copy()
    if is_selfplay:
        env_opp = env_base.copy()
        env_opp["MPR_DUMP_FILE"] = str(dump1)
    else:
        env_opp["MPR_BUDGET"] = str(budget_ms)
        env_opp["MPR_BUDGET1"] = "220"

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    ref = subprocess.Popen([str(ref_exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0, creationflags=flags)
    exes = [(bot_exe, env_cand), (opp_exe, env_opp)] if seat == 0 else [(opp_exe, env_opp), (bot_exe, env_cand)]
    procs = [subprocess.Popen([str(e)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0, env=ev, creationflags=flags) for e, ev in exes]

    winner = -1
    try:
        ref.stdin.write(f"###Seed {seed}\n###Start 2\n".encode())
        for i, p in enumerate(procs):
            hdr = ref.stdout.readline().split()
            if hdr != [b"###Input", str(i).encode()]:
                raise RuntimeError(f"bad setup {hdr}")
            laps = ref.stdout.readline()
            cnt = ref.stdout.readline()
            coords = b"".join(ref.stdout.readline() for _ in range(int(cnt)))
            p.stdin.write(laps + cnt + coords)
        while True:
            hdr = ref.stdout.readline().split()
            if not hdr:
                break
            if hdr[0] == b"###End":
                winner = int(hdr[1])
                break
            if hdr[0] != b"###Input":
                break
            i = int(hdr[1])
            state = b"".join(ref.stdout.readline() for _ in range(4))
            ref.stdout.readline()
            procs[i].stdin.write(state)
            l0 = procs[i].stdout.readline()
            l1 = procs[i].stdout.readline()
            if not l0 or not l1:
                break
            ref.stdin.write(l0 + l1)
    finally:
        for p in procs + [ref]:
            try: p.kill()
            except Exception: pass
            try: p.wait(timeout=2)
            except Exception: pass

    samples = []
    if winner in (0, 1):
        z_cand = 1.0 if winner == seat else -1.0
        for dp, z in ([(dump0, z_cand), (dump1, -z_cand)] if is_selfplay else [(dump0, z_cand)]):
            if dp.exists():
                raw = np.fromfile(dp, dtype=np.float32)
                n = len(raw) // REC_FLOATS
                if n > 0:
                    arr = raw[:n * REC_FLOATS].reshape(n, REC_FLOATS).copy()
                    arr[:, 323] *= z
                    samples.append(arr)
                dp.unlink(missing_ok=True)
    else:
        dump0.unlink(missing_ok=True)
        dump1.unlink(missing_ok=True)
    return opp_name, winner == seat if winner in (0, 1) else None, samples


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bot", type=Path, required=True, help="Compiled v105_sym98_v2 executable")
    ap.add_argument("--referee", type=Path, required=True, help="Compiled Go referee executable")
    ap.add_argument("--opponents", nargs="*", default=[], help="Optional extra opponents as name=path:weight (e.g. v104=bin/v104.exe:3)")
    ap.add_argument("--self-weight", type=int, default=11, help="Relative weight of self-play games")
    ap.add_argument("--games", type=int, default=600)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--budget-ms", type=float, default=18.0)
    ap.add_argument("--root-noise", type=float, default=0.08)
    ap.add_argument("--weights-file", type=Path, default=None)
    ap.add_argument("--out-bin", type=Path, required=True)
    args = ap.parse_args()

    excluded = set()
    for jf in [HERE / "eval_seeds_base25.json", HERE / "eval_seeds_holdout20.json"]:
        if jf.exists():
            excluded.update(json.loads(jf.read_text(encoding="utf-8"))["seeds"])

    pool_spec = [("self", args.bot)] * max(1, args.self_weight)
    for spec in args.opponents:
        name, rest = spec.split("=", 1)
        if ":" in rest and not rest.endswith(":"):
            pth_s, w_s = rest.rsplit(":", 1)
            w = int(w_s)
        else:
            pth_s, w = rest, 2
        pool_spec.extend([(name, Path(pth_s))] * w)

    rng = secrets.SystemRandom()
    tasks, used = [], set(excluded)
    for g in range(args.games):
        while True:
            sd = rng.randint(1, 2**31 - 1)
            if sd not in used:
                used.add(sd)
                break
        opp_name, opp_exe = pool_spec[g % len(pool_spec)]
        tasks.append((g, sd, g % 2, opp_name, opp_exe))

    args.out_bin.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    total_samples = done = 0
    wins = {}
    with tempfile.TemporaryDirectory() as td:
        tmp_dir = Path(td)
        with args.out_bin.open("wb") as out_f:
            with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                futs = [
                    pool.submit(play_and_dump, args.referee, args.bot, g, sd, seat, oname, oexe, args.weights_file, args.budget_ms, args.root_noise, tmp_dir)
                    for g, sd, seat, oname, oexe in tasks
                ]
                for fut in as_completed(futs):
                    oname, won, chunks = fut.result()
                    done += 1
                    w_cnt, n_cnt = wins.get(oname, (0, 0))
                    if won is not None:
                        wins[oname] = (w_cnt + int(won), n_cnt + 1)
                    for arr in chunks:
                        arr.tofile(out_f)
                        total_samples += len(arr)
                    if done % 30 == 0 or done == args.games:
                        out_f.flush()
                        rate = total_samples / max(1.0, time.time() - t0)
                        print(f"[{done}/{args.games}] samples={total_samples:,} ({rate:.0f}/s) wins={wins}", flush=True)
    print(f"Finished {args.games} games -> {total_samples:,} samples in {time.time()-t0:.1f}s -> {args.out_bin}", flush=True)


if __name__ == "__main__":
    main()
