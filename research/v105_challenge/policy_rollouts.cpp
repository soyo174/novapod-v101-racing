// Closed-loop policy rollouts. All actions in a sweep face the same sequence
// of policy quantiles. A partial sweep never changes the selected action.
unsigned scrambled(unsigned x) {
    x ^= x >> 16; x *= 0x7feb352du; x ^= x >> 15; x *= 0x846ca68bu;
    return x ^ (x >> 16);
}

int choosePolicy(const N& node, int side, unsigned sweep, unsigned step) {
    if (sweep < 2) return 0;
    unsigned hash = scrambled((sweep+1)*1103515245u + 67u*step + 997u*side);
    if ((hash & 7u) < 3) return 0;
    float q = (float(hash >> 8) + .5f) / 16777216.f;
    for (int i = 0; i+1 < node.k[side]; ++i) {
        q -= node.c[side][i].P;
        if (q <= 0) return i;
    }
    return node.k[side]-1;
}

float rollout(const N& root, int index, int reply, int horizon, unsigned sweep,
              double deadline, bool& stop) {
    G next;
    匯(root.g, next, root.o, root.c[0][index].a, root.c[1][reply].a);
    float value = 0, total = 0;
    int samples = 0;
    for (int step = 1; ; ++step) {
        if (next.劝) return float((next.卷 == 0) - (next.卷 == 1));
        if ((step & 3) == 1 && 勤() >= deadline) {stop = true; return 0;}
        N node{};
        node.g = next;
        value = 劲(node, 2);
        if (step >= horizon/2 && step%4 == 0) {total += value; ++samples;}
        if (step == horizon) return .6f*value + .4f*total/max(samples,1);
        int a = choosePolicy(node, 0, sweep, step);
        int b = choosePolicy(node, 1, sweep, step);
        匯(node.g, next, node.o, node.c[0][a].a, node.c[1][b].a);
    }
}

void decide(int turn, M ours[2], M opponent[2]) {
    N& root = *剈;
    root = {}; root.g = 分; root.勌 = -1;
    劲(root, 0);
    double configured = turn == 1 ? EB1 : 刓;
    double limit = configured > 0 ? configured : (turn == 1 ? 520. : 53.);
    樁(limit * .35, limit);
    int order[刯], count=root.k[0], chosen=0;
    float sum[刯]{}, floorValue[刯], trial[刯], score[刯]{};
    for (int i=0; i<count; ++i) {order[i]=i; floorValue[i]=1;}
    for (unsigned sweep=0; sweep<1024; ++sweep) {
        int replies=min(3,int(root.k[1]));
        int reply=sweep%replies, horizon=sweep<3 ? 12 : (sweep%2 ? 20 : 24);
        bool stop=false;
        for (int j=0; j<count && !stop; ++j)
            trial[j]=rollout(root,order[j],reply,horizon,sweep,limit,stop);
        if (stop) break;
        for (int j=0; j<count; ++j) {
            int i=order[j]; sum[i]+=trial[j]; floorValue[i]=min(floorValue[i],trial[j]);
            score[i]=.8f*(sum[i]/(sweep+1))+.2f*floorValue[i];
        }
        stable_sort(order,order+count,[&](int a,int b){return score[a]>score[b];});
        chosen=order[0];
        if (sweep==2) count=min(count,8);
    }
    儛=root.c[0][chosen].a>=64;
    劓(分,root.o,0,root.c[0][chosen].a,ours);
    劓(分,root.o,1,root.c[1][0].a,opponent);
}
