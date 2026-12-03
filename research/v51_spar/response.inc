// Run the predictor from the other team's seat. Ties, role ordering and the
// policy head's seven/eight-action asymmetry then match the sparring bot.
void exchangeTeams(G& game) {
    for (int i=0; i<2; ++i) {
        swap(game.pod[i], game.pod[2+i]);
        swap(game.pass_turn[i], game.pass_turn[2+i]);
        swap(game.pass_t[i], game.pass_t[2+i]);
        swap(game.ev_cp[i], game.ev_cp[2+i]);
    }
    swap(game.timer[0], game.timer[1]);
    swap(game.sums[0], game.sums[1]);
}

void counterSearch(int turn, M own[2], M theirs[2]) {
    int rescueAction, hint[2]={-1,-1};
    float value=0;
    if (turn>1 && CU.timer[0]<19 && r16(rescueAction,hint,value,theirs)) {
        da(CU,PL->o,0,rescueAction,own);
        UN=KU=0;
        LV=value;
        return;
    }
    exchangeTeams(CU);
    int match=turn>1 ? mt() : -1;
    if (match>0) kp(match);
    else {
        UN=1; KU=0; *PL={};
        PL->g=CU; PL->n=1; PL->id=-1;
        ev(*PL,0);
    }
    double budget=turn==1 ? 735.0 : 57.0;
    while (ms()<budget*PREDICT_SHARE) {
        bool more=true;
        for (int k=0; k<4; ++k) if (!it()) {more=false;break;}
        if (!more) break;
    }
    int other=0;
    int primary=dc(other), alternate=primary;
    for (int i=0; i<PL->k[0]; ++i) {
        if (i!=primary && (alternate==primary || PL->c[0][i].N>PL->c[0][alternate].N)) alternate=i;
    }
    int prior[KM]={};
    for (int i=0; i<PL->k[1]; ++i) prior[i]=PL->c[1][i].N;
    EXTEND_ROOT
    bool clear=PL->c[0][primary].N>2*PL->c[0][alternate].N;
    for (int block=0; ms()<budget; ++block) {
        bool more=true;
        for (int k=0; k<8; ++k) {
            int slot=(8*block+k)%20;
            int row=slot<(clear?17:14)?primary:slot<19?alternate:-1;
            if (!it(row)) {more=false;break;}
        }
        if (!more) break;
    }
    int best=other;
    for (int i=0; i<PL->k[1]; ++i) {
        if (PL->c[1][i].N-.85f*prior[i] > PL->c[1][best].N-.85f*prior[best]) best=i;
    }
    da(CU,PL->o,0,PL->c[0][primary].a,theirs);
    da(CU,PL->o,1,PL->c[1][best].a,own);
    LV=-PL->v;
    exchangeTeams(CU);
}
