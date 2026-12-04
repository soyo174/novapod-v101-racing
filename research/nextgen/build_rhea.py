"""Replace the earlier non-tree lookahead with an evolutionary trajectory planner."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent / "v105_challenge"))
from build_candidate import once
from build_simultaneous_search import build as old_lookahead

def build():
    base = old_lookahead().decode("utf8")
    start = base.index("F 劲(N&X,I d)")
    base = base[:start]+base[base.index("欟 匱(",start):]
    start = base.index("I 勥(){",base.index("欟 匱("))
    end = base.index("int main()沒",start)
    base = base[:start]+(HERE/"rhea.cpp").read_text("utf8")+"\n}\n"+base[end:]
    base = once(base,"static N root;剈=&root;","")
    base = once(base,"M m 椡,e 椡;if((n==1?EB1:刓)>0)灺=1e9;decide(n,m,e);if(毐<灺)匉(分,m,e,儛);",
                "M m[2];decide(n,m);")
    return base

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    code=build()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_bytes(code.encode())
    print(len(code.encode("utf-16-le"))//2,sha256(code.encode()).hexdigest())
