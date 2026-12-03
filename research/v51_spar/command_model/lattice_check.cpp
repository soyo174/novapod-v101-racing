// Append to the audited progressive controller with its original main renamed.
int main() {
    using namespace 匪;
    if(!NET.load(NN_WEIGHTS))return 1;
    const int course[]={6000,4000,12000,7500,2800,2400};
    剗.init(3,3,course);
    N node{};
    node.n=1;
    node.勌=-1;
    node.g.n=3;
    node.g.動=3;
    node.g.十=9;
    for(int i=0;i<3;++i){
        node.g.劍[i]=course[2*i];
        node.g.劎[i]=course[2*i+1];
    }
    for(int i=0;i<4;++i){
        auto& pod=node.g.匊[i];
        pod.x=7400+400*(i%2);
        pod.y=3400+400*(i/2);
        pod.冺=1;
        pod.凢=true;
        凂(pod,0);
    }
    劲(node,0);
    int before[2]={node.k[0],node.k[1]};
    if(!before[0]||!before[1]||before[0]>=49||before[1]>=49)return 2;
    刮=static_cast<int*>(malloc(刭*sizeof(int)));
    if(!刮)return 3;
    node.勌=0;
    到=before[0]*before[1];
    for(int i=0;i<到;++i)刮[i]=1+i;
    const int firstMove=node.c[0][0].a;
    node.c[0][0].N=8;
    node.c[0][0].W=2;

    int widths[4][2],minimum=0;
    for(int tier=0;tier<4;++tier){
        node.n=128<<(2*tier);
        widenLattice(node,0);
        for(int team=0;team<2;++team){
            int prior=tier?widths[tier-1][team]:before[team];
            if(node.k[team]<prior)return 4;
            widths[tier][team]=node.k[team];
        }
        if(node.勌<minimum)return 5;
        minimum=node.勌;
    }
    if(node.k[0]!=49||node.k[1]!=49||node.c[0][0].a!=firstMove||
       node.c[0][0].N!=8||node.c[0][0].W!=2)return 6;
    for(int i=0;i<49;++i)for(int j=0;j<49;++j){
        int want=i<before[0]&&j<before[1]?1+i*before[1]+j:-1;
        if(刮[node.勌+49*i+j]!=want)return 7;
        G next;
        stepLatticeMove(node.g,next,node.o,node.c[0][i].a,node.c[1][j].a,1);
    }
    for(int team=0;team<2;++team){
        uint64_t unique=0;
        for(int i=0;i<49;++i){
            const A& arm=node.c[team][i];
            requireLatticePair(arm.a);
            if(unique&(uint64_t(1)<<arm.a))return 8;
            unique|=uint64_t(1)<<arm.a;
        }
    }
    printf("49 actions on each side, 2401 valid root transitions, cached edges and visits preserved\n");
    free(刮);
}
