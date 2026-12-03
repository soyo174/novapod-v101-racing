void exchangeTeams(G& g) {
    for (int i=0;i<2;++i) {
        swap(g.pod[i],g.pod[i+2]);
        swap(g.pass_turn[i],g.pass_turn[i+2]);
        swap(g.pass_t[i],g.pass_t[i+2]);
        swap(g.ev_cp[i],g.ev_cp[i+2]);
    }
    swap(g.timer[0],g.timer[1]);
    swap(g.sums[0],g.sums[1]);
}

G previousWorld;
int previousRows,previousRow[KM],previousFirst;
float accuracy=.72f;

void updateAccuracy() {
    if (!previousRows) return;
    float agree=0;
    for (int i=0;i<previousRows;++i) {
        if (previousRow[i]!=previousFirst) continue;
        const M* pair=correctedCommand[previousFirst];
        G nextWorld=previousWorld;
        M moves[4]={pair[0],pair[1],PM[0],PM[1]};
        nextWorld.step(moves);
        double error=0.;
        for(int p=0;p<2;++p) {
            const P& a=nextWorld.pod[p],&b=CU.pod[p];
            V2 delta=pv(a)-pv(b),velocity=vv(a)-vv(b);
            double rotation=sa(a.ar,b.ar);
            error+=(N2(delta)+N2(velocity))/2500.+rotation*rotation*225.;
        }
        agree=1.f/(1.f+float(error));
    }
    accuracy=.94f*accuracy+.06f*agree;
    previousRows=0;
}

float payoff(int row,int column,float prior,int& samples) {
    const N& n=*PL;
    int child=n.id<0?-1:KD[n.id+row*n.k[1]+column];
    if(child<0) {samples=0;return prior;}
    const N& node=PL[child];
    if(node.tm){samples=2000;return -node.r;}
    float sum=-node.v;
    samples=1;
    for(int i=0;i<node.k[1];++i) {
        samples+=node.c[1][i].N;
        sum+=node.c[1][i].W;
    }
    return float((T.g*sum-node.r*samples+2.0f*prior)/(samples+2));
}

void counterSearch(int turn,M own[2],M theirs[2]) {
    int rescueAction,hint[2]={-1,-1};
    float value=0;
    if(turn>1 && CU.timer[0]<19 && r16(rescueAction,hint,value,theirs)) {
        da(CU,PL->o,0,rescueAction,own);
        UN=KU=previousRows=0;
        LV=value;
        return;
    }
    exchangeTeams(CU);
    updateAccuracy();
    int match=turn>1?mt():-1;
    if(match>0) kp(match);
    else {
        UN=1;KU=0;*PL={};
        PL->g=CU;PL->n=1;PL->id=-1;
        ev(*PL,0);
    }
    double forecastEnd=turn==1?607.:FORECAST_MS;
    double end=turn==1?765.:TOTAL_MS;
    while(ms()<forecastEnd) {
        bool ok=true;
        for(int i=0;i<8;++i) if(!it()) {ok=false;break;}
        if(!ok) break;
    }
    int defaultColumn=0;
    int first=dc(defaultColumn),rowCount=PL->k[0],columnCount=PL->k[1];
    int rows[4]={first},nr=1;
    while(nr<4 && nr<rowCount) {
        int best=-1;
        for(int row=0;row<rowCount;++row) {
            bool present=false;
            for(int i=0;i<nr;++i) present|=rows[i]==row;
            if(!present&&(best<0||PL->c[0][row].N>PL->c[0][best].N)) best=row;
        }
        rows[nr++]=best;
    }
    float weight[4]={},mass=0;
    for(int i=1;i<nr;++i) {
        weight[i]=float(1+PL->c[0][rows[i]].N);
        mass+=weight[i];
    }
    float sharp=nr<2?1.f:float(PL->c[0][first].N+1)/(PL->c[0][first].N+PL->c[0][rows[1]].N+2);
    weight[0]=nr==1?1.f:std::clamp(.32f+.47f*accuracy+.27f*sharp,.47f,.94f);
    for(int i=1;i<nr;++i) weight[i]*=(1-weight[0])/mass;

    M expectedOwn[2];
    da(CU,PL->o,1,PL->c[1][defaultColumn].a,expectedOwn);
    previousWorld=CU;previousFirst=PL->c[0][first].a;previousRows=nr;
    phaseSize=UN;phaseEdges=KU;phaseCount=0;++phaseStamp;
    saveNode(0);
    for(int i=0;i<nr;++i) {
        int action=previousRow[i]=PL->c[0][rows[i]].a;
        M* moves=correctedCommand[action];
        da(CU,PL->o,0,action,moves);
        M initial[2]={moves[0],moves[1]};
        po(CU,moves,expectedOwn);
        useCorrected[action]=false;
        for(int j=0;j<2;++j) {
            const P& p=CU.pod[j];
            double h1=py_atan2(initial[j].ty-p.y,initial[j].tx-p.x);
            double h2=py_atan2(moves[j].ty-p.y,moves[j].tx-p.x);
            if(p.a>=0) {
                h1=CL(sa(p.ar,h1),-MR,MR);
                h2=CL(sa(p.ar,h2),-MR,MR);
            }
            useCorrected[action]|=FA(sa(h1,h2))>.002;
        }
        if(useCorrected[action]&&PL->id>=0)
            memset(KD+PL->id+rows[i]*columnCount,-1,columnCount*sizeof(int));
    }
    float totalValue=0;
    int totalVisits=0;
    for(int j=0;j<columnCount;++j) {
        totalValue+=PL->c[1][j].W;
        totalVisits+=PL->c[1][j].N;
    }
    float average=totalVisits?totalValue/totalVisits:-PL->v;
    float prior[4][KM]={},estimate[KM]={};
    int initialCount[4][KM]={},added[4][KM]={},active[KM]={},spend[KM]={};
    int nActive=columnCount;
    for(int j=0;j<columnCount;++j) {
        active[j]=j;
        const A& col=PL->c[1][j];
        for(int i=0;i<nr;++i) {
            const A& row=PL->c[0][rows[i]];
            prior[i][j]=(col.N?col.W/col.N:average)-(row.N?row.W/row.N:-average)-average;
        }
    }
    auto measure=[&](int col) {
        float q=0;
        for(int i=0;i<nr;++i) {
            int n;
            float cell=payoff(rows[i],col,prior[i][col],n);
            q+=weight[i]*cell;
            initialCount[i][col]=min(45,max(0,n-added[i][col]));
        }
        return estimate[col]=q;
    };
    for(int j=0;j<columnCount;++j)measure(j);
    const double start=ms();
    int stage=0;
    bool ok=true;
    while(ok&&ms()<end) {
        double elapsed=(ms()-start)/std::max(.1,end-start);
        int nextStage=elapsed>=.74?3:elapsed>=.48?2:elapsed>=.21?1:0;
        if(nextStage>stage) {
            for(int c=0;c<nActive;++c) measure(active[c]);
            std::sort(active,active+nActive,[&](int a,int b){return estimate[a]>estimate[b]||(estimate[a]==estimate[b]&&a<b);});
            nActive=std::min(nActive,nextStage==1?(columnCount+1)/2:nextStage==2?3:2);
            memset(spend,0,sizeof(spend));
            stage=nextStage;
        }
        for(int k=0;k<16;++k) {
            int col=active[0];
            for(int c=1;c<nActive;++c) if(spend[active[c]]<spend[col]) col=active[c];
            int row=0;
            float best=-1;
            for(int i=0;i<nr;++i) {
                float need=weight[i]/(1+added[i][col]+.18f*initialCount[i][col]);
                if(need>best)best=need,row=i;
            }
            if(!it(rows[row],col)){ok=false;break;}
            ++added[row][col];++spend[col];
        }
    }
    int best=active[0];
    for(int c=0;c<nActive;++c) measure(active[c]);
    for(int c=1;c<nActive;++c) if(estimate[active[c]]>estimate[best])best=active[c];
    int chosen=PL->c[1][best].a;
    theirs[0]=correctedCommand[previousFirst][0];theirs[1]=correctedCommand[previousFirst][1];
    da(CU,PL->o,1,chosen,own);
    LV=-PL->v;
    restoreForecast();
    exchangeTeams(CU);
}
