"""Replace the earlier non-tree lookahead with an evolutionary trajectory planner."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent / "v105_challenge"))
from build_candidate import once
from build_simultaneous_search import build as old_lookahead

def build(eta=False):
    base = old_lookahead().decode("utf8")
    start = base.index("F 劲(N&X,I d)")
    base = base[:start]+base[base.index("欟 匱(",start):]
    start = base.index("I 勥(){",base.index("欟 匱("))
    end = base.index("int main()沒",start)
    planner=(HERE/"rhea.cpp").read_text("utf8")
    if eta:
        head="float score(const Plan& plan) {"
        planner=once(planner,head,(HERE/"rhea_eta.cpp").read_text("utf8")+"\n"+head)
        planner=once(planner,"for (int scenario=0; scenario<2; ++scenario) {",
                     "for (int scenario=0; scenario<2; ++scenario) {\n        int crossedAt=0;")
        planner=once(planner,"game.匮(moves);\n        }",
                     "game.匮(moves);\n            if(!crossedAt && teamProgress(game)>initialProgress) crossedAt=t+1;\n        }")
        planner=once(planner,"NET.劻(features,nullptr,&values[scenario]);",
                     "NET.劻(features,nullptr,&values[scenario]);\n            values[scenario]=withGateTime(values[scenario],game,crossedAt);")
        planner=once(planner,"advice(分,rootPolicy);","initialProgress=teamProgress(分);\n    initialGateTurns=remainingGateTurns(分);\n    advice(分,rootPolicy);")
    base = base[:start]+planner+"\n}\n"+base[end:]
    base = once(base,"static N root;剈=&root;","")
    base = once(base,"M m 椡,e 椡;if((n==1?EB1:刓)>0)灺=1e9;decide(n,m,e);if(毐<灺)匉(分,m,e,儛);",
                "M m[2];decide(n,m);")
    return base

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--eta",action="store_true",help="Include time to the next team-leading checkpoint")
    args=parser.parse_args()
    code=build(args.eta)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_bytes(code.encode())
    print(len(code.encode("utf-16-le"))//2,sha256(code.encode()).hexdigest())
