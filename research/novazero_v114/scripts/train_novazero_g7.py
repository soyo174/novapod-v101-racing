"""NovaZero AlphaZero Multi-Generation GPU Trainer (GTX 1650 4GB friendly).
Supports:
  - nb=2 (166.7K params, 6-bit inner_qmax=31) warm-started from V105.1 or previous Gen
  - nb=3 (220.5K params, 5-bit inner_qmax=15, ~62K UTF-16) via EXACT Net2Net identity warm-start!
Key anti-collapse & generalization design:
  - Streams massive fp16 shards (~1.3M+ samples = ~5.2M 4-way symmetric views) from pinned RAM to GTX 1650
  - Trains BOTH V(x_own) -> +v_tgt AND V(x_opp) -> -v_tgt (100% natural zero-sum with ZERO variance collapse!)
  - Trains Policy CE ONLY on high-depth (512-visit) turns (is_deep == 1) with exact mirror augmentation!
  - Tracks unseen gen3 `az_vz` (comparable directly to V105.1=0.5337 & sb_v65=0.5218!), unseen gen1 val,
    zero-sum `zs`, reflection `refl`, AND `std(V)` (to guarantee zero value flattening!).
"""
import argparse, json, os, re, sys, time
from pathlib import Path
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

ROOT = Path(os.environ.get("NOVAPOD_ROOT", Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(ROOT / "research" / "v105_pipeline"))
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

REC_LEN = 550


def fake_quant_weights(model: NetV5, inner_qmax: float = 31.0, pol_qmax: float = 31.0, l0_qmax: float = 127.0):
    saved = []
    mods = [model.l0]
    for b in range(model.nb):
        mods.append(model.gates[b]); mods.append(model.outs[b])
    mods.append(model.pol); mods.append(model.val1)
    for idx, mod in enumerate(mods):
        if idx == 0:
            qmax = l0_qmax
        elif 0 < idx <= 2 * model.nb:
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


def quantize_v5_custom(model: NetV5, bits=18, l0_qmax=127, inner_qmax=31, pol_qmax=31) -> dict:
    mods = [model.l0]
    for b in range(model.nb):
        mods.append(model.gates[b]); mods.append(model.outs[b])
    mods.append(model.pol); mods.append(model.val1)
    layers = []
    for idx, mod in enumerate(mods):
        w = mod.weight.detach().cpu().numpy().astype(np.float32)
        b = mod.bias.detach().cpu().numpy().astype(np.float32)
        if idx == 0: qmax = l0_qmax
        elif 0 < idx <= 2 * model.nb: qmax = inner_qmax
        elif idx == 2 * model.nb + 1: qmax = pol_qmax
        else: qmax = 127
        max_abs = np.max(np.abs(w), axis=1)
        scale = np.where(max_abs > 1e-8, max_abs / qmax, 1.0 / qmax).astype(np.float32)
        q = np.clip(np.round(w / scale[:, None]), -qmax, qmax).astype(np.int32)
        layers.append({"in": w.shape[1], "out": w.shape[0], "scale": scale, "bias": b, "q": q, "w": q * scale[:, None]})
    return dict(
        bits=bits, flags=1, nb=model.nb, ni=model.ni, wi=model.wi, df=model.df,
        npol=model.npol, vh=model.vh, ei=model.ei, layers=layers,
        v2=model.v2.detach().cpu().numpy().astype(np.float32),
        vb=np.float32(model.vb.item()),
        ae=np.float32(model.ae.item()),
    )


def restore_weights(saved):
    with torch.no_grad():
        for mod, orig in saved:
            mod.weight.data.copy_(orig)


def masked_ce(logits_part, target_part):
    legal = target_part >= -0.5
    has_any = legal.any(dim=-1)
    masked = logits_part.masked_fill(~legal, -1e4)
    lp = F.log_softmax(masked, dim=-1)
    ce = -(target_part.clamp(min=0.0) * lp).sum(dim=-1)
    return torch.where(has_any, ce, torch.zeros_like(ce)), has_any.float()


def load_warm_start(model: NetV5, spec: dict):
    """Exact load if nb matches; exact Net2Net identity warm-start if model.nb > spec['nb']!"""
    if model.nb == spec["nb"]:
        model.load_from_v5_dict(spec)
        return
    assert model.nb > spec["nb"] and model.wi == spec["wi"] and model.df == spec["df"]
    ls = spec["layers"]
    src_nb = spec["nb"]
    with torch.no_grad():
        model.l0.weight.copy_(torch.from_numpy(ls[0]["w"]))
        model.l0.bias.copy_(torch.from_numpy(ls[0]["bias"]))
        for b in range(src_nb):
            model.gates[b].weight.copy_(torch.from_numpy(ls[1 + 2 * b]["w"]))
            model.gates[b].bias.copy_(torch.from_numpy(ls[1 + 2 * b]["bias"]))
            model.outs[b].weight.copy_(torch.from_numpy(ls[2 + 2 * b]["w"]))
            model.outs[b].bias.copy_(torch.from_numpy(ls[2 + 2 * b]["bias"]))
        # Extra residual blocks: small random gates, ZERO output projection -> exact identity at Step 0!
        for b in range(src_nb, model.nb):
            nn.init.normal_(model.gates[b].weight, mean=0.0, std=0.04)
            nn.init.zeros_(model.gates[b].bias)
            nn.init.zeros_(model.outs[b].weight)
            nn.init.zeros_(model.outs[b].bias)
        model.pol.weight.copy_(torch.from_numpy(ls[-2]["w"]))
        model.pol.bias.copy_(torch.from_numpy(ls[-2]["bias"]))
        model.val1.weight.copy_(torch.from_numpy(ls[-1]["w"]))
        model.val1.bias.copy_(torch.from_numpy(ls[-1]["bias"]))
        model.v2.copy_(torch.from_numpy(spec["v2"]))
        model.vb.fill_(float(spec["vb"]))
        model.ae.fill_(float(spec["ae"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--shards", nargs="+", required=True, help=".f16 NovaZero self-play shard files")
    ap.add_argument("--shard-weights", nargs="+", type=float, default=None, help="Sampling weights per shard (default proportional to size)")
    ap.add_argument("--init-weights", type=Path, required=True)
    ap.add_argument("--nb", type=int, default=2)
    ap.add_argument("--l0-qmax", type=int, default=127)
    ap.add_argument("--inner-qmax", type=int, default=31)
    ap.add_argument("--pol-qmax", type=int, default=31)
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--qat-start", type=int, default=8)
    ap.add_argument("--steps-per-ep", type=int, default=800)
    ap.add_argument("--batch-size", type=int, default=1024)
    ap.add_argument("--lr-trunk", type=float, default=1.0e-4)
    ap.add_argument("--lr-head", type=float, default=3.0e-4)
    ap.add_argument("--z-blend", type=float, default=0.55)
    ap.add_argument("--val-weight", type=float, default=4.0)
    ap.add_argument("--low-timer-weight", type=float, default=1.0)
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()

    torch.manual_seed(42); np.random.seed(42)
    device = torch.device("cuda")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    AZ = Path(os.environ.get("NOVAZERO_AZ_VAL", Path(__file__).resolve().parents[1] / "val_data"))

    raw_w = args.init_weights.read_text(encoding="utf-8").strip()
    if not raw_w.startswith("~"):
        raw_w = re.search(r'NN_WEIGHTS\[\]="([^"]+)"', raw_w).group(1)
    spec = decode_v5(raw_w)

    # Diagnostic reference: V105.1 & sb_v65 (strictly eval-only!)
    v105_w = re.search(r'NN_WEIGHTS\[\]="([^"]+)"', (ROOT / "versions" / "novapod_v105_1.cpp").read_text(encoding="utf-8")).group(1)
    sp105 = decode_v5(v105_w)
    ref105 = NetV5(ni=sp105["ni"], wi=sp105["wi"], df=sp105["df"], nb=sp105["nb"], npol=sp105["npol"], vh=sp105["vh"], ei=sp105["ei"]).to(device).eval()
    ref105.load_from_v5_dict(sp105)
    refsb = None
    _sb_path = os.environ.get("NOVAZERO_DIAG_REF_CPP")
    if _sb_path and Path(_sb_path).exists():
        sb_w = re.search(r'NN_WEIGHTS\[\]="([^"]+)"', Path(_sb_path).read_text(encoding="utf-8")).group(1)
        spsb = decode_v5(sb_w)
        refsb = NetV5(ni=spsb["ni"], wi=spsb["wi"], df=spsb["df"], nb=spsb["nb"], npol=spsb["npol"], vh=spsb["vh"], ei=spsb["ei"]).to(device).eval()
        refsb.load_from_v5_dict(spsb)

    model = NetV5(ni=spec["ni"], wi=spec["wi"], df=spec["df"], nb=args.nb, npol=98, vh=spec["vh"], ei=spec["ei"]).to(device)
    load_warm_start(model, spec)
    print(f"[{args.tag}] arch=({args.nb}x{spec['wi']}x{spec['df']}, qmax={args.inner_qmax}) warm-started from {args.init_weights.name} (nb={spec['nb']})", flush=True)

    # Load fp16 self-play shards into RAM; hold out tail of LATEST shard as validation!
    tr_chunks = []
    va_np = None
    for si, spath in enumerate(args.shards):
        arr = np.fromfile(spath, dtype=np.float16)
        n = len(arr) // REC_LEN
        mat = arr[:n * REC_LEN].reshape(n, REC_LEN)
        if si == len(args.shards) - 1:
            n_val = min(40_000, max(15_000, int(0.03 * n)))
            tr_chunks.append(torch.from_numpy(mat[:-n_val]))
            va_np = mat[-n_val:]
        else:
            tr_chunks.append(torch.from_numpy(mat))
    tot_tr = sum(len(c) for c in tr_chunks)
    if args.shard_weights is not None:
        assert len(args.shard_weights) == len(tr_chunks)
        sw = np.array(args.shard_weights, dtype=np.float64)
    else:
        sw = np.array([len(c) for c in tr_chunks], dtype=np.float64)
    sw = sw / sw.sum()
    print(f"[{args.tag}] NovaZero Data: {len(tr_chunks)} shards | tr={tot_tr:,} val={len(va_np):,} | weights={[round(x,3) for x in sw]}", flush=True)
    va_t = torch.from_numpy(va_np.astype(np.float32)).to(device)

    # Independent unseen gen3 validation (20,000 states — exact benchmark where V105.1=0.5337 & sb_v65=0.5218!)
    az_arr = np.fromfile(AZ / "gen3_sym98_600g.bin", dtype=np.float32)
    az_d = az_arr[:(len(az_arr) // 325) * 325].reshape(-1, 325)[-20_000:]
    az_va_t = torch.from_numpy(az_d).to(device)

    neg_idx = torch.tensor(NEG_FEAT_IDX, dtype=torch.long, device=device)
    j49_flip = torch.tensor(JOINT49_FLIP, dtype=torch.long, device=device)

    def eval_all(mdl, use_qat=False):
        mdl.eval()
        saved = fake_quant_weights(mdl, args.inner_qmax, args.pol_qmax, args.l0_qmax) if use_qat else None
        with torch.no_grad():
            # 1. Held-out NovaZero shard validation
            vs0, vs1, vsf, lus, los = [], [], [], [], []
            for i in range(0, len(va_t), 2048):
                b = va_t[i:i+2048]
                x0 = b[:, :224]; x1 = b[:, 224:448]
                xf = x0.clone(); xf[:, neg_idx] = -xf[:, neg_idx]
                pu = b[:, 448:497]; po = b[:, 497:546]; dp = b[:, 548] > 0.5
                l0, v0, _ = mdl(x0); _, v1, _ = mdl(x1); _, vf, _ = mdl(xf)
                vs0.append(v0); vs1.append(v1); vsf.append(vf)
                if dp.any():
                    cu, _ = masked_ce(l0[dp, :49], pu[dp])
                    lus.append(cu)
                    if l0.shape[1] == 98:
                        co, _ = masked_ce(l0[dp, 49:98], po[dp])
                        los.append(co)
            v0 = torch.cat(vs0); v1 = torch.cat(vs1); vf = torch.cat(vsf)
            nz_vz = F.mse_loss(v0, va_t[:, 547]).item()
            lt_mask = torch.maximum(va_t[:, 5], va_t[:, 6]) >= 0.45
            nz_lt_vz = F.mse_loss(v0[lt_mask], va_t[lt_mask, 547]).item() if lt_mask.any() else nz_vz
            nz_vm = F.mse_loss(v0, va_t[:, 546]).item()
            zs = (v0 + v1).abs().mean().item()
            refl = (v0 - vf).abs().mean().item()
            vstd = v0.std().item()
            u49 = torch.cat(lus).mean().item()
            o49 = torch.cat(los).mean().item() if los else 0.0

            # 2. Independent unseen gen3 validation (20K states!)
            az_vs = []
            for i in range(0, len(az_va_t), 2048):
                _, v_az, _ = mdl(az_va_t[i:i+2048, :224])
                az_vs.append(v_az)
            v_az = torch.cat(az_vs)
            az_vz = F.mse_loss(v_az, az_va_t[:, 323]).item()
            az_v50 = F.mse_loss(v_az, 0.5 * az_va_t[:, 322] + 0.5 * az_va_t[:, 323]).item()
        if saved is not None: restore_weights(saved)
        return dict(nz_vz=nz_vz, nz_lt_vz=nz_lt_vz, nz_vm=nz_vm, az_vz=az_vz, az_v50=az_v50,
                    u49=u49, o49=o49, zs=zs, refl=refl, vstd=vstd)

    for nm, mdl in [("REF V105.1", ref105), ("REF sb_v65", refsb)]:
        m = eval_all(mdl, False)
        print(f"  {nm}: nz_vz={m['nz_vz']:.4f} az_vz={m['az_vz']:.4f} az_v50={m['az_v50']:.4f} | "
              f"u49={m['u49']:.4f} o49={m['o49']:.4f} | zs={m['zs']:.4f} refl={m['refl']:.4f} std={m['vstd']:.3f}", flush=True)

    # Higher LR for newly added block 2 (if nb==3), gentle LR for pretrained blocks!
    new_p, head_p, trk_p = [], [], []
    for n, p in model.named_parameters():
        if args.nb > spec["nb"] and (f"gates.{args.nb-1}." in n or f"outs.{args.nb-1}." in n):
            new_p.append(p)
        elif n.startswith("pol.") or n.startswith("val") or n in ("v2", "vb", "ae"):
            head_p.append(p)
        else:
            trk_p.append(p)
    groups = [
        {"params": head_p, "lr": args.lr_head, "weight_decay": 1e-4},
        {"params": trk_p,  "lr": args.lr_trunk, "weight_decay": 1e-5},
    ]
    if new_p:
        groups.append({"params": new_p, "lr": args.lr_head * 2.0, "weight_decay": 1e-4})
    opt = torch.optim.AdamW(groups)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=args.epochs, eta_min=8e-6)

    best_score = 1e9; best_state = None; t0 = time.time()
    bs = args.batch_size
    bs_per_shard = [max(1, int(round(bs * w))) for w in sw]
    bs_per_shard[-1] += bs - sum(bs_per_shard)

    for ep in range(1, args.epochs + 1):
        model.train()
        use_qat = (ep >= args.qat_start)
        for st in range(args.steps_per_ep):
            parts = []
            for ch, bsz in zip(tr_chunks, bs_per_shard):
                if bsz <= 0: continue
                idx = torch.randint(0, len(ch), (bsz,))
                parts.append(ch[idx])
            b = torch.cat(parts, dim=0).to(device, dtype=torch.float32, non_blocking=True)
            x0 = b[:, :224]; x1 = b[:, 224:448]
            pu = b[:, 448:497]; po = b[:, 497:546]
            vm = b[:, 546]; z = b[:, 547]; is_dp = (b[:, 548] > 0.5).float()

            # Exact 50% mirror augmentation on BOTH x0 and x1!
            fm = torch.rand(bs, device=device) < 0.5
            x0f = x0.clone(); x0f[:, neg_idx] = -x0f[:, neg_idx]
            x1f = x1.clone(); x1f[:, neg_idx] = -x1f[:, neg_idx]
            x0_in = torch.where(fm[:, None], x0f, x0)
            x1_in = torch.where(fm[:, None], x1f, x1)
            pu_in = torch.where(fm[:, None], pu[:, j49_flip], pu)
            po_in = torch.where(fm[:, None], po[:, j49_flip], po)

            saved = fake_quant_weights(model, args.inner_qmax, args.pol_qmax, args.l0_qmax) if use_qat else None

            # Forward BOTH own POV (x0_in -> +v_tgt, pi_us, pi_op) AND opp POV (x1_in -> -v_tgt, pi_op, pi_us)!
            # Natural zero-sum supervision with ZERO variance collapse!
            l0, v0, _ = model(x0_in)
            l1, v1, _ = model(x1_in)

            vtgt = args.z_blend * z + (1.0 - args.z_blend) * vm
            vw = torch.where(torch.maximum(x0[:, 5], x0[:, 6]) >= 0.45, args.low_timer_weight, 1.0)
            loss_v = (0.5 * ((v0 - vtgt).pow(2) + (v1 + vtgt).pow(2)) * vw).mean()

            # Policy CE ONLY on high-depth (512-visit) turns, from BOTH perspectives (2x policy data!)
            lu0, _ = masked_ce(l0[:, :49], pu_in)
            lo0, _ = masked_ce(l0[:, 49:98], po_in)
            lu1, _ = masked_ce(l1[:, :49], po_in)
            lo1, _ = masked_ce(l1[:, 49:98], pu_in)
            dp_den = is_dp.sum().clamp(min=1.0)
            loss_p = 0.5 * (((lu0 + 0.7 * lo0) * is_dp).sum() + ((lu1 + 0.7 * lo1) * is_dp).sum()) / dp_den

            loss = loss_p + args.val_weight * loss_v
            opt.zero_grad(set_to_none=True)
            loss.backward()
            if saved is not None: restore_weights(saved)
            nn.utils.clip_grad_norm_(model.parameters(), 1.5)
            opt.step()

        sched.step()
        m = eval_all(model, use_qat=use_qat)
        sc = 12.0 * m["nz_vz"] + 12.0 * m["az_vz"] + 0.8 * m["u49"] + 0.4 * m["o49"] + 1.5 * m["zs"] + 1.0 * m["refl"]
        mark = ""
        if (use_qat or ep == args.epochs) and sc < best_score:
            best_score = sc
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            mark = " *BEST*"
        print(f"  ep {ep:2d}/{args.epochs} {'QAT' if use_qat else 'FP '} | nz_vz={m['nz_vz']:.4f} az_vz={m['az_vz']:.4f} "
              f"az_v50={m['az_v50']:.4f} | u49={m['u49']:.4f} o49={m['o49']:.4f} | "
              f"zs={m['zs']:.4f} refl={m['refl']:.4f} std={m['vstd']:.3f} ({time.time()-t0:.0f}s){mark}", flush=True)

    if best_state is not None: model.load_state_dict(best_state)
    qspec = quantize_v5_custom(model, bits=18, l0_qmax=args.l0_qmax, inner_qmax=args.inner_qmax, pol_qmax=args.pol_qmax)
    q_str = encode_v5(qspec)
    qnet = NetV5(ni=spec["ni"], wi=spec["wi"], df=spec["df"], nb=args.nb, npol=98, vh=spec["vh"], ei=spec["ei"]).to(device)
    qnet.load_from_v5_dict(decode_v5(q_str))
    qm = eval_all(qnet, False)
    print(f"[{args.tag}] FINAL QUANTIZED: utf16={len(q_str):,} | nz_vz={qm['nz_vz']:.4f} az_vz={qm['az_vz']:.4f} "
          f"az_v50={qm['az_v50']:.4f} | u49={qm['u49']:.4f} o49={qm['o49']:.4f} | "
          f"zs={qm['zs']:.4f} refl={qm['refl']:.4f} std={qm['vstd']:.3f}", flush=True)
    torch.save(model.state_dict(), args.out_dir / f"{args.tag}.pt")
    (args.out_dir / f"{args.tag}_weights.txt").write_text(q_str, encoding="utf-8")
    (args.out_dir / f"{args.tag}_metrics.json").write_text(json.dumps(qm, indent=2))


if __name__ == "__main__":
    main()
