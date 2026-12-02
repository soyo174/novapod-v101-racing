"""Alternate root search methods, keeping the same four-pod simulator and evaluator."""
from matrix_search import assemble as matrix
from build_candidate import replace_once


def independent_prediction(original):
    source=matrix(original)
    source=replace_once(source,"aw zaF mc;","aw zaF mc;\naw zaF predictor;")
    source=replace_once(source,"&&mc.reuse(Q,w,zbO);","&&predictor.reuse(Q,w,zbO);")
    source=replace_once(source,"E(!reused)mc.init(Q,w,&net);","E(!reused)predictor.init(Q,w,&net);")
    source=replace_once(source,"if(!mc.iter(Q)){more=false;break;}","if(!predictor.iter(Q)){more=false;break;}")
    source=replace_once(source,"const auto& root=mc.pl[0];","""
auto copyPool=[](auto& out,const auto& input,int count){
    if(int(out.size())<count)out.resize(count);
    copy_n(input.begin(),count,out.begin());
};
mc.net=predictor.net;
mc.us=predictor.us;mc.au=predictor.au;mc.ku=predictor.ku;
copyPool(mc.pl,predictor.pl,mc.us);copyPool(mc.ws,predictor.ws,mc.us);
copyPool(mc.ar,predictor.ar,mc.au);copyPool(mc.kd,predictor.kd,mc.ku);
const auto& root=mc.pl[0];""")
    return source


def paired_halving(original):
    source=matrix(original)
    source=replace_once(source,"int forcedTeam=-1,int forcedIndex=0)",
                        "int forcedTeam=-1,int forcedIndex=0,int forceUs=-1)")
    source=replace_once(source,"if(!d&&forcedTeam==1)j=forcedIndex;",
                        "if(!d&&forcedTeam==1)j=forcedIndex;\nif(!d&&forceUs>=0)j=forceUs;")
    start=source.index("for(int block=0;c8<zbe;++block){")
    end=source.index("K.zar=Z;",start)
    bracket="""
int active[zbG], size=root.k[ownTeam], levels=0;
for(int i=0;i<size;++i)active[i]=i;
for(int count=size;count>1;count=(count+1)/2)++levels;
auto beginRound=c8;
const auto remaining=zbe-beginRound;
int chosen=0;
own=mc.zbU(0,ownTeam);
for(int i=1;i<size;++i)if(own[i].N>own[chosen].N)chosen=i;
for(int level=1;level<=levels&&size>1;++level){
    const auto roundEnd=beginRound+remaining*level/levels;
    int batches=0;
    while(c8<roundEnd){
        // Give every surviving pair the same opposing response in a batch.
        int slot=(7*batches)%20;
        int opponent=slot<(certain?18:15)?first:slot<19?second:third;
        bool complete=true;
        for(int j=0;j<size;++j){
            if(c8>=zbe||!mc.iter(Q,opponentTeam,opponent,active[j])){complete=false;break;}
        }
        if(!complete)break;
        ++batches;
    }
    if(!batches)break;
    sort(active,active+size,[&](int a,int b){
        auto score=[&](int i){
            const auto& edge=own[i];
            return (edge.W+4*(-root.v)) / (edge.N+4) + .002f*logf(max(edge.P,1e-6f));
        };
        return score(a)>score(b);
    });
    size=(size+1)/2;
    chosen=active[0];
}
zaz Z=mc.zaU(0,ownTeam,chosen);
"""
    return source[:start]+bracket+source[end:]
