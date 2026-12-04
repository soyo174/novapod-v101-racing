"""Archive the full Route 1 training corpus in four independently extractable ZIP files."""

import argparse
from hashlib import file_digest
import json
from pathlib import Path
import re
from zipfile import ZIP_STORED, ZipFile

from restore_snapshot import snapshot_names


ARCHIVE_PATH = Path("bin/nextgen/route1/games")
GAME_NAME = re.compile(r"[0-9]{5}-(train|valid)\.npz")
PARTS = 4
RELEASE_SIZE_LIMIT = 2 * 1024**3


def sha256(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def package(paths, final):
    members = [(path, (ARCHIVE_PATH / path.name).as_posix()) for path in paths]
    partial = final.with_suffix(".part")
    try:
        with ZipFile(partial, "x", compression=ZIP_STORED) as output:
            for source, name in members:
                output.write(source, name)
        if partial.stat().st_size >= RELEASE_SIZE_LIMIT:
            raise ValueError(f"Archive exceeds the GitHub Release asset limit: {final.name}")
        with ZipFile(partial) as archive:
            if archive.namelist() != [name for _, name in members] or archive.testzip() is not None:
                raise ValueError(f"Archive verification failed: {final.name}")
        digest = sha256(partial)
        partial.replace(final)
    finally:
        partial.unlink(missing_ok=True)
    return dict(file=final.name, games=len(paths), bytes=final.stat().st_size, sha256=digest,
                first=paths[0].name, last=paths[-1].name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    games = sorted(args.games.glob("*.npz"))
    if len(games) != 10029 or any(not GAME_NAME.fullmatch(game.name) for game in games):
        raise ValueError("Expected the complete first-round corpus of 10,029 named games")
    names = snapshot_names(args.dataset)
    if len(names) != 6000 or not set(names).issubset(game.name for game in games):
        raise ValueError("The corpus does not include the exact 6,000-game training snapshot")

    args.out.mkdir(parents=True)
    assets = []
    for part in range(PARTS):
        start = len(games) * part // PARTS
        stop = len(games) * (part + 1) // PARTS
        final = args.out / f"route1-games-{part + 1:02d}-of-{PARTS:02d}.zip"
        asset = package(games[start:stop], final)
        assets.append(asset)
        print(f"Verified {final.name}: {asset['games']} games ({asset['bytes']:,} bytes)", flush=True)
    manifest = dict(total_games=len(games), frozen_games=len(names),
                    dataset_sha256=sha256(args.dataset), assets=assets)
    (args.out / "route1-data-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", "utf-8")


if __name__ == "__main__":
    main()
