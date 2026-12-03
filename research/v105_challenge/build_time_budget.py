"""Build the adaptive-time candidate from the exact deployed V105.1 source."""
import argparse
import hashlib
import re
from pathlib import Path

from build_candidate import ROOT, once


BASELINE = ROOT / "versions/novapod_v105_1.cpp"
BASE_SHA256 = "b8bec45f272ac8dbc9a21446a65082e029b3a6ca8d971f50b5e6e650ef308e24"


def build():
    source = BASELINE.read_text(encoding="utf8")
    if hashlib.sha256(source.encode()).hexdigest() != BASE_SHA256:
        raise ValueError("The baseline must match ladder submission 41887535.")
    # Only four unused legacy weight metadata directives and the unused placeholder
    # are removed. Keep the actual weight literal outside all substitutions.
    prefix, tail = source.split("static const char NN_WEIGHTS[]=", 1)
    weight, code = tail.split("\n", 1)
    prefix = re.sub(r"^#define NN_WEIGHTS_(N_CHARS|HASH_CHARS|HASH_W|TAG) .*\n", "", prefix, flags=re.M)
    prefix = once(prefix, '榑 植 char*WEIGHT_BLOB_PLACEHOLDER="__WEIGHTS__";;', '')

    # Global wall-clock cutoffs are available to final selection and output polishing.
    # The names below refer to identifiers in the original packed submission.
    code = once(code, "F 刳;D 刓", "F 刳;D cut=1e9,goalMs,巅;I 樆;D 刓")
    code = once(code, "榑 椆 巅=櫫 榑 椆 樄=櫫 ", "")
    code = once(code, "榑 int 樆 椏 ", "")
    code = once(code, "((550.0 楢", "700;")
    code = once(code, "?36.0:((38.0 楢", "?48.:54.;")
    code = once(code, "卄>5&&刳>=0.92f", "卄>5&&槤 v>=.92f")
    code = once(code, "榇 b,22.0", "榇 b,30.")
    # Preserve the existing three-turn throttling and explicit bench budget overrides.
    code = once(code, "int 樞=槤 n;", "goalMs=橘;int 樞=槤 n;")
    loop = "欥 毐<橘){楐 ok=true 槉 4 榽 椎!勐(櫴 ok 橷;椿}椎!ok)椿}"
    code = once(code, loop, loop + """
if(卄>1&&刓<=0&&橘>=46&&毐<橘+1&&剜<刃&&到<刭){
    int first=0,second=0;
    for(int i=0;i<剈->k[0];++i){
        int visits=剈->c[0][i].N;
        if(visits>first){second=first;first=visits;}
        else second=max(second,visits);
    }
    if(first&&second*3>=first*2){
        goalMs=橘+=8;
        while(毐<橘&&勐()){}
    }
}
""")
    # Start from the last valid distribution if the deadline arrives during the
    # Nash solver. Optional refinement may return with an already legal move.
    code = once(code, "榚<(1000)歆{D 劏", "榚<(1000)歆{if(!(q&7)&&毐>=cut-3)break;D 劏")
    code = once(code, "楅<10;j 椗{D h=檊", "楅<10;j 椗{if(毐>=cut)return;D h=檊")
    code = once(code, "剒=勲(楷 n 欰)", "剒=勲();goalMs=0;cut=n==1?925:69;椎 n 欰)")
    code = once(code, "樀(n,m,e 楷 氣)匉(分,m,e,儛);檫!儛)匉(分,m,e);",
                "if((n==1?EB1:刓)>0)cut=1e9;樀(n,m,e);if(毐<cut)匉(分,m,e,儛);")
    # Keep the throughput EMA from the original. Use the full turn including
    # flush for wall-time backoff, covering the direct checkpoint-rescue return.
    code = once(code, "椆 機=概 0.0,樸-橘-1.5);巅=概 機,巅*0.85 楷 巅>10.0)巅=10.0;", "")
    code = once(code, " 樄=樸 榠", " }}")
    code = once(code, "fflush(stdout 椢}", """fflush(stdout);
if(n>1&&刓<=0){
    double elapsed=毐;
    double excess=elapsed-(goalMs?goalMs:62)-2;
    巅=min(12.,max(巅*.85,excess));
    if(elapsed>=65)樆=3;
}
}}""")
    # The submission format uses dense object macros. Remove diagnostic values
    # that have no readers and shorten only the new timing identifiers.
    code = once(code, " 楮 樇 槇 樈 椏 椎 児>欖 樇 橅 勔(児);樈=槤 n;汴", ";椎 児>0)勔(児);楇{")
    code = once(code, "榑 int 樂 椏 ", "")
    code = once(code, "樂=樱;", "")
    code = once(code, "儛 橷;樂 椏 ", "儛 橷;")
    code = once(code, "D v104_r16_t0=毐;D 剴=刓>0?刓:47,匝=v104_r16_t0+((4.5 楢", "D 匝=毐+4.5;")
    for name, packed in {"first":"灲","second":"灳","visits":"灴","elapsed":"灱","goalMs":"灷",
                         "excess":"灻","cut":"灺"}.items():
        if packed in code:
            raise ValueError(f"Identifier collision: {packed}")
        code = re.sub(rf"\b{name}\b", packed, code)
    # Whitespace only in the inserted multiline blocks.
    code = re.sub(r"\n[ \t]+", "\n", code)
    result = prefix + "static const char NN_WEIGHTS[]=" + weight + "\n" + code
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = build()
    units = len(result.encode("utf-16-le")) // 2
    if units > 100_000:
        parser.error(f"Submission contains {units:,} UTF-16 units")
    with args.output.open("xb") as stream:
        stream.write(result.encode("utf8"))
    print(args.output, units, hashlib.sha256(result.encode()).hexdigest())
