"""Build the contact-conditioned joint-action search."""
import argparse
from build_candidate import HERE, replace_once
from pathlib import Path
from response_search import assemble as predict
from release_source import compact


def assemble(original, trace=False):
    source = predict(original, trace, True, .49, True)
    source = replace_once(source, "V A zbG=13;", "V A zbG=24;")
    marker = "aj iter cx,int forcedTeam=-1,int forcedIndex=0){"
    source = replace_once(source, marker, (HERE / "reply_matrix.inc").read_text(encoding="utf-8") + "\n" + marker)
    start = "for(int block=0;c8<zbe;++block){"
    source = replace_once(source, start, """
bool widened=mc.responseMatrix(Q,first,second,certain,t0+chrono::microseconds(long(bud*840)));
if(widened)fill_n(before,zbG,0);
""" + start)
    source = replace_once(source, "slot<(certain?15:11)?first:slot<17?second:third",
                          "slot<(certain?18:15)?first:slot<19?second:third")
    return source


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("opponent", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--trace", action="store_true")
    args = parser.parse_args()
    if args.opponent.resolve() == args.output.resolve():
        parser.error("Choose a separate output file")
    result = compact(assemble(args.opponent.read_bytes(), args.trace), False)
    args.output.write_bytes(result.encode())
    print("UTF-16 units",len(result.encode("utf-16-le"))//2)
