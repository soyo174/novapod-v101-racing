"""Share emergency search time across its three existing opponent scenarios."""
import argparse
import hashlib
from pathlib import Path

from build_candidate import once
from build_reply_risk import BASE, BASE_HASH


def build():
    data = BASE.read_bytes()
    if hashlib.sha256(data).hexdigest() != BASE_HASH:
        raise ValueError("Expected submission 41888853")
    prefix, code = data.decode("utf8").split("static const char NN_WEIGHTS[]=", 1)
    weights, code = code.split("\n", 1)
    if "災" in code or "災" in prefix:
        raise ValueError("Rescue clock identifier already exists")
    code = once(code, "D 匝=毐+4.5;", "D 災=毐,匝;")
    # Cumulative deadlines let a later scenario reclaim unused time from an earlier one.
    code = once(code, "槌<(3)櫭 椎!刦 欳 券=2", "槌<3 櫭{刦=0;匝=災+1.5*(s+1);I 券=2")
    # This source always runs a wall-clock budget. Remove its constant-false legacy arm.
    code = once(code, "刦|=0?剠>=900:毐>=匝", "刦|=毐>=匝")
    source = prefix + "static const char NN_WEIGHTS[]=" + weights + "\n" + code
    if len(source.encode("utf-16-le")) // 2 > 100_000:
        raise ValueError("Candidate exceeds the CodinGame submission limit")
    return source.encode("utf8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    data = build()
    with p.parse_args().output.open("xb") as f:
        f.write(data)
    print(hashlib.sha256(data).hexdigest())
