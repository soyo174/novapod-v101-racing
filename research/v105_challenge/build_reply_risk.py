"""Generate a two-reply risk-sensitive widening experiment from submission 41888853."""
import argparse
import hashlib
from pathlib import Path

from build_candidate import ROOT, once


BASE = ROOT / "experiments/novapod_v105_1_time_candidate.cpp"
BASE_HASH = "e1426e9334f269832d49500f18adb9ede30b85d506941cbe2602c43b2116115e"


def build():
    data = BASE.read_bytes()
    if hashlib.sha256(data).hexdigest() != BASE_HASH:
        raise ValueError("Expected the exact code of ladder submission 41888853")
    source = data.decode("utf-8")
    # Compare the action being replaced and every proposed action by the same rule.
    # Give the worse of the two simulated replies 60% weight, regardless of visit order.
    for first in ("v0", "殊 冑"):
        source = once(source, f"0.72f*{first}+0.28f*v1",
                      f".4f*({first}+v1)+.2f*min({first},v1)")
    if len(source.encode("utf-16-le")) // 2 > 100_000:
        raise ValueError("Candidate exceeds the CodinGame submission limit")
    return source.encode("utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    data = build()
    with parser.parse_args().output.open("xb") as out:
        out.write(data)
    print(hashlib.sha256(data).hexdigest())
