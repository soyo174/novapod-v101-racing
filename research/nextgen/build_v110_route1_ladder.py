"""Build the Route 1 V110 ladder source with timed search on every turn."""

import argparse
from hashlib import sha256
from pathlib import Path
import re

from build_v110_pace import build as previous_ladder, once


WEIGHTS = Path(__file__).parent / "route1_round1" / "v110" / "weights.txt"


def build(trace=False):
    code = previous_ladder(visits=12000, opening=126000, ladder=True, trace=trace)
    payload = WEIGHTS.read_bytes().decode("utf8")
    literal = list(re.finditer(r'NN_WEIGHTS\s*\[\s*\]\s*=\s*"([^"\r\n]*)"', code))
    if len(literal) != 1 or not payload.startswith("~") or any(c in payload for c in '\"\\\r\n'):
        raise ValueError("Expected one V110 weight literal and a valid Route 1 export")
    start, end = literal[0].span(1)
    code = code[:start] + payload + code[end:]

    code = once(code, "灺=n==1?925:69;", "灺=n==1?950:70;")
    code = once(code, "if(experimentalVisits>=visitCap||searchTimeUp())return 0;",
                "if(searchTimeUp())return 0;")
    code = once(code, "while(experimentalVisits<visitCap){",
                "while(!searchTimeUp()){if(剜>刃-4&&!growSearchNodes())break;")
    # Allocate more of the same starting node storage to the opening search.
    # The spare arena only needs room for the retained subtree and later turns.
    code = once(code, "刯=49,刃=156224,刭=", "刯=49,刭=")
    code = once(code, "N*剈,*剅;", "N*剈,*剅;I 刃=245760,spareSearchNodes=66688;")
    code = once(code, "剅 橏 剅)橚 刃)*", "剅 橏 剅)橚 spareSearchNodes)*")
    code = once(code, "swap(剈,剅);", "swap(剈,剅);swap(刃,spareSearchNodes);")
    # Only move the underlying storage between search batches, where no node
    # references are held. If allocation fails, the current choice is usable.
    code = once(code, "bool searchTimeUp(){", """bool growSearchNodes(){
    size_t capacity=size_t(刃)+刃/2;
    if(capacity>INT32_MAX||capacity>SIZE_MAX/sizeof(N))return false;
    N* nodes=static_cast<N*>(realloc(剈,capacity*sizeof(N)));
    if(!nodes)return false;
    剈=nodes;刃=int(capacity);
    return true;
}
bool searchTimeUp(){""")
    code = once(code, "visitCap=n==1?126000:12000;", "")
    # Give the opening matrix and root review the same fractions of the available time.
    code = once(code,
                "double workMilliseconds(){return searchTimeUp()?phaseBudget:phaseBudget*experimentalVisits/visitCap;}",
                "double workMilliseconds(){return min(phaseBudget,phaseBudget*勤()/(灺-3.));}")
    counter = "static int experimentalVisits;" if trace else ""
    code = once(code, "static int experimentalVisits,visitCap;", counter)
    if not trace:
        code = once(code, "experimentalVisits=0;", "")
        code = once(code, "++experimentalVisits;", "")
    else:
        code = once(code, '%.4f\\n",n,experimentalVisits,勤()',
                    '%.4f %d %d %d\\n",n,experimentalVisits,勤(),剜,刃,到')
    return code


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--trace", action="store_true")
    args = parser.parse_args()
    source = build(trace=args.trace).encode("utf8")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(source)
    print(sha256(source).hexdigest())
