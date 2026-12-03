"""GPU QAT trainer for NovaPod NetV5 Symmetric 49+49=98 Joint Policy + Calibrated Value Head.
Supports:
- Warm-start from 30-pol, 65-pol, or 98-pol NetV5 weights
- Separate trunk/head learning rates + L2 anchor regularization (prevents forgetting v51a!)
- 6-bit (inner_qmax=31) or 5-bit (inner_qmax=15) inner residual block QAT
- Exact left-right mirror flip augmentation on x[224], pi_us49[49], pi_opp49[49]
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

sys.path.insert(0, str(Path(__file__).resolve().parent))
from net_v5_codec import NetV5, decode_v5, encode_v5

KEEP7_FLIP = [2, 1, 0, 4, 3, 5, 6]
JOINT49_FLIP = [KEEP7_FLIP[a] * 7 + KEEP7_FLIP[b] for a in range(7) for b in range(7)]

NEG_FEAT_IDX = []
for i in range(4):
    b = 8 + 24 * i
    for m in (1, 4, 7, 9, 13, 17):
        NEG_FEAT_IDX.append(b + m)
    NEG_FEAT_IDX.append(105 + 6 * i)
    NEG_FEAT_IDX.append(156 + 3 * i)
    NEG_FEAT_IDX.append(177 + 8 * i)
NEG_FEAT_IDX.extend([145, 148, 218, 219])
NEG_FEAT_IDX = sorted(set(NEG_FEAT_IDX))

# 325-float record layout: x[224], pi_us49[49], pi_opp49[49], v_mcts[1], z_outcome[1], weight[1]
REC_FLOATS = 325


def fake_quant_weights(model: NetV5, inner_qmax: float = 31.0, pol_qmax: float = 31.0):
    saved = []
    mods = [model.l0]
    for b in range(model.nb):
        mods.append(model.gates[b])
        mods.append(model.outs[b])
    mods.append(model.pol)
    mods.append(model.val1)
    for idx, mod in enumerate(mods):
        if 0 < idx <= 2 * model.nb:
            qmax = inner_qmax
        elif idx == 2 * model.nb + 1:
            qmax = pol_qmax
        else:
            qmax = 127.0
        w = mod.weight
        saved.append((mod, w.data.clone()))
        with torch.no_grad():
            scale = w.abs().amax(dim=1, keepdim=True).clamp(min=1e-6) / qmax
            wq = torch.round(w / scale).clamp(-qmax, qmax) * scale
        mod.weight.data.copy_(wq)
    return saved


def restore_weights(saved):
    with torch.no_grad():
        for mod, orig in saved:
            mod.weight.data.copy_(orig)


def load_shards(paths):
    chunks = []
    for p in paths:
        arr = np.fromfile(p, dtype=np.float32)
        n = len(arr) // REC_FLOATS
        if n > 0:
            chunks.append(arr[:n * REC_FLOATS].reshape(n, REC_FLOATS))
    if not chunks:
        raise RuntimeError("No training samples found")
    return np.concatenate(chunks, axis=0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shards", nargs="+", required=True)
    ap.add_argument("--init-weights", type=Path, required=True, help="C++ file or raw ~weights.txt")
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--epochs", type=int, default=18)
    ap.add_argument("--batch-size", type=int, default=1024)
    ap.add_argument("--lr-head", type=float, default=8e-4)
    ap.add_argument("--lr-trunk", type=float, default=1.5e-4)
    ap.add_argument("--anchor-lambda", type=float, default=3e-4)
    ap.add_argument("--val-blend", type=float, default=0.50)
    ap.add_argument("--opp-weight", type=float, default=0.65)
    ap.add_argument("--val-weight", type=float, default=1.50)
    ap.add_argument("--inner-qmax", type=int, default=31, help="31 for 6-bit, 15 for 5-bit inner blocks")
    ap.add_argument("--pol-qmax", type=int, default=31, help="31 for fast u8xs8 AVX2 policy head, 127 for s16xs8")
    ap.add_argument("--qat-start", type=int, default=8)
    ap.add_argument("--freeze-trunk", action="store_true")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    args.out_dir.mkdir(parents=True, exist_ok=True)

    txt = args.init_weights.read_text(encoding="utf-8").strip()
    if txt.startswith("~"):
        w_str = txt
    else:
        w_str = re.search(r'NN_WEIGHTS\[\]="([^"]+)"', txt).group(1)
    spec = decode_v5(w_str)
    model = NetV5(ni=spec["ni"], wi=spec["wi"], df=spec["df"], nb=spec["nb"], npol=98, vh=spec["vh"], ei=spec["ei"]).to(device)
    model.load_from_v5_dict(spec, expand_to_98=(spec["npol"] != 98))
    print(f"Loaded warm-start from {args.init_weights.name} (src npol={spec['npol']} -> 98, inner_qmax={args.inner_qmax}) on {device}", flush=True)

    # Save trunk+value anchor parameters for L2 regularization against forgetting
    anchor = {}
    for name, p in model.named_parameters():
        if not name.startswith("pol."):
            anchor[name] = p.detach().clone()

    data = load_shards(args.shards)
    n_tot = len(data)
    n_val = max(4000, int(0.08 * n_tot))
    n_tr = n_tot - n_val
    tr_np, va_np = data[:n_tr], data[n_tr:]
    print(f"Loaded {n_tot:,} samples (train={n_tr:,}, val={n_val:,}, {data.nbytes/1e6:.1f} MB)", flush=True)

    # Keep validation on GPU; stream train from pinned CPU if > 1.2 GB, else preload on GPU
    va_t = torch.from_numpy(va_np).to(device)
    on_gpu = (tr_np.nbytes < 1_200_000_000)
    tr_t = torch.from_numpy(tr_np).to(device) if on_gpu else torch.from_numpy(tr_np).pin_memory()
    print(f"Train tensor placement: {'GPU VRAM' if on_gpu else 'Pinned CPU'}", flush=True)

    neg_idx = torch.tensor(NEG_FEAT_IDX, dtype=torch.long, device=device)
    j49_flip = torch.tensor(JOINT49_FLIP, dtype=torch.long, device=device)

    head_params = [p for n, p in model.named_parameters() if n.startswith("pol.")]
    trunk_params = [p for n, p in model.named_parameters() if not n.startswith("pol.")]
    if args.freeze_trunk or args.lr_trunk <= 0:
        for p in trunk_params:
            p.requires_grad_(False)
        param_groups = [{"params": head_params, "lr": args.lr_head, "weight_decay": 1e-4}]
        print("Mode: FROZEN TRUNK (training 98-pol head only)", flush=True)
    else:
        param_groups = [
            {"params": head_params, "lr": args.lr_head, "weight_decay": 1e-4},
            {"params": trunk_params, "lr": args.lr_trunk, "weight_decay": 1e-5},
        ]
        print(f"Mode: FULL FINE-TUNE (lr_head={args.lr_head}, lr_trunk={args.lr_trunk}, anchor={args.anchor_lambda})", flush=True)

    opt = torch.optim.AdamW(param_groups)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=args.epochs, eta_min=1e-5)

    def masked_ce(logits_part, target_part):
        legal = target_part >= -0.5
        has_any = legal.any(dim=-1)
        masked = logits_part.masked_fill(~legal, -1e4)
        lp = F.log_softmax(masked, dim=-1)
        tgt = target_part.clamp(min=0.0)
        ce = -(tgt * lp).sum(dim=-1)
        return torch.where(has_any, ce, torch.zeros_like(ce)), has_any.float()

    def eval_split(tensor):
        model.eval()
        tot_u = tot_o = tot_oc = tot_v = tot_brier = 0.0
        n_all = len(tensor)
        with torch.no_grad():
            for i in range(0, n_all, 2048):
                b = tensor[i:i + 2048]
                x = b[:, :224]
                pu = b[:, 224:273]
                po = b[:, 273:322]
                vm = b[:, 322]
                zo = b[:, 323]
                logits, val, _ = model(x)
                lu, _ = masked_ce(logits[:, :49], pu)
                lo, mo = masked_ce(logits[:, 49:98], po)
                vtgt = args.val_blend * zo + (1.0 - args.val_blend) * vm
                lv = F.mse_loss(val, vtgt)
                brier = ((0.5 * (val + 1.0) - 0.5 * (zo + 1.0)) ** 2).mean()
                bs = len(b)
                tot_u += lu.mean().item() * bs
                tot_o += (lo * mo).sum().item()
                tot_oc += mo.sum().item()
                tot_v += lv.item() * bs
                tot_brier += brier.item() * bs
        return tot_u / n_all, tot_o / max(1.0, tot_oc), tot_v / n_all, tot_brier / n_all

    # Evaluate warm-start quantized
    saved0 = fake_quant_weights(model, args.inner_qmax, args.pol_qmax)
    vu0, vo0, vv0, vb0 = eval_split(va_t)
    restore_weights(saved0)
    print(f"Epoch  0 (warm-start q={args.inner_qmax}, pq={args.pol_qmax}): val_u={vu0:.4f} val_o={vo0:.4f} val_v={vv0:.4f} brier={vb0:.4f}", flush=True)

    best_score = 1e9
    best_state = None
    t_start = time.time()

    for ep in range(1, args.epochs + 1):
        model.train()
        perm = torch.randperm(n_tr, device=device if on_gpu else "cpu")
        use_qat = (ep >= args.qat_start)
        for i in range(0, n_tr, args.batch_size):
            idx = perm[i:i + args.batch_size]
            b = tr_t[idx] if on_gpu else tr_t[idx].to(device, non_blocking=True)
            x = b[:, :224].clone()
            pu = b[:, 224:273]
            po = b[:, 273:322]
            vm = b[:, 322]
            zo = b[:, 323]
            sw = b[:, 324]

            # Exact 50% mirror-flip augmentation
            flip_mask = torch.rand(len(b), device=device) < 0.5
            if flip_mask.any():
                x_neg = torch.zeros_like(x, dtype=torch.bool)
                x_neg[:, neg_idx] = True
                x[flip_mask.unsqueeze(1) & x_neg] *= -1.0
                pu = pu.clone(); po = po.clone()
                pu[flip_mask] = pu[flip_mask][:, j49_flip]
                po[flip_mask] = po[flip_mask][:, j49_flip]

            opt.zero_grad(set_to_none=True)
            saved = fake_quant_weights(model, args.inner_qmax, args.pol_qmax) if use_qat else None
            logits, val, _ = model(x)
            lu, _ = masked_ce(logits[:, :49], pu)
            lo, mo = masked_ce(logits[:, 49:98], po)
            loss_u = (lu * sw).mean()
            loss_o = (lo * mo * sw).sum() / (mo * sw).sum().clamp(min=1.0)
            vtgt = args.val_blend * zo + (1.0 - args.val_blend) * vm
            loss_v = (((val - vtgt) ** 2) * sw).mean()
            loss = loss_u + args.opp_weight * loss_o + args.val_weight * loss_v

            if not args.freeze_trunk and args.lr_trunk > 0 and args.anchor_lambda > 0:
                reg = 0.0
                for name, p in model.named_parameters():
                    if name in anchor:
                        reg = reg + (p - anchor[name]).pow(2).sum()
                loss = loss + args.anchor_lambda * reg

            loss.backward()
            if saved is not None:
                restore_weights(saved)
            nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            opt.step()
        sched.step()

        saved = fake_quant_weights(model, args.inner_qmax, args.pol_qmax)
        vu, vo, vv, vb = eval_split(va_t)
        restore_weights(saved)
        score = vu + args.opp_weight * vo + args.val_weight * vv
        mark = ""
        if score < best_score:
            best_score = score
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            mark = " *"
        print(f"Epoch {ep:2d} ({time.time()-t_start:4.1f}s){' [QAT]' if use_qat else '      '}: "
              f"val_u={vu:.4f} val_o={vo:.4f} val_v={vv:.4f} brier={vb:.4f}{mark}", flush=True)

    model.load_state_dict(best_state)
    qspec = model.to_quantized_v5_dict(bits=18, inner_qmax=args.inner_qmax, pol_qmax=args.pol_qmax)
    w_out = encode_v5(qspec)
    (args.out_dir / "weights_v5_sym98.txt").write_text(w_out, encoding="utf-8")
    torch.save(best_state, args.out_dir / "model_sym98.pt")
    meta = dict(n_samples=n_tot, best_score=best_score, weights_len=len(w_out), inner_qmax=args.inner_qmax)
    (args.out_dir / "train_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Saved packed sym98 weights ({len(w_out)} UTF-16 chars, qmax={args.inner_qmax}) to {args.out_dir / 'weights_v5_sym98.txt'}", flush=True)


if __name__ == "__main__":
    main()
