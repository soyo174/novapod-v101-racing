// Reconstruct the command the modelled rival could have issued, including its
// CP and shield steering. The rival knows that command exactly, while its
// beliefs about our two pods come from the same public observations we see.
H rivalBeliefs[6];
int rivalBeliefCount, oldActions[64], oldCount;
float oldPriors[64];
M oldPredictions[64][2];
G observedBefore;
float recovery=.7f, theirLastValue;

double trackingError(const G& simulated,const G& observed) {
    double error=0;
    for(int i=0;i<4;++i) {
        const P& a=simulated.pod[i],&b=observed.pod[i];
        double heading=sa(a.ar,b.ar);
        error+=(N2(pv(a)-pv(b))+N2(vv(a)-vv(b)))/900.+heading*heading*1200.;
        if(a.next!=b.next) error+=2000;
    }
    return error;
}

void rivalView(int turn) {
    M inferred[2]={};
    if(turn>1) {
        int best=-1;
        double minCost=1e30,bestError=1e30;
        for(int j=0;j<oldCount;++j) {
            int a=oldActions[j];
            G s=observedBefore;
            M pair[4]={oldPredictions[a][0],oldPredictions[a][1],PM[0],PM[1]};
            s.step(pair);
            double e=trackingError(s,CU);
            double cost=e-.16*oldPriors[a];
            if(cost<minCost)minCost=cost,bestError=e,best=a;
        }
        if(best>=0&&bestError<2.4) {
            inferred[0]=oldPredictions[best][0];
            inferred[1]=oldPredictions[best][1];
        } else {
            for(int j=0;j<2;++j) {
                const P& p=observedBefore.pod[j],&s=CU.pod[j];
                double h=s.ar;
                double force=(s.vx/.85-p.vx)*cos(h)+(s.vy/.85-p.vy)*sin(h);
                int thrust=s.scd==3?TS:p.BS&&!s.BS?TB:p.scd?0:(int)CL(FL(force+.5),0,200);
                inferred[j]=mk(p,{cos(h),sin(h)},thrust);
            }
        }
        recovery=.93f*recovery+.07f/(1.f+float(min(20.,bestError)));
    }
    observedBefore=CU;
    oldCount=0;
    if(turn==1 || rivalBeliefCount) {
        for(int i=0;i<2;++i) {
            swap(Z0[i],Z0[i+2]);
            swap(PM[i],inferred[i]);
        }
        for(int i=0;i<6;++i)swap(HF[i],rivalBeliefs[i]);
        swap(HN,rivalBeliefCount);
        sy(turn);
        swap(HN,rivalBeliefCount);
        for(int i=0;i<6;++i)swap(HF[i],rivalBeliefs[i]);
        for(int i=0;i<2;++i) {
            swap(Z0[i],Z0[i+2]);
            swap(PM[i],inferred[i]);
        }
        // Public evidence for a consumed boost or a live shield takes priority.
        for(int i=0;i<2;++i) {
            P& p=CU.pod[i];
            const P& s=observedBefore.pod[i];
            if(p.scd!=s.scd || p.BS!=s.BS) p.scd=s.scd,p.BS=s.BS;
        }
        if(recovery<.28f)CU=observedBefore;
    } else {
        rivalBeliefs[0]={CU,0};
        rivalBeliefCount=1;
    }
}

void retainForecastCommands(const M* expectedOwn) {
    oldCount=0;
    Y masks[2][2][8];
    lg(CU,PL->o,masks);
    for(int a=0;a<7;++a)if(masks[0][0][a])
        for(int b=0;b<7;++b)if(masks[0][1][b]) {
            int action=ec(7,a,b);
            oldActions[oldCount++]=action;
            M* pair=oldPredictions[action];
            da(CU,PL->o,0,action,pair);
            po(CU,pair,expectedOwn);
            oldPriors[action]=-10;
        }
    for(int i=0;i<PL->k[0];++i) {
        const A& row=PL->c[0][i];
        oldPriors[row.a]=logf((1.f+row.N)/(1.f+PL->n));
    }
}
