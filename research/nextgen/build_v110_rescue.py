"""Try V110's checkpoint rescue earlier when an opponent covers the quickest lane."""
import argparse
from hashlib import sha256
from pathlib import Path

from build_v110_pace import build as v110, once

LANE_GUARD = """
bool guardedGateApproach(const P& runner){
    auto route=剗.劊[runner.冺]-匍(runner);
    double span=std::max(1.,凰(route));
    for(int i=2;i<4;++i){
        auto offset=匍(分.匊[i])-匍(runner);
        double along=std::clamp(凐(offset,route)/span,0.,1.);
        if(凰(offset-route*along)<1400.*1400.)return true;
    }
    return false;
}
"""


def build(visits=None, opening=126000, trace=False):
    code = v110(visits=visits,opening=opening,trace=trace)
    marker = "I r16(I&O,I*剎,F&V,M*E"
    code = once(code,marker,LANE_GUARD+marker)
    original = "椎(t>u+2&&募(2)>u 檴 欓 t>13&&募(0)<t-8))槫"
    replacement = """if(t>u+2&&募(2)>u+1)return 0;
double eta0=凳(剗,分.匊[0]),eta1=凳(剗,分.匊[1]);
if(t>13&&std::min(eta0,eta1)<t-8&&!guardedGateApproach(分.匊[eta1<eta0]))return 0;"""
    code = once(code,original,replacement)
    code = once(code,"殣<(26)&&r16(","殣<=42&&r16(")
    # Start an early rescue only when all three opponent forecasts reach a gate.
    code = once(code,"創[m]==2 欯 刳<-.85f","創[m]==2 欯 t<26&&刳<-.85f")
    return code


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--visits",type=int)
    p.add_argument("--opening",type=int,default=126000)
    p.add_argument("--trace",action="store_true")
    a = p.parse_args()
    data = build(a.visits,a.opening,a.trace).encode("utf8")
    a.output.parent.mkdir(exist_ok=True,parents=True)
    a.output.write_bytes(data)
    print(sha256(data).hexdigest())
