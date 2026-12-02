"""Assemble a standalone challenger, preserving the opponent source verbatim on disk."""
import argparse
from hashlib import sha256
from pathlib import Path

TARGET = "48624a21c0f1f66591382231a6e7f1ca9be902b46ade68cc93cc6c6432c34169"
HERE = Path(__file__).resolve().parent


def replace_once(source, before, after):
    if source.count(before) != 1:
        raise ValueError("Unexpected source at " + before[:70])
    return source.replace(before, after, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("opponent", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--opening-only", action="store_true")
    args = parser.parse_args()
    original = args.opponent.read_bytes()
    if sha256(original).hexdigest() != TARGET:
        raise ValueError("V90 opponent fingerprint differs from the frozen source")
    if args.output.resolve() == args.opponent.resolve():
        raise ValueError("Use a separate candidate output")
    source = original.decode("utf-8").replace("\r\n", "\n")
    code = (HERE / "response.inc").read_text(encoding="utf-8")
    marker = "} \n\n#ifndef NOVAPOD_NN_LIB"
    source = replace_once(source, marker, code + "\n" + marker)
    trigger = "!w.tick" if args.opening_only else "routeTurn(w)"
    source = replace_once(source, "zay zbO dI 2500);",
                          "zay routeDeadline=zbe;\nbool examine=" + trigger + ";\n"
                          "if(examine)zbe=t0+chrono::microseconds(w.tick?36000:240000);\n"
                          "zay zbO dI 2500);")
    source = replace_once(source, "K.zar=Z;", "if(examine)Z=chooseRoute(Q,w,net,mc,Z,routeDeadline);\nK.zar=Z;")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(source.encode("utf-8"))
    print(args.output, "UTF-16 units", len(source.encode("utf-16-le")) // 2)


if __name__ == "__main__":
    main()
