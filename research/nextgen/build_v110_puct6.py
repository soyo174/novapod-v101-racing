"""Rebuild the timed V110 trial with one-sixth PUCT exploration after the opening."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "versions/novapod_v110_route1_950_70.cpp"
REFERENCE = ROOT / "experiments/novapod_v105_1_time_candidate.cpp"
BASE_SHA = "d259862510082fff663965a14366eaa764b2da9066a52116568127049fbd5a63"
REFERENCE_SHA = "e1426e9334f269832d49500f18adb9ede30b85d506941cbe2602c43b2116115e"
MODEL_SHA = "d9761ad8eb73d612dc63d2cf5b5d469b1fb64d51ee6c1f39346f1bb9f7cf466e"
WEIGHTS = re.compile(r'NN_WEIGHTS\s*\[\s*\]\s*=\s*"([^"\r\n]+)"')


def read_verified(path, expected):
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"Archived source changed: {path}")
    return data.decode("utf8")


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"Unexpected source anchor: {old!r}")
    return source.replace(old, new)


def build():
    source = read_verified(BASE, BASE_SHA)
    reference = read_verified(REFERENCE, REFERENCE_SHA)
    model, = WEIGHTS.findall(reference)
    if sha256(model.encode("utf8")).hexdigest() != MODEL_SHA:
        raise ValueError("Expected the frozen V105.1 model")
    old_model, = WEIGHTS.findall(source)
    source = replace_once(source, old_model, model)
    source = replace_once(source, "static 椆 乏;", "static 椆 乏;static float explorationScale;")
    source = replace_once(source, "欟 樀 櫁 卄,M 全 椡,M 冥 椡){",
                          "欟 樀 櫁 卄,M 全 椡,M 冥 椡){explorationScale=卄==1?1.f:1.f/6.f;")
    source = replace_once(source, "F q=(d?T 椳:T 椱)*伐(X 榜 汫",
                          "F q=(d?T.y:T.x)*伐(X.n)*explorationScale;I")
    # Keep eight extra milliseconds for output and scheduling on ordinary turns.
    # The opening keeps the original 947 ms search deadline.
    source = replace_once(
        source, "楐 乯(){椌 勤()>=灺-3.;}",
        "static double searchDeadline(){return 灺-(灺>100.?3.:11.);}"
        "楐 乯(){return 勤()>=searchDeadline();}",
    )
    source = replace_once(source, "乏*勤()/(灺-3.)", "乏*勤()/searchDeadline()")
    # A rescue started late after state reconstruction shares the turn deadline.
    source = replace_once(source, "D 匝=毐+4.5;", "D 匝=min(毐+4.5,searchDeadline()-1.);")
    source = replace_once(source, "毐>=灺-3)break;", "毐>=searchDeadline()+1.)break;")
    # Preserve the visit-based action if the clock has already entered the
    # output reserve before building the final root matrix.
    source = replace_once(source, "勷=o;椎 Z 檆", "勷=o;if(毐>=searchDeadline()+1.)return b;椎 Z 檆")
    # Growing the contiguous arena can copy hundreds of megabytes. Start the
    # copy only when its byte-size estimate fits before the output reserve.
    source = replace_once(
        source, "楐 亾(){size_t",
        "static double searchDeadline();楐 亾(){if(毐+1.+sizeof(N)*double(刃)/8e6>=searchDeadline())return false;size_t",
    )
    if len(source.encode("utf-16-le")) // 2 > 100000:
        raise ValueError("The source exceeds the CodinGame editor limit")
    return source.encode("utf8")


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    content = build()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(content)
    print(sha256(content).hexdigest(), flush=True)


if __name__ == "__main__":
    main()
