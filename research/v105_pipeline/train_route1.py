"""Warm-start multiple NetV5 models on the same game-disjoint self-play set."""
import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import time

import numpy as np
import torch
import torch.nn.functional as F

from net_v5_codec import NetV5, decode_v5, encode_v5
from train_sym98 import JOINT49_FLIP, NEG_FEAT_IDX, fake_quant_weights, restore_weights


def say(log_path, text):
    msg = f"[{datetime.now().strftime('%H:%M:%S')}] {text}"
    print(msg, flush=True)
    if log_path:
        with log_path.open("a", encoding="utf-8") as stream:
            stream.write(msg + "\n")


def load_games(directories, take, limit=None):
    paths = sorted(path for directory in directories for path in directory.glob("*.npz"))
    if limit is not None:
        if len(paths) < limit:
            raise ValueError(f"Expected at least {limit} completed games, found {len(paths)}")
        paths = paths[:limit]
    indices, seeds, courses = set(), set(), {}
    roots = {"train": [], "valid": []}
    anchors = {"train": [], "valid": []}
    metadata = []
    for path in paths:
        index, split = path.stem.split("-")
        if take and int(index) >= take:
            continue
        with np.load(path, allow_pickle=False) as data:
            seed, course = int(data["seed"]), tuple(data["course"].tolist())
            if index in indices or seed in seeds:
                raise ValueError(f"Duplicated self-play game {path.name}")
            if courses.setdefault(course, split) != split:
                raise ValueError(f"Course present in both training and validation: {seed}")
            indices.add(index)
            seeds.add(seed)
            root, anchor = data["root"], data["anchor"]
            if root.shape[1] != 325 or anchor.shape[1] != 226 or not len(root):
                raise ValueError(f"Invalid training matrix: {path.name}")
            root[:, 324] *= 512 / len(root)
            roots[split].append(root)
            anchors[split].append(anchor)
            metadata.append(dict(index=int(index), seed=seed, split=split, roots=len(root), anchors=len(anchor)))
    if not roots["train"] or not roots["valid"]:
        raise ValueError("Both game partitions need samples")
    return ({key: np.concatenate(value) for key, value in roots.items()},
            {key: np.concatenate(value) for key, value in anchors.items()}, metadata)


def init_model(path, device):
    text = path.read_text("utf-8").strip()
    if not text.startswith("~"):
        text = re.search(r'NN_WEIGHTS\s*\[\s*\]\s*=\s*"([^"\n]+)"', text)[1]
    spec = decode_v5(text)
    if spec["ni"] != 224 or spec["npol"] not in (30, 65, 98):
        raise ValueError(f"Unsupported warm-start model: {path}")
    model = NetV5(ni=spec["ni"], wi=spec["wi"], df=spec["df"], nb=spec["nb"], npol=98,
                  vh=spec["vh"], ei=spec["ei"]).to(device)
    model.load_from_v5_dict(spec, expand_to_98=spec["npol"] != 98)
    return model, hashlib_payload(text), spec["npol"]


def hashlib_payload(text):
    return sha256(text.encode("utf-8")).hexdigest()


def policy_loss(logits, target, weights):
    legal = target >= 0
    loss = -(target.clamp_min(0) * F.log_softmax(logits.masked_fill(~legal, -1e4), dim=-1)).sum(-1)
    weights = weights * legal.any(-1)
    return (loss * weights).sum() / weights.sum().clamp_min(1)


def mirror(x, negate):
    copy = x.clone()
    copy[:, negate] *= -1
    return copy


@torch.no_grad()
def metrics(model, data, anchors, device, negate, blend):
    model.eval()
    totals = torch.zeros(6, device=device)
    anchor_errors = []
    for rows in data.split(2048):
        rows = rows.to(device=device, dtype=torch.float32, non_blocking=True)
        x, weight = rows[:, :224], rows[:, 324]
        p, v, _ = model(x)
        _, flipped, _ = model(mirror(x, negate))
        teacher = blend * rows[:, 323] + (1 - blend) * rows[:, 322]
        v50 = .5 * (rows[:, 322] + rows[:, 323])
        totals += torch.stack((policy_loss(p[:, :49], rows[:, 224:273], weight) * weight.sum(),
                               policy_loss(p[:, 49:], rows[:, 273:322], weight) * weight.sum(),
                               ((v - rows[:, 323]).square() * weight).sum(),
                               ((v - teacher).square() * weight).sum(),
                               ((v - v50).square() * weight).sum(),
                               ((v - flipped).abs() * weight).sum()))
    for rows in anchors.split(2048):
        if len(rows):
            rows = rows.to(device=device, dtype=torch.float32, non_blocking=True)
            _, value, _ = model(rows[:, :224])
            anchor_errors.append((value - rows[:, 224]).abs().cpu())
    total_weight = float(data[:, 324].sum(dtype=torch.float32))
    result = dict(zip(("ce_us", "ce_opp", "mse_z", "mse_blend", "mse_v50", "mirror_mae"),
                      [float(t) / total_weight for t in totals]))
    result["anchor_p99"] = float(torch.quantile(torch.cat(anchor_errors), .99)) if anchor_errors else None
    return result


def fit(name, source, root, anchor, args, device):
    torch.manual_seed(args.seed)
    model, initial_sha, initial_width = init_model(source, device)
    say(args.log, f"{name}: warm-start {initial_width} -> 98 policies, SHA {initial_sha[:12]}")
    neg = torch.tensor(NEG_FEAT_IDX, device=device)
    joint = torch.tensor(JOINT49_FLIP, device=device)
    params = list(model.named_parameters())
    optim = torch.optim.AdamW([{"params": [v for k, v in params if k.startswith("pol.")], "lr": 4e-4},
                               {"params": [v for k, v in params if not k.startswith("pol.")], "lr": 1e-4}],
                              weight_decay=1e-5)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(optim, T_max=args.epochs, eta_min=1e-5)
    out = args.out / name
    out.mkdir(parents=True, exist_ok=True)

    def evaluate():
        saved = fake_quant_weights(model, 31, 31)
        result = metrics(model, root["valid"], anchor["valid"], device, neg, args.blend)
        restore_weights(saved)
        return result

    history = [evaluate()]
    say(args.log, f"{name} epoch 0: {json.dumps(history[0], sort_keys=True)}")

    TRAIN = root["train"]
    ANCHORS = anchor["train"]
    best = None
    for epoch in range(1, args.epochs + 1):
        start = time.monotonic()
        model.train()
        qat = epoch > int(.6 * args.epochs)
        indices = torch.randperm(len(TRAIN), device=TRAIN.device)
        for idx in indices.split(args.batch):
            row = TRAIN[idx].to(device=device, dtype=torch.float32, non_blocking=True)
            x = row[:, :224]
            weight = row[:, 324]
            target = args.blend * row[:, 323] + (1 - args.blend) * row[:, 322]
            if len(ANCHORS):
                aids = torch.randint(len(ANCHORS), (max(1, len(row) // 8),), device=ANCHORS.device)
                hard = ANCHORS[aids].to(device=device, dtype=torch.float32, non_blocking=True)
            optim.zero_grad(set_to_none=True)
            saved = fake_quant_weights(model, 31, 31) if qat else None
            p, v, _ = model(x)
            mp, mv, _ = model(mirror(x, neg))
            us = .5 * (policy_loss(p[:, :49], row[:, 224:273], weight) +
                       policy_loss(mp[:, :49], row[:, 224:273][:, joint], weight))
            opp = .5 * (policy_loss(p[:, 49:], row[:, 273:322], weight) +
                        policy_loss(mp[:, 49:], row[:, 273:322][:, joint], weight))
            value = (.5 * ((v - target).square() + (mv - target).square()) * weight).mean()
            loss = us + .65 * opp + 1.5 * value + .1 * (v - mv).square().mean()
            if len(ANCHORS):
                _, hv, _ = model(hard[:, :224])
                loss += .35 * (hv - hard[:, 224]).square().mean()
            loss.backward()
            if saved is not None:
                restore_weights(saved)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.)
            optim.step()
        sched.step()
        result = evaluate()
        result["seconds"] = time.monotonic() - start
        history.append(result)
        key = result["mse_z"] + .1 * (result["ce_us"] + .65 * result["ce_opp"])
        if best is None or key < best[0]:
            best = key, epoch, {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            torch.save(best[2], out / "best.pt")
        (out / "metrics.json").write_text(json.dumps({"warm_start": initial_sha, "best_epoch": best[1],
                                                     "history": history}, indent=2) + "\n", "utf-8")
        say(args.log, f"{name} epoch {epoch}{' QAT' if qat else ''}: {json.dumps(result, sort_keys=True)}")

    model.load_state_dict(best[2])
    packed = encode_v5(model.to_quantized_v5_dict(bits=18, inner_qmax=31, pol_qmax=31))
    exported = decode_v5(packed)
    if exported["npol"] != 98:
        raise ValueError("Exported policy width changed")
    (out / "weights.txt").write_text(packed, "utf-8")
    say(args.log, f"{name}: exported epoch {best[1]}, {len(packed)} UTF-16, SHA {hashlib_payload(packed)[:12]}.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--games", type=Path, nargs="+", required=True)
    p.add_argument("--init", nargs="+", required=True, metavar="NAME=FILE")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--log", type=Path)
    selection = p.add_mutually_exclusive_group()
    selection.add_argument("--take", type=int, default=0, help="Freeze a pilot prefix by shared index")
    selection.add_argument("--expect-games", type=int, help="Require every shared index below this count")
    selection.add_argument("--limit-games", type=int, help="Freeze this many already completed games")
    p.add_argument("--epochs", type=int, default=12)
    p.add_argument("--batch", type=int, default=1024)
    p.add_argument("--blend", type=float, default=.55)
    p.add_argument("--seed", type=int, default=42)
    args = p.parse_args()
    if args.epochs < 1 or args.batch < 1 or not 0 <= args.blend <= 1:
        p.error("Expected positive epochs and batch size, and blend in [0,1]")
    if any(value is not None and value < 1 for value in (args.expect_games, args.limit_games)):
        p.error("The expected or selected game count must be positive")
    args.out.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(2)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    roots, anchors, games = load_games(args.games, args.take, args.limit_games)
    if args.expect_games is not None:
        expected = set(range(args.expect_games))
        actual = {game["index"] for game in games}
        if actual != expected:
            raise ValueError(f"Expected {args.expect_games} planned games: {len(expected - actual)} missing, "
                             f"{len(actual - expected)} outside the plan")
    size = sum(value.nbytes for value in (*roots.values(), *anchors.values()))
    gpu_cache = device.type == "cuda" and size < .68 * torch.cuda.mem_get_info()[0]

    def place(array):
        tensor = torch.from_numpy(array)
        return tensor.to(device) if gpu_cache else tensor.pin_memory() if device.type == "cuda" else tensor

    root = {key: place(value) for key, value in roots.items()}
    anchor = {key: place(value) for key, value in anchors.items()}
    del roots, anchors
    profile = {key: {"games": sum(game["split"] == key for game in games),
                     "root": len(root[key]), "anchors": len(anchor[key])} for key in root}
    (args.out / "dataset.json").write_text(json.dumps(dict(profile=profile, games=games), indent=2) + "\n", "utf-8")
    say(args.log, f"Training {profile} on {device}; samples in {'GPU' if gpu_cache else 'host RAM'} ({size / 2**20:.1f} MiB).")
    for spec in args.init:
        name, path = spec.split("=", 1)
        fit(name, Path(path), root, anchor, args, device)


if __name__ == "__main__":
    main()
