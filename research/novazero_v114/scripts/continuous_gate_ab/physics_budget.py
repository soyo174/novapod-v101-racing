"""Reproduce the packed Gen7b candidate from ladder release 41943531."""
import argparse
import re
import subprocess
from hashlib import sha256

import clock_audit as audit
from v69_panel import BASE, REVISED, PACED, ANGLE, DEST

FEATURES = ("thrust", "seat", "pool", "stagnation", "prefix_cache")


def source(features):
    raw = BASE.read_bytes()
    assert sha256(raw).hexdigest() == audit.DIGEST
    s = raw.decode("utf8")
    def edit(a, b):
        nonlocal s
        s = audit.one(s, a, b)

    if "thrust" in features:
        # The full-input physics pathway uses std::cos/sin for thrust.
        edit("为 r)乸+=亜(п*r,乹+=些(п*r;", "为 r)乸+=乡 亜(п*r,乹+=乡 些(п*r;")
    if "seat" in features:
        # stdin puts the two friendly pods first. Collision ties are resolved in
        # absolute referee order, including the orientation of the bounce pair.
        edit("#include<immintrin.h>\n", "#include<immintrin.h>\nstatic int seat7;\n")
        edit("仮 主 i=3;i>0;i--){仮 主 j=i-1;j 亦;j--){乫(Β)",
             "仮 主 u7=3;u7>0;--u7){仮 主 w7=u7-1;w7 亦;--w7){主 i=u7^seat7,j=w7^seat7;乫(Β)")
        edit("为 n 仔){ը.ㄥ(丕)",
             "为 n 仔){主 dx7=დ[0][0]-დ[1][0],dy7=დ[0][1]-დ[1][1];seat7=dx7*dx7+dy7*dy7>4000000?2:0;ը.ㄥ(丕)")
    if "pool" in features:
        edit("ძ=Ⴙ*24", "ძ=Ⴙ*40")
    if "stagnation" in features:
        # Count duplicate trials, not low-scoring trials. Only the opening stops
        # early. The original finalist rerank and second MCTS phase still run.
        edit("亣!Ձ.empty()&&び&&乻<ふ)セ(丩()乣 Ձ.empty())丸;",
             "主 dry7=0;亣!Ձ.empty()&&び&&乻<ふ){乂 before7=ス.size();セ(丩());"
             "为 !х.α){dry7=ス.size()==before7?dry7+1:0;为 dry7>=512)break;}}为 Ձ.empty())丸;")
    if "prefix_cache" in features:
        # A column refers to a frozen opponent reply within one nomination.
        # Only cache nonterminal primary-root transitions. A shield hypothesis
        # or an out-of-range action takes the original complete simulation path.
        edit("int last7=-2;", "int last7=-2;G states7[256];bool valid7[256];")
        edit("copy_n(Փ.o,4,ვ.begin());丨();", "memset(valid7,0,sizeof valid7);copy_n(Փ.o,4,ვ.begin());丨();")
        edit("G Ղ=ぶ;F ぷ=1;仮 主 к ъ(Ղ,ぎ);",
             "主 key7=&ぶ==&х&&並.ы[0]<64?int(&丧-か)*64+並.ы[0]:-1;"
             "bool hit7=key7>=0&&valid7[key7];G Ղ=hit7?states7[key7]:ぶ;F ぷ=hit7?T.g:1;"
             "仮 主 t=hit7;t<4;++t){ぇ ぎ=t?ㄘ(Ղ):ვ;ぱ ъ(Ղ,ぎ);")
        edit("Ⴜ.η?-ぷ:ぷ;}Ղ=Ⴜ;ぷ*=T.g;", "Ⴜ.η?-ぷ:ぷ;}为 !t&&key7>=0)states7[key7]=Ⴜ,valid7[key7]=1;Ղ=Ⴜ;ぷ*=T.g;")
    if "pace" in features:
        # Sample this turn's tree rate, in completed iterations per millisecond.
        # 45 or fewer gives MPC 4%, 90 or more gives it 8%; openings stay at 8%.
        edit("丯.丫(*й,Щ,Ջ);", "为 n>1)Щ*=Κ(i/щ(1.,乻-о)/90.,.5,1.);丯.丫(*й,Щ,Ջ);")
    if "angle" in features:
        # For |d| < pi both original fmod operations are identities. The old
        # 2*d-d also turns negative zero into positive zero. Keep that detail.
        edit("丷 վ=仲 ㄩ-ㄨ,Ⴍ 互 仲 2*վ,Ⴍ)-վ",
             "丷 d=ㄩ-ㄨ;为 乘(d)<Ⴉ)丸 d+0.;丷 վ=仲 d,Ⴍ 互 仲 2*վ,Ⴍ)-վ")
    return s


LITERALS = re.compile(r"""((?:u8|u|U|L)?"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')""")
IDENTIFIERS = "played7 valid7 key7 initial7 states7 seat7 last7 hit7 dry7 before7 allow7 dx7 dy7 u7 w7 h7".split()
SHORT = {name:chr(0x5600+i) for i,name in enumerate(IDENTIFIERS)}


def rename(src, names):
    parts = LITERALS.split(src)
    code = " ".join(parts[::2])
    assert all(re.search(r"\b"+k+r"\b",code) for k in names)
    assert all(not re.search(r"\b"+v+r"\b",code) for v in names.values())
    regex = re.compile(r"\b(?:"+"|".join(names)+r")\b")
    for i in range(0,len(parts),2):
        parts[i] = regex.sub(lambda m:names[m[0]],parts[i])
    return "".join(parts)


def pack(src, compact=False):
    src = rename(src, SHORT)
    lines = src.split("\n")
    start = 1 + max(i for i, line in enumerate(lines) if line.startswith("#"))
    parts = LITERALS.split("\n".join(lines[start:]))
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"(?<=[()\[\]{},;]) +| +(?=[()\[\]{},;])", "", parts[i])
        if compact:
            names = {"static":"亊","return":"丸","auto":"乂","int":"主","const":"丹","bool":"乐","sizeof":"件"}
            parts[i] = re.sub(r"\b(?:"+"|".join(names)+r")\b",lambda m:names[m[0]],parts[i])
    return "\n".join([*lines[:start], "".join(parts)])


def tokens(src):
    parts = LITERALS.split(src)
    for i in range(0,len(parts),2):
        parts[i] = " ".join(re.findall(r"\w+|\S",parts[i],re.UNICODE))
    return parts


def release(mode="revised"):
    DEST.mkdir(exist_ok=True,parents=True)
    extra = {"revised":(), "paced":("pace",), "angle":("angle",)}[mode]
    unc = DEST / ("before_pack.cpp" if mode=="revised" else mode+"_before_pack.cpp")
    target = {"revised":REVISED,"paced":PACED,"angle":ANGLE}[mode]
    unc.write_text(source((*FEATURES,*extra)), encoding="utf8", newline="\n")
    data = pack(unc.read_text("utf8"), bool(extra))
    size = len(data.encode("utf-16-le")) // 2
    assert size <= 100000, size
    target.write_text(data, encoding="utf8", newline="\n")
    before, after = audit.expand(unc), audit.expand(target)
    assert tokens(before) == tokens(rename(after,{v:k for k,v in SHORT.items()})), "pack changed expanded C++"
    assert max(LITERALS.findall(audit.expand()), key=len) == max(LITERALS.findall(after), key=len)
    print("packed units", size, "sha256", sha256(target.read_bytes()).hexdigest(), flush=True)
    return before


def compile_probe(label, src):
    directory = DEST / "probes"
    directory.mkdir(exist_ok=True, parents=True)
    path = directory / (label+".cpp")
    path.write_text(src, encoding="utf8", newline="\n")
    p=subprocess.run([audit.GCC,"-std=gnu++17","-w","-DNDEBUG","-static-libgcc","-static-libstdc++",
        path,"-o",directory/(label+".exe")], env=audit.ENV, capture_output=True)
    if p.returncode:
        raise RuntimeError(p.stderr.decode("utf8","replace")[-2300:])


def instrument(src, has_cache):
    if not has_cache:
        return audit.instrument(src)
    anchor="G Ղ=ぶ;F ぷ=1;"
    actual="G Ղ=hit7?states7[key7]:ぶ;F ぷ=hit7?T.g:1;"
    tmp=audit.instrument(audit.one(src,actual,anchor))
    return audit.one(tmp,"++rolls;"+anchor,"++rolls;"+actual)


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("release","timed"))
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--paced",dest="mode",action="store_const",const="paced")
    group.add_argument("--angle",dest="mode",action="store_const",const="angle")
    parser.set_defaults(mode="revised")
    args=parser.parse_args()
    if args.action=="release":
        release(args.mode)
    else:
        original=audit.expand(DEST/("before_pack.cpp" if args.mode=="revised" else args.mode+"_before_pack.cpp"))
        target={"revised":REVISED,"paced":PACED,"angle":ANGLE}[args.mode]
        assert tokens(original)==tokens(rename(audit.expand(target),{v:k for k,v in SHORT.items()}))
        compile_probe(args.mode+"_timed",instrument(original,True))
