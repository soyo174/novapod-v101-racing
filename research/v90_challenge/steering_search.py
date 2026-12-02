"""Use state-dependent steering in both the game-tree physics and the commands played."""
import argparse
from hashlib import sha256
from pathlib import Path
from build_candidate import HERE, TARGET, replace_once
from release_source import compact


def assemble(original, side=0, degrees=6):
    if sha256(original).hexdigest() != TARGET:
        raise ValueError("Frozen opponent hash differs")
    source = original.decode("utf-8").replace("\r\n", "\n")
    steering = (HERE / "steering.inc").read_text().replace("TRIM_DEGREES", f"{degrees}.0")
    source = replace_once(source, "aL zbP cx,H U8 acts[4]){", steering + "\naL zbP cx,H U8 acts[4]){")
    adjust = f"""int offsets[4]{{}};
for(int id={2*side};id<{2*side+2};++id){{
    if(DEG_D[acts[id]]==0){{
        int heading=int(pods[id].angle*INV_RAD+360.5)%360;
        offsets[id]=trim(Q,id,heading);
    }}
}}
"""
    source = replace_once(source, "aw V D INV_RAD=180.0/PI;", "aw V D INV_RAD=180.0/PI;\n" + adjust)
    source = replace_once(source, "deg+=DEG_D[a];", "deg+=DEG_D[a]+offsets[i];")
    source = replace_once(source, "Y Cmd zaK(dB w,A pi,A a){", "Y Cmd zaK(const Track& track,dB w,A pi,A a){")
    source = replace_once(source, "A deg=(zad(p)+DEG_D[a]+360)%360;",
                          f"A deg=zad(p); int fine=(pi/2=={side} && DEG_D[a]==0)?w.trim(track,pi,deg):0;\n"
                          "deg=(deg+DEG_D[a]+fine+360)%360;")
    source = replace_once(source, "aW zaF{", "aW zaF{\nconst Track* layout=nullptr;")
    source = replace_once(source, "net=m;", "net=m;layout=&Q;")
    source = source.replace("zaK(ws[", "zaK(*layout,ws[").replace("zaK(cw,", "zaK(Q,cw,")
    return source


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("opponent", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--degrees", type=int, default=6)
    args = parser.parse_args()
    if args.opponent.resolve() == args.output.resolve() or args.degrees not in range(1, 16):
        parser.error("Choose distinct files and a trim of 1–15 degrees")
    result = compact(assemble(args.opponent.read_bytes(), degrees=args.degrees))
    args.output.write_bytes(result.encode())
    print("UTF-16 units",len(result.encode("utf-16-le"))//2)
