"""Build a simultaneous-move best response to the frozen V90 actor."""
import argparse
from hashlib import sha256
from pathlib import Path

from build_candidate import TARGET, replace_once


def assemble(original, trace=False, mirror=True, share=0.58, headroom=False):
    if sha256(original).hexdigest() != TARGET:
        raise ValueError("The frozen opponent source changed")
    source = original.decode("utf-8").replace("\r\n", "\n")
    # Pin only a current simultaneous reply. All descendants retain the
    # original four-pod adversarial search and resource transitions.
    source = replace_once(source, "aj iter cx){", "aj iter cx,int forcedTeam=-1,int forcedIndex=0){")
    selection = "A i=zaP(x,0,sq),j=zaP(x,1,sq);"
    source = replace_once(source, selection, selection +
                          "\nif(!d&&forcedTeam==0)i=forcedIndex;"
                          "\nif(!d&&forcedTeam==1)j=forcedIndex;")
    perspective = """
const int opponentTeam=0, ownTeam=1;
std::swap(w.pods[0],w.pods[2]);
std::swap(w.pods[1],w.pods[3]);
std::swap(w.zak[0],w.zak[1]);
""" if mirror else "const int opponentTeam=1,ownTeam=0;\n"
    budget = "D bud=zbq(Q,w);"
    if headroom:
        budget += "\nbud=min(bud,w.tick?54.0:770.0);"
    source = replace_once(source, "D bud=zbq(Q,w);", perspective + budget)
    start = source.index("E(d4{\nJ(A it=0;c8<zbe;")
    end = source.index("K.zar=Z;", start)
    code = """
const auto predictionEnd=t0+chrono::microseconds(long(bud*SHARE));
while(c8<predictionEnd){
    bool more=true;
    for(int n=0;n<4;++n)if(!mc.iter(Q)){more=false;break;}
    if(!more)break;
}
const auto& root=mc.pl[0];
const auto* enemy=mc.zbU(0,opponentTeam);
const auto* own=mc.zbU(0,ownTeam);
int rank[zbG]{},before[zbG]{};
for(int i=0;i<root.k[opponentTeam];++i)rank[i]=i;
sort(rank,rank+root.k[opponentTeam],[&](int i,int j){
    return enemy[i].N!=enemy[j].N?enemy[i].N>enemy[j].N:enemy[i].P>enemy[j].P;
});
for(int i=0;i<root.k[ownTeam];++i)before[i]=own[i].N;
int nEnemy=root.k[opponentTeam];
int first=rank[0],second=rank[min(1,nEnemy-1)],third=rank[min(2,nEnemy-1)];
bool certain=enemy[first].N>2*enemy[second].N;
TRACE
for(int block=0;c8<zbe;++block){
    bool more=true;
    for(int k=0;k<8;++k){
        int slot=(block*8+k)%20;
        int target=slot<(certain?15:11)?first:slot<17?second:third;
        if(!mc.iter(Q,slot==19?-1:opponentTeam,target)){more=false;break;}
    }
    if(!more)break;
}
int chosen=0;
own=mc.zbU(0,ownTeam);
for(int i=1;i<root.k[ownTeam];++i){
    if(own[i].N-0.8f*before[i]>own[chosen].N-0.8f*before[chosen])chosen=i;
}
zaz Z=mc.zaU(0,ownTeam,chosen);
"""
    diagnostic = """
auto prediction=mc.zaU(0,opponentTeam,first);
cerr<<"forecast "<<w.tick<<' '<<enemy[first].N<<' '<<enemy[second].N;
for(const auto& move:prediction)
    cerr<<' '<<int(move.target.x)<<' '<<int(move.target.y)<<' '<<move.power;
cerr<<'\\n';
""" if trace else ""
    code = code.replace("SHARE", str(round(1000 * share))).replace("TRACE", diagnostic)
    return source[:start] + code + source[end:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("opponent", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--own-view", action="store_true")
    parser.add_argument("--headroom", action="store_true", help="Use at most 54 ms or 770 ms on turn zero")
    parser.add_argument("--release", action="store_true", help="Produce a submission-sized single file")
    parser.add_argument("--prediction-share", type=float, default=0.58)
    args = parser.parse_args()
    if args.opponent.resolve() == args.output.resolve() or not 0.05 <= args.prediction_share <= 0.95:
        parser.error("Use a separate output and a prediction share between .05 and .95")
    result = assemble(args.opponent.read_bytes(), args.trace, not args.own_view, args.prediction_share, args.headroom)
    if args.release:
        from release_source import compact
        result = compact(result)
    args.output.write_bytes(result.encode())
    print("UTF-16 units", len(result.encode("utf-16-le")) // 2)


if __name__ == "__main__":
    main()
