"""Materialize the exact game set recorded by the Route 1 trainer."""

import argparse
import json
import os
from pathlib import Path
import shutil


def snapshot_names(dataset):
    games = json.loads(dataset.read_bytes())["games"]
    names = []
    indices = set()
    for game in games:
        index, split = game["index"], game["split"]
        if type(index) is not int or index < 0 or index in indices or split not in ("train", "valid"):
            raise ValueError(f"Invalid or repeated game in {dataset}: {game}")
        indices.add(index)
        names.append(f"{index:05d}-{split}.npz")
    if not names:
        raise ValueError(f"Empty snapshot: {dataset}")
    return names


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--games", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    sources = [args.games / name for name in snapshot_names(args.dataset)]
    missing = [source.name for source in sources if not source.is_file()]
    if missing:
        parser.error(f"{len(missing)} games missing, first: {missing[0]}")

    args.out.mkdir(parents=True)
    copies = 0
    for source in sources:
        target = args.out / source.name
        try:
            os.link(source, target)
        except OSError:
            with source.open("rb") as original, target.open("xb") as copy:
                shutil.copyfileobj(original, copy)
            copies += 1
    print(f"Restored {len(sources)} games to {args.out} ({copies} copied).")


if __name__ == "__main__":
    main()
