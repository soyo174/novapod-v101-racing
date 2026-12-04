// Six-turn rolling-horizon evolutionary controller. Actions are in physical pod order.
constexpr int horizon = 6;
struct Control { float angle; int power; };
struct Plan { Control step[horizon][2]; };
static Plan previous;
static N rootPolicy;
static unsigned rng = 41908633u;
unsigned draw() { rng ^= rng << 13; rng ^= rng >> 17; return rng ^= rng << 5; }
double bearing(const P& pod) {
    if (pod.a >= 0) return pod.剮;
    auto gate = 剗.劊[pod.冺];
    return 冾(gate.y - pod.y, gate.x - pod.x);
}
Control encodeControl(const P& pod, const M& move) {
    double d = 凄(bearing(pod), 冾(move.卆-pod.y, move.卅-pod.x));
    return {float(pod.a < 0 ? d : std::clamp(d,-刷,刷)), move.匽};
}
M emitControl(const P& pod, Control control) {
    double angle = bearing(pod) + (pod.a < 0 ? control.angle : std::clamp(double(control.angle),-刷,刷));
    int power = control.power == 剔 && !pod.凢 ? 200 : control.power;
    return 勡(pod,{cos(angle),sin(angle)},power);
}
void advice(const G& game, N& node) {
    node.g = game;
    alignas(64) float features[剁];
    float logits[98];
    int order[4];
    卻(game,0,features,order);
    std::copy_n(order,4,node.o);
    NET.劻(features,logits,nullptr);
    剽(node,2,logits,logits+49);
}
Plan seedPlan(int rank) {
    G game = 分;
    Plan plan{};
    for (int t=0; t<horizon && !game.劝; ++t) {
        N later;
        if (t) advice(game,later);
        const N& node=t ? later : rootPolicy;
        M moves[4];
        int k = t ? 0 : std::min(rank,int(node.k[0])-1);
        劓(game,node.o,0,node.c[0][k].a,moves);
        劓(game,node.o,1,node.c[1][0].a,moves+2);
        for (int i=0; i<2; ++i) plan.step[t][i]=encodeControl(game.匊[i],moves[i]);
        game.匮(moves);
    }
    return plan;
}
float score(const Plan& plan) {
    float values[2];
    for (int scenario=0; scenario<2; ++scenario) {
        G game=分;
        for (int t=0; t<horizon && !game.劝; ++t) {
            N later;
            if (t) advice(game,later);
            const N& node=t ? later : rootPolicy;
            M moves[4];
            for (int i=0; i<2; ++i) moves[i]=emitControl(game.匊[i],plan.step[t][i]);
            int reply = scenario && t<2 && node.k[1]>1 ? 1 : 0;
            劓(game,node.o,1,node.c[1][reply].a,moves+2);
            game.匮(moves);
        }
        if (game.劝) values[scenario]=float((game.卷==0)-(game.卷==1));
        else {
            alignas(64) float features[剁];
            卻(game,0,features);
            NET.劻(features,nullptr,&values[scenario]);
        }
    }
    return .65f*std::min(values[0],values[1])+.35f*std::max(values[0],values[1]);
}
void mutate(Plan& plan, int t, int pod) {
    Control& a=plan.step[t][pod];
    switch (draw()%5) {
    case 0: a.power=int(draw()%201); break;
    case 1: a.power=draw()%5 ? 200 : (draw()%2 ? 剘 : 剔); break;
    default: {
        double limit=t==0 && 分.匊[pod].a<0 ? 3.14159265 : 刷;
        double delta=(int(draw()%2001)-1000)*.001*刷;
        a.angle=float(std::clamp(a.angle+delta,-limit,limit));
    }}
}
void decide(int turn,M ours[2]) {
    double configured=turn==1 ? EB1 : 刓;
    double limit=configured>0 ? configured : (turn==1 ? 520. : 50.);
    advice(分,rootPolicy);
    Plan elite[2]={seedPlan(0),seedPlan(1)};
    float fit[2]={score(elite[0]),score(elite[1])};
    int weaker=fit[0]<fit[1] ? 0 : 1;
    if(turn>1) {
        Plan warm=elite[0];
        for(int t=0;t<horizon-1;++t) for(int p=0;p<2;++p) warm.step[t][p]=previous.step[t+1][p];
        float v=score(warm);
        if(v>fit[weaker]) {elite[weaker]=warm;fit[weaker]=v;}
    }
    int trials=0;
    while(勤()<limit-.25) {
        int lineage=trials++%2;
        Plan child=elite[lineage];
        int edits=1+draw()%4;
        for(int i=0;i<edits;++i) {
            int t=draw()%3==0 ? 0 : int(draw()%horizon);
            int p=draw()%2;
            mutate(child,t,p);
        }
        float v=score(child);
        if(v>fit[lineage]) {elite[lineage]=child;fit[lineage]=v;}
    }
    previous=elite[fit[1]>fit[0]];
    for(int i=0;i<2;++i) ours[i]=emitControl(分.匊[i],previous.step[0][i]);
}
