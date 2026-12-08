"""Portable float32/.txt -> <100K UTF-16 quantization grid search and submission packer.

Loads a full-precision PyTorch checkpoint (.pt, preferred) or 18-bit weights (.txt),
evaluates quantization candidates on the tail of an .f16 self-play shard, picks the
lowest value-MSE candidate fitting under 100,000 UTF-16 code units, and injects it into
the V114.1-fix + original rw() submission template (default 800ms / 60ms budget).
"""

import argparse
import hashlib
import re
import sys
from pathlib import Path

import numpy as np
import torch

SCRIPT_DIR = Path(__file__).resolve().parent
RDIR = SCRIPT_DIR.parent
REPO_ROOT = RDIR.parent.parent
sys.path.insert(0, str(SCRIPT_DIR))
import train_novazero as tn  # noqa: E402


def pack_custom(model, bits: int = 16, l0_q: int = 71, inner_q: int = 15, pol_q: int = 15, val1_q: int = 47) -> str:
    d = tn.quantize_v5_custom(model, bits=bits, l0_qmax=l0_q, inner_qmax=inner_q, pol_qmax=pol_q)
    vmod = model.val1
    w = vmod.weight.detach().cpu().numpy().astype(np.float32)
    b = vmod.bias.detach().cpu().numpy().astype(np.float32)
    max_abs = np.max(np.abs(w), axis=1)
    scale = np.where(max_abs > 1e-8, max_abs / val1_q, 1.0 / val1_q).astype(np.float32)
    q = np.clip(np.round(w / scale[:, None]), -val1_q, val1_q).astype(np.int32)
    d["layers"][-1] = {
        "in": w.shape[1],
        "out": w.shape[0],
        "scale": scale,
        "bias": b,
        "q": q,
        "w": q * scale[:, None],
    }
    return tn.encode_v5(d)


def main() -> None:
    ap = argparse.ArgumentParser(description="Quantize a NovaZero model to <100K UTF-16 and pack a CG submission.")
    ap.add_argument("--weights-18", required=True, help="18-bit reference weights .txt (provides architecture spec).")
    ap.add_argument("--pt", default="", help="Optional full-precision float32 .pt checkpoint (recommended).")
    ap.add_argument("--eval-shard", default="", help="Optional .f16 shard to score quantization MSE/top1.")
    ap.add_argument("--eval-samples", type=int, default=16384, help="Tail records used for quantization scoring.")
    ap.add_argument(
        "--template",
        default=str(REPO_ROOT / "versions" / "novapod_v114_1_fix_submit.cpp"),
        help="Packed C++ submission template containing a weight string literal.",
    )
    ap.add_argument("--budget-t1", type=int, default=800, help="Turn-1 budget in ms (default 800).")
    ap.add_argument("--budget-tn", type=int, default=60, help="Turn-2+ budget in ms (default 60).")
    ap.add_argument("--max-utf16", type=int, default=99980, help="Max UTF-16 length (hard CG limit is 100000).")
    ap.add_argument("--out-cpp", required=True, help="Output packed C++ submission path.")
    ap.add_argument("--out-weights", default="", help="Optional path to save selected quantized weights .txt.")
    args = ap.parse_args()

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    w18_txt = Path(args.weights_18).read_text(encoding="utf-8").strip()
    spec = tn.decode_v5(w18_txt)
    model = tn.NetV5(
        ni=spec["ni"], wi=spec["wi"], df=spec["df"], nb=spec["nb"],
        npol=spec["npol"], vh=spec["vh"], ei=spec["ei"],
    )
    if args.pt and Path(args.pt).exists():
        model.load_state_dict(torch.load(args.pt, map_location="cpu", weights_only=True))
        print(f"Loaded float32 checkpoint: {args.pt}")
    else:
        tn.load_warm_start(model, spec)
        print(f"Loaded 18-bit weights: {args.weights_18}")
    model = model.to(device).eval()

    base_sub = Path(args.template).read_text(encoding="utf-8")
    # Replace budget pair (supports 950.:62. or 800.:60.)
    budget_repl = f"{args.budget_t1}.:{args.budget_tn}."
    if "950.:62." in base_sub:
        base_sub = base_sub.replace("950.:62.", budget_repl, 1)
    elif "800.:60." in base_sub:
        base_sub = base_sub.replace("800.:60.", budget_repl, 1)
    m_old = max(re.finditer(r'"([^"\\]*(?:\\.[^"\\]*)*)"', base_sub), key=lambda m: len(m.group(1)))
    code_u16 = len((base_sub[: m_old.start(1)] + base_sub[m_old.end(1) :]).encode("utf-16-le")) // 2
    max_w_u16 = args.max_utf16 - code_u16
    print(f"Template code UTF-16={code_u16:,} | max weight UTF-16={max_w_u16:,} (target <= {args.max_utf16:,})")

    X = P = Z = X_p = P_p = None
    if args.eval_shard and Path(args.eval_shard).exists():
        mm = np.memmap(args.eval_shard, dtype=np.float16, mode="r").reshape(-1, 550)
        n = min(len(mm), args.eval_samples)
        sub_arr = np.array(mm[-n:], dtype=np.float32)
        del mm
        X = torch.from_numpy(sub_arr[:, :224]).to(device)
        P = torch.from_numpy(sub_arr[:, 448:497]).to(device)
        Z = torch.from_numpy(sub_arr[:, 547]).to(device)
        m_dp = sub_arr[:, 548] > 0.5
        X_p, P_p = X[m_dp], P[m_dp]

    def eval_txt(txt: str):
        u = len(txt.encode("utf-16-le")) // 2
        if X is None:
            return u, 0.0, 0.0
        sp = tn.decode_v5(txt)
        m2 = tn.NetV5(
            ni=sp["ni"], wi=sp["wi"], df=sp["df"], nb=sp["nb"],
            npol=sp["npol"], vh=sp["vh"], ei=sp["ei"],
        )
        tn.load_warm_start(m2, sp)
        m2 = m2.to(device).eval()
        with torch.no_grad():
            val = m2(X)[1]
            mse_z = ((val.squeeze(-1) - Z) ** 2).mean().item()
            pol_d = m2(X_p)[0][:, :49]
            pol_d = torch.where(P_p >= 0, pol_d, torch.tensor(-1e9, device=pol_d.device))
            top1 = (pol_d.argmax(1) == P_p.argmax(1)).float().mean().item() * 100.0
        return u, mse_z, top1

    u18, mz18, tp18 = eval_txt(w18_txt)
    print(f"BASE 18-bit: u16={u18:,} mse_z={mz18:.5f} top1={tp18:.2f}%")

    best = None
    for l0 in [83, 79, 75, 71, 67, 63]:
        for v1 in [95, 79, 63, 47]:
            for pol_q in [15, 14]:
                txt = pack_custom(model, bits=16, l0_q=l0, inner_q=15, pol_q=pol_q, val1_q=v1)
                u = len(txt.encode("utf-16-le")) // 2
                if u <= max_w_u16:
                    u, mz, tp = eval_txt(txt)
                    tag = f"l0={l0}_i15_p{pol_q}_v{v1}_b16"
                    print(f"  CAND {tag}: u16={u:,} (+code={u + code_u16:,}) mse_z={mz:.5f} top1={tp:.2f}%")
                    if X is None:
                        # No eval shard: pick the largest fitting weight budget with pol_q=15 preferred
                        score_key = -(u + (5000 if pol_q == 15 else 0))
                    else:
                        score_key = mz + (0.0015 if pol_q < 15 else 0.0)
                    if best is None or score_key < best[0]:
                        best = (score_key, mz, tp, u, tag, txt)
    assert best is not None, "No quantization candidate fit under max UTF-16 limit!"
    _, best_mz, best_tp, best_u, best_tag, best_txt = best

    out_cpp = Path(args.out_cpp)
    out_cpp.parent.mkdir(parents=True, exist_ok=True)
    final_txt = base_sub[: m_old.start(1)] + best_txt + base_sub[m_old.end(1) :]
    out_cpp.write_text(final_txt, encoding="utf-8")
    u_tot = len(final_txt.encode("utf-16-le")) // 2
    assert u_tot <= 100000, f"Exceeded 100K UTF-16: {u_tot}"

    if args.out_weights:
        ow = Path(args.out_weights)
        ow.parent.mkdir(parents=True, exist_ok=True)
        ow.write_text(best_txt, encoding="utf-8")

    sha = hashlib.sha256(out_cpp.read_bytes()).hexdigest()
    print(
        f"SELECTED {best_tag} | w_u16={best_u:,} | total_u16={u_tot:,} / 100,000 | "
        f"mse_z={best_mz:.5f} | top1={best_tp:.2f}% | sha256={sha}"
    )


if __name__ == "__main__":
    main()
