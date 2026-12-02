"""Search the free first-turn headings jointly from the two outer starting slots."""
from augmented_matrix import assemble as augmented
from build_candidate import replace_once


def assemble(original):
    source=augmented(original)
    source=replace_once(source,"V A zbG=24;","V A zbG=30;")
    source=replace_once(source,"if (action >= 22) {","""
    if(action>=25){
        const int angles[]={-105,-85,-68,-52,-39,-26,-12,0,12,26,39,52,68,85,105};
        const Pod& pod=world.pods[id];
        int index=action-25;
        double angle=bearing(track.cp[pod.next]-pod.p)+angles[index%15]*RAD;
        return zae(pod,angle,index<15?200:-2);
    }
    if (action >= 22) {""")
    source=replace_once(source,"const int extra = 7;","""
const bool launch=!ws[0].tick && (ws[0].pods[2].p-ws[0].pods[3].p).norm2()>2000.0*2000.0;
const int extra=launch?14:7;
const int actionCount=launch?55:25;""")
    source=replace_once(source,"bool included[25][25]{};","bool included[55][55]{};")
    source=replace_once(source,"std::array<std::pair<U8,U8>,192> pairs{};",
                        "std::vector<std::pair<U8,U8>> pairs; pairs.reserve(launch?3025:192);")
    source=replace_once(source,"int pairCount=0;","")
    source=replace_once(source,"pairs[pairCount++]={U8(a),U8(b)};","pairs.emplace_back(U8(a),U8(b));")
    source=source.replace("[2][25]", "[2][55]")
    source=replace_once(source,"action=0;action<25;++action","action=0;action<actionCount;++action")
    source=replace_once(source,"insert(16,18);insert(18,16);insert(16,16);","""
insert(16,18);insert(18,16);insert(16,16);
if(launch)for(int a=0;a<actionCount;++a)for(int b=0;b<actionCount;++b)insert(a,b);
int pairCount=int(pairs.size());""")
    source=replace_once(source,"std::array<Proposed, 192> proposals{};",
                        "std::vector<Proposed> proposals(pairCount);")
    marker="    int added = std::min(count, extra), width = columns + added;"
    refine="""
if(launch){
    // Each proposal faces the same two likely inner-team replies, followed
    // by an independent four-pod search that preserves the collision outcome.
    int shortlist=std::min(count,40);
    static zaF branch(128,24000,false);
    std::vector<float> deeper(shortlist);
    bool complete=true;
    for(int k=0;k<shortlist&&complete;++k){
        auto choice=proposals[k];
        float mean=0;
        for(int reply=0;reply<2;++reply){
            const auto& rival=theirs[reply?alternative:predicted];
            Cmd moves[4]={zaK(world,0,rival.ix[0]),zaK(world,1,rival.ix[1]),
                          commands[0][choice.left],commands[1][choice.right]};
            World next=world;
            next.step(track,moves);
            branch.init(track,next,net);
            for(int iteration=0;iteration<54;++iteration){
                if((iteration%8)==0 && c8>=deadline){complete=false;break;}
                if(!branch.iter(track))break;
            }
            const auto& node=branch.pl[0];
            float value=-node.v, sum=0;
            int visits=0;
            const auto* edges=branch.zbU(0,1);
            for(int j=0;j<node.k[1];++j){visits+=edges[j].N;sum+=edges[j].W;}
            if(visits)value=sum/visits;
            float weight=certain?.86f:.72f;
            mean+=value*(reply?1-weight:weight);
        }
        deeper[k]=mean;
    }
    if(complete){
        for(int k=0;k<shortlist;++k){
            proposals[k].key=0.18f*proposals[k].key+0.82f*deeper[k];
            proposals[k].value=deeper[k];
        }
        std::sort(proposals.begin(),proposals.begin()+shortlist,[](const auto& a,const auto& b){return a.key>b.key;});
    }
}
"""
    return replace_once(source,marker,refine+marker)
