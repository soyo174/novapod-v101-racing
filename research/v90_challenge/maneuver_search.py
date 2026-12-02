"""Assemble an asymmetric, continuous-control four-pod MCTS candidate."""
import argparse
from pathlib import Path
from hashlib import sha256
from build_candidate import HERE, TARGET, replace_once


def assemble(original, trace=False):
    if sha256(original).hexdigest() != TARGET:
        raise ValueError("Opponent hash mismatch")
    source = original.decode("utf-8").replace("\r\n", "\n")
    source = replace_once(source, "V A zbG=13;", "V A zbG=30;")
    # The original policy always has eight logits per pod and never indexes
    # those logits with an extended action ID.
    marker = "aW zaF{"
    rich = (HERE / "rich_moves.inc").read_text(encoding="utf-8")
    source = replace_once(source, marker, rich + "\n" + marker + "\nconst Track* layout=nullptr;")
    source = replace_once(source, "net=m;", "net=m;layout=&Q;")
    section = source.index("Y zaz zaU ")
    end = source.index("Y A zaP", section)
    source = source[:section] + source[section:end].replace("zaK(", "maneuver(*layout,") + source[end:]
    extra = (HERE / "expand_moves.inc").read_text(encoding="utf-8")
    source = replace_once(source, "F invT=1.0f/", extra + "\nF invT=1.0f/")
    source = replace_once(source, "E(q>=inj&&dN<0.02f)dN=0.02f;",
                          "if(q>=inj)pr[q]=max(pr[q],q<ordinaryCount?0.02f:0.008f);")
    begin = source.index("E(cw.aJ==0){")
    end = source.index("cw.step(Q,all);", begin)
    new = source[begin:end].replace("E(cw.aJ==0){",
                                    "if(!cw.tick || a0.ix[0]>=8 || a0.ix[1]>=8){").replace("zaK(", "maneuver(Q,")
    source = source[:begin] + new + source[end:]
    if trace:
        source = replace_once(source, "K.zar=Z;", """
auto choices=mc.zbU(0,0); int selected=0;
for(int q=1;q<mc.pl[0].k[0];++q)if(choices[q].N>choices[selected].N)selected=q;
cerr<<"maneuver "<<w.tick<<" "<<int(choices[selected].ix[0])<<" "<<int(choices[selected].ix[1])
    <<" "<<mc.pl[0].N<<" "<<int(mc.pl[0].k[0])<<"\\n";
K.zar=Z;""")
    return source


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("opponent", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--trace", action="store_true")
    args = parser.parse_args()
    if args.opponent.resolve() == args.output.resolve():
        parser.error("Choose a separate candidate output")
    result = assemble(args.opponent.read_bytes(), args.trace)
    args.output.write_bytes(result.encode())
    print("UTF-16 units", len(result.encode("utf-16-le")) // 2)
