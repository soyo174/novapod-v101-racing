"""Build local V110 variants with fixed visit caps and optional checkpoint scoring."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess

from build_rhea import once

REVISION = "14525afb5d49f974727ec30c4f518540042dabd4"
RAW_PATH = "experiments/novapod_v110_combined_raw.cpp"
RAW_SHA256 = "ba340fe64d945426ef874d4eca04eb75c38aa163fc5b9131d77405811b114d8b"
HERE = Path(__file__).resolve().parent
VALUE_ABLATIONS = ("network-only","pace-only")


def original():
    data = subprocess.check_output(["git","show",f"{REVISION}:{RAW_PATH}"],cwd=HERE.parents[1])
    if sha256(data).hexdigest()!=RAW_SHA256:
        raise ValueError("Expected the frozen V110 release source")
    return data.decode("utf8")


def pace_score(code, ablation=None):
    head = "F 劲(N&X,I d)"
    if ablation=="network-only":
        implementation = "F paceValue(const G&,F network){return .25f*network;}\n"
    else:
        implementation = (HERE/"v110_pace.cpp").read_text("utf8")
        if ablation=="pace-only":
            # Retain the full network coefficient. Keep ordinary leaves inside
            # the terminal win/loss range when the new terms reinforce it.
            implementation = once(implementation,"return F(.25*network+.08*race+.025*gate);",
                                  "return std::clamp(F(network+.08*race+.025*gate),-.999f,.999f);")
    code = once(code,head,implementation+"\n"+head)
    # Keep the shipped root value for the time governor and emergency recovery.
    # Shape normal leaf values before the existing checkpoint-timeout override.
    point = "橌(f,l,&櫓 椢 椎 榇 歶 椔,歶 椘)"
    code = once(code,point,"橌(f,l,&櫓 椢 if(d)X.v=paceValue(g,X.v);椎 榇 歶 椔,歶 椘)")
    return once(code,"F delta=.5f*(sameViewValue-X.v);",
                "F delta=.5f*(paceValue(X.g,sameViewValue)-X.v);")


def visit_counter(code):
    declaration = "int firstFreshSearchNode;"
    code = once(code,declaration,declaration+"\nstatic int experimentalVisits;")
    return once(code,"X 榜 歮}椌 1;}I r16","X 榜 歮}++experimentalVisits;椌 1;}I r16")


def fixed_work(code, visits, opening):
    if not (1<=visits<=131072 and 1<=opening<=131072):
        raise ValueError("Choose positive visit caps up to 131072")
    code = once(code,"static int experimentalVisits;",'''static int experimentalVisits,visitCap;
static double phaseBudget;
double workMilliseconds(){return phaseBudget*experimentalVisits/visitCap;}''')
    entry = "B 勐 櫁 凩 橭 榵 樺 橭 欳 a[128]"
    code = once(code,entry,"B 勐 櫁 凩 橭 榵 樺 橭 ){if(experimentalVisits>=visitCap)return 0;I a[128]")
    start = code.index("void primeOpeningMatrix")
    end = code.index("int 樛 椏 int 模=",start)
    search = code[start:end]
    prime,review = search.split("欟 樀 櫁",1)
    prime = prime.replace("勤()","workMilliseconds()")
    review = once(review,"while(勤()<initialPass&&勐()){}","while(workMilliseconds()<initialPass&&勐()){}")
    review = once(review,"min(.7*橘,勤()+5.)","min(.7*橘,workMilliseconds()+5.)")
    review = once(review,"欥 毐<橘){","while(experimentalVisits<visitCap){")
    code = code[:start]+prime+"欟 樀 櫁"+review+code[end:]
    # Search phases follow equal fractions of completed work. The shipped
    # reconstruction and low-checkpoint-clock rescue still use their own clock.
    code = once(code,"M m 椡,e 椡;if((n==1?EB1:刓)>0)",
                "M m 椡,e 椡;刓=54.;EB1=700.;if((n==1?EB1:刓)>0)")
    return once(code,"樀(n,m,e);",
                f"visitCap=n==1?{opening}:{visits};phaseBudget=n==1?700.:54.;樀(n,m,e);")


def ladder_limits(code):
    # The unpacked bot already sets its deadlines to 925 ms and 69 ms.
    # Leave the last three milliseconds of those budgets to choose and print moves.
    code = once(code, "if((n==1?EB1:刓)>0)灺=1e9;", "")
    code = once(code, "double workMilliseconds(){return phaseBudget*experimentalVisits/visitCap;}",
                "bool searchTimeUp(){return 勤()>=灺-3.;}\n"
                "double workMilliseconds(){return searchTimeUp()?phaseBudget:phaseBudget*experimentalVisits/visitCap;}")
    code = once(code, "if(experimentalVisits>=visitCap)return 0;",
                "if(experimentalVisits>=visitCap||searchTimeUp())return 0;")
    # Both full-precision source literals round to the same binary64 value.
    # The shorter acos approximation is kept at its original precision.
    code = once(code, "#include <immintrin.h>\n#endif\n",
                "#include <immintrin.h>\n#endif\n#define pi 3.141592653589793\n")
    code = once(code, "-k*3.141592653589793)", "-k*pi)")
    return once(code, "凗=3.14159265358979323846;", "凗=pi;")


def build(visits=None,opening=65536,pace=False,trace=False,ablation=None,ladder=False):
    if ablation is not None and (ablation not in VALUE_ABLATIONS or pace):
        raise ValueError("Select one scoring variant")
    if ladder and visits is None:
        raise ValueError("Choose a visit cap for the ladder candidate")
    code = original()
    if pace or ablation:
        code = pace_score(code,ablation)
    if visits is not None or trace:
        code = visit_counter(code)
        code = once(code,"樀(n,m,e);","experimentalVisits=0;樀(n,m,e);")
    if visits is not None:
        code = fixed_work(code,visits,opening)
    if ladder:
        code = ladder_limits(code)
    if trace:
        code = once(code,"樀(n,m,e);",
                    '樀(n,m,e);fprintf(stderr,"work %d %d %.4f\\n",n,experimentalVisits,勤());')
    return code


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--visits",type=int)
    p.add_argument("--opening",type=int,default=65536)
    scoring = p.add_mutually_exclusive_group()
    scoring.add_argument("--pace",action="store_true")
    scoring.add_argument("--ablation",choices=VALUE_ABLATIONS)
    p.add_argument("--trace",action="store_true")
    p.add_argument("--ladder",action="store_true",help="Retain the real-time search deadlines for submission")
    a = p.parse_args()
    code = build(a.visits,a.opening,a.pace,a.trace,a.ablation,a.ladder).encode()
    a.output.parent.mkdir(exist_ok=True,parents=True)
    a.output.write_bytes(code)
    print(sha256(code).hexdigest())
