"""Create the fixed V90 development and unseen paired race panels."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random


def family(seed):
    # First java.util.Random.nextInt(13) in local/referee/referee.go.
    state = (seed ^ 0x5DEECE66D) & ((1 << 48) - 1)
    while True:
        state = (state * 0x5DEECE66D + 11) & ((1 << 48) - 1)
        bits = state >> 17
        if bits - bits % 13 + 12 < 1 << 31:
            return bits % 13


def draw(rng, counts, used):
    rows = []
    while any(counts.values()):
        seed = rng.randrange(1, 2**31)
        group = family(seed)
        if seed not in used and counts[group]:
            rows.append({"seed": seed, "family": group})
            used.add(seed)
            counts[group] -= 1
    return rows


def main():
    rng = random.Random(0x90122026)
    used = set()
    # Three whole geometries are withheld from our development runs.
    unseen = [3, 7, 10]
    dev_groups = [g for g in range(13) if g not in unseen]
    dev = []
    for _ in range(4):
        dev.extend(draw(rng, Counter({g: 1 for g in dev_groups}), used))
    hold = draw(rng, Counter({g: 8 if g < 9 else 7 for g in range(13)}), used)
    assert len(hold) == 100 and len(used) == 140
    panel = dict(target_source_sha256="48624a21c0f1f66591382231a6e7f1ca9be902b46ade68cc93cc6c6432c34169",
                 seats=[0, 1], turn_ms=75, first_ms=1000, withheld_families=unseen,
                 gate={"games": 200, "race_wins": 160, "minimum_race_wins_each_seat": 75,
                       "max_candidate_program_faults": 0,
                       "scoring": "A draw is not a win. A checkpoint-clock win is a race win. An opponent program forfeit is not a race win."},
                 independent_test_policy="Freeze one candidate binary and source before opening holdout. A failed test retires the panel for tuning.",
                 development=dev, holdout=hold)
    encoded = (json.dumps(panel, indent=2) + "\n").encode()
    path = Path(__file__).with_name("panel.json")
    if path.exists() and path.read_bytes() != encoded:
        raise RuntimeError("Existing panel differs from frozen specification")
    path.write_bytes(encoded)
    print(sha256(encoded).hexdigest())


if __name__ == "__main__":
    main()
