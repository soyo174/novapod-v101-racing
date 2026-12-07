"""Rebuild the local V114.1 fix with the exact network shipped in submission 41935363."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from pack_v114 import minify_cpp, utf16_len

ROOT = Path(__file__).resolve().parents[3]
SOURCE = Path(__file__).resolve().parents[1] / "src/novapod_v114_raw.cpp"
BASE = ROOT / "versions/novapod_v114_submit.cpp"
PAYLOAD_SHA256 = "426c16b2f87736a5d2e53dadf8f363c7dca3a204fb6d2b09cb1474c6839e9c2c"
WEIGHTS = re.compile(r'"([^"\r\n]{10000,})"')
STANDARD_HEADERS = (
    "algorithm", "chrono", "cmath", "cstdint", "cstdio", "cstdlib", "cstring", "new",
)


def build(output):
    payload = WEIGHTS.search(BASE.read_text(encoding="utf-8"))[1]
    if sha256(payload.encode("utf-8")).hexdigest() != PAYLOAD_SHA256:
        raise ValueError("The archived V114.1 network does not match submission 41935363")
    with TemporaryDirectory(prefix="novapod-v1141-") as scratch:
        files = Path(scratch)
        weights = files / "weights.txt"
        weights.write_text(payload, encoding="utf-8")
        intermediate = files / "packed.cpp"
        minify_cpp(SOURCE, intermediate, max_macros=900, prod_mode=True, weights_override=weights)
        code = intermediate.read_text(encoding="utf-8")
    for header in STANDARD_HEADERS:
        code = code.replace(f"#include <{header}>\n", "", 1)
    code = code.replace("#include <immintrin.h>\n",
                        "#include <bits/stdc++.h>\n#include <immintrin.h>\n", 1)
    units = utf16_len(code)
    if units > 100_000:
        raise ValueError(f"CodinGame payload is too large at {units} UTF-16 code units")
    data = code.encode("utf-8")
    output.write_bytes(data)
    print(f"{units} UTF-16 code units, SHA-256 {sha256(data).hexdigest()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    build(parser.parse_args().out)
