"""Replace the deployed tree search with policy-guided simultaneous lookahead."""
import argparse
import hashlib
from pathlib import Path

from build_candidate import once
from build_reply_risk import BASE, BASE_HASH


def build(rollouts=False):
    data = BASE.read_bytes()
    if hashlib.sha256(data).hexdigest() != BASE_HASH:
        raise ValueError("Expected the code of submission 41888853")
    prefix, tail = data.decode("utf8").split("static const char NN_WEIGHTS[]=", 1)
    weights, code = tail.split("\n", 1)
    for start, end in (("I 劳(殉 X", "欟 匉("), ("I r16(", "欟 匱("), ("I 劕(I&", "榟 儃 ")):
        code = code[:code.index(start)] + code[code.index(end):]
    family = "policy_rollouts.cpp" if rollouts else "simultaneous_search.cpp"
    search = Path(__file__).with_name(family).read_text(encoding="utf8")
    code = code[:code.index("欟 樀 櫁")] + search + "\n}\n" + code[code.index("int main()"):]
    start = code.index("剈 橏", code.index("int main()"))
    end = code.index("匱 歬", start)
    code = code[:start] + "static N root;剈=&root;} " + code[end:]
    code = once(code, "樀(n,m,e);", "decide(n,m,e);")
    code = code[:code.index("fflush(stdout);")] + "fflush(stdout);}}\n"
    src = prefix + "static const char NN_WEIGHTS[]=" + weights + "\n" + code
    if len(src.encode("utf-16-le")) // 2 > 100_000:
        raise ValueError("Source exceeds the CodinGame limit")
    return src.encode("utf8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--rollouts", action="store_true")
    args = p.parse_args()
    data = build(args.rollouts)
    with args.output.open("xb") as out:
        out.write(data)
    print(hashlib.sha256(data).hexdigest())
