"""Extend V110's four-view evaluation to the first layer of the search tree."""
import argparse
from hashlib import sha256
from pathlib import Path

from build_v110_pace import build as v110, once


def sym_d1(code):
    evaluation = "F 劲(N&X,I d)"
    branch = "I o 榎 氶 d){"
    start = code.index(branch, code.index(evaluation))
    end = code.index("}檫 d&1)", start)
    four_views = code[start + len(branch):end]
    four_views = once(four_views, "櫜 l 楶 檧(l 楢", "fill_n(l,98,0.f);fill_n(lo,49,0.f);")
    four_views = once(four_views, "櫓=s*.25f", "F value=s*.25f")
    helper = ("F fourViewValue(const G& g,int* o,F* l,F* lo){\n"
              "    alignas(64) F f[剁];\n"
              f"    {four_views}\n"
              "    return value;\n}\n")
    code = code[:start] + "I o[4];if(d<=1){X.v=fourViewValue(g,o,l,lo);" + code[end:]
    code = once(code, evaluation, helper + evaluation)
    code = once(code, "}檫!(d&1))剽(X,d,l,l+49);檫 d 欰)剽(X 歟 l+49,l 檎",
                "}else if(d==1)剽(X,d,l,lo);else if(!(d&1))剽(X,d,l,l+49);return ")

    # Keep both teams' main policy heads when the first layer widens.
    code = once(code, """    }else{
        alignas(64) float features[剁],logits[98];
        int view=depth==1;
        卻(node.g,view,features);
        NET.劻(features,logits,nullptr);
        剽(priors,depth,logits+49*view,logits+49*(1-view),widths[tier]);
    }""", """    }else if(depth==1){
        F own[98],rival[49];
        fourViewValue(node.g,nullptr,own,rival);
        剽(priors,depth,own,rival,widths[tier]);
    }else{
        alignas(64) float features[剁],logits[98];
        卻(node.g,0,features);
        NET.劻(features,logits,nullptr);
        剽(priors,depth,logits,logits+49,widths[tier]);
    }""")

    # A pending node inherited from deeper in the old tree can reach depth one.
    # Complete it here with four views before applying the deeper-node correction.
    return once(code, "椎!X 檿){槥 殮[剁];F l[98];卻(X.g,0,f);",
                "if(!X.k[0]&&d==1)劲(X,d);else 椎!X 檿){槥 殮[剁];F l[98];卻(X.g,0,f);")


def build(visits=None, opening=126000, ladder=False, trace=False):
    return sym_d1(v110(visits, opening, ladder=ladder, trace=trace))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--visits", type=int, default=12000)
    parser.add_argument("--opening", type=int, default=126000)
    parser.add_argument("--ladder", action="store_true")
    args = parser.parse_args()
    code = build(args.visits, args.opening, ladder=args.ladder).encode("utf-8")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(code)
    print(sha256(code).hexdigest())
