"""Continue local sampling and train once 6,000 finished local and cloud games are staged."""
import argparse
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import zipfile

import numpy as np

from route1_collect import DEFAULT, HERE, ROOT, SEED_FILES, log, plans


FIRST_ROUND_GAMES = 6000
CLOUD_START, CLOUD_END = 4800, 11200
LOCAL_END = 13600
GAME_NAME = re.compile(r"([0-9]{5})-(train|valid)\.npz")


def stage_archive(archive_path, directory, seeds_by_index):
    staged = 0
    with zipfile.ZipFile(archive_path) as archive:
        for member in archive.infolist():
            match = GAME_NAME.fullmatch(member.filename)
            if match is None:
                raise ValueError(f"Unexpected archive member {member.filename!r}")
            index = int(match[1])
            split = "valid" if index % 15 == 0 else "train"
            if not CLOUD_START <= index < CLOUD_END or match[2] != split:
                raise ValueError(f"Unexpected cloud index or split: {member.filename}")
            dest = directory / member.filename
            if dest.exists():
                continue
            payload = archive.read(member)
            with np.load(BytesIO(payload), allow_pickle=False) as game:
                if int(game["seed"]) != seeds_by_index[index]:
                    raise ValueError(f"Wrong seed in {member.filename}")
            partial = dest.with_suffix(".incoming")
            partial.write_bytes(payload)
            partial.replace(dest)
            staged += 1
    return staged


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v65", type=Path, required=True)
    args = parser.parse_args()
    v65 = args.v65.resolve(strict=True)
    incoming = DEFAULT / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    data = DEFAULT / "games"
    data.mkdir(exist_ok=True)
    excluded = set()
    for filename in SEED_FILES:
        excluded.update(json.loads((ROOT / "research/v105_pipeline" / filename).read_bytes())["seeds"])
    seeds_by_index = plans(LOCAL_END, excluded)
    python = [sys.executable, "-X", "utf8", "-u"]
    collect = [*python, str(HERE / "route1_collect.py"), "--games", str(LOCAL_END),
               "--exclude-range", str(CLOUD_START), str(CLOUD_END), "--jobs", "6", "--parallel-seats"]
    train = [*python, str(ROOT / "research/v105_pipeline/train_route1.py"), "--games", str(data),
             "--limit-games", str(FIRST_ROUND_GAMES), "--epochs", "12", "--blend", ".35",
             "--out", str(DEFAULT / "full-6000"), "--log", str(DEFAULT / "run.log"), "--init",
             f"v110={ROOT / 'versions/novapod_v110_12000.cpp'}", f"v65-expanded={v65}"]
    processed = {}
    log(f"First round: start both warm starts at {FIRST_ROUND_GAMES} staged games. Cloud ZIPs: {incoming}", DEFAULT)
    with subprocess.Popen(collect, cwd=ROOT) as sampler:
        while True:
            for archive in sorted(incoming.glob("games-*.zip")):
                info = archive.stat()
                stamp = (info.st_size, info.st_mtime_ns)
                if processed.get(archive) == stamp:
                    continue
                try:
                    added = stage_archive(archive, data, seeds_by_index)
                except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
                    log(f"Cloud archive {archive.name}: {error}", DEFAULT)
                else:
                    log(f"Cloud archive {archive.name}: {added} new games staged.", DEFAULT)
                processed[archive] = stamp
            staged = sum(1 for path in data.glob("*.npz") if GAME_NAME.fullmatch(path.name))
            if staged >= FIRST_ROUND_GAMES:
                break
            if sampler.poll() is not None:
                raise RuntimeError(f"Local sampler stopped before training with {staged} staged games")
            time.sleep(3)
        log(f"Training threshold reached with {staged} available games. Freezing {FIRST_ROUND_GAMES} for this round.", DEFAULT)
        training = subprocess.run(train, cwd=ROOT)
        log(f"First round training exited with code {training.returncode}.", DEFAULT)
        sampler_status = sampler.wait()
    return training.returncode or sampler_status


if __name__ == "__main__":
    sys.exit(main())
