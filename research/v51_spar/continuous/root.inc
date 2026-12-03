// Only the root holds dynamic commands. Every stored move is in physical pod order.
struct RootPair {
    int left, right;
    float score;
};

void widenRoot(int predicted, int alternate, int baseline, bool certain, int before[KM]) {
    N& root = *PL;
    const G& world = root.g;
    int rows=root.k[0], old=root.k[1];
    if (!rows || !old || root.id<0 || UN+64>=CN) return;
    double limit=ms()+(world.turn?5.5:70.);
    M moves[2][96], anchor[2][2], replies[2][2];
    int count[2]={};
    da(world,root.o,0,root.c[0][predicted].a,replies[0]);
    da(world,root.o,0,root.c[0][alternate].a,replies[1]);
    int strongest=baseline, samples=-1;
    for (int j=0; j<old; ++j) {
        int child=KD[root.id+predicted*old+j];
        if (child>0 && PL[child].n>samples) strongest=j,samples=PL[child].n;
    }
    da(world,root.o,1,root.c[1][baseline].a,anchor[0]);
    da(world,root.o,1,root.c[1][strongest].a,anchor[1]);
    int anchors[2][2], present[KM][2];
    bool shield[4];
    v5_sh_leg_all(world,shield);
    auto closeMove=[&](int side,const M& a,const M& b,double cosine,int tolerance) {
        if (a.TH!=b.TH && (a.TH<0||b.TH<0||abs(a.TH-b.TH)>tolerance)) return false;
        const P& p=world.PD[side+2];
        V2 x={a.tx-p.x,a.ty-p.y}, y={b.tx-p.x,b.ty-p.y};
        return DT(x,y)>cosine*sqrt(N2(x)*N2(y));
    };
    for (int side=0; side<2; ++side) {
        int id=side+2;
        const P& p=world.PD[id];
        const P& foe=world.PD[root.o[0]];
        V2 position=pv(p), velocity=vv(p), gate=CP[p.NX]-position, exit=TR.ex[p.NX];
        double axis=p.a<0?py_atan2(gate.y,gate.x):p.ar;
        auto put=[&](M m) {
            for (int i=0; i<count[side]; ++i)
                if (closeMove(side,m,moves[side][i],.999985,3)) return i;
            if (count[side]>=96) return 0;
            moves[side][count[side]]=m;
            return count[side]++;
        };
        auto add=[&](double angle,int thrust) {
            if (thrust==TB && (!p.BS||p.scd)) return;
            if (thrust==TS && !shield[id]) return;
            if (p.a>=0) angle=axis+CL(sa(axis,angle),-MR,MR);
            put(mk(p,{cos(angle),sin(angle)},thrust));
        };
        auto aim=[&](V2 direction,int thrust) {add(py_atan2(direction.y,direction.x),thrust);};
        for (int k=0; k<2; ++k) anchors[k][side]=put(anchor[k][side]);
        for (int j=0; j<old; ++j) {
            M pair[2];
            da(world,root.o,1,root.c[1][j].a,pair);
            present[j][side]=put(pair[side]);
        }
        V2 race=gate+exit*(world.total-p.PS>1?380.:0.);
        if (world.total-p.PS>1 && v5_co_cp(TR,p,3)) race=CP[(p.NX+1)%NP]-position;
        V2 predictedFoe=pv(foe)+vv(foe)*CL(v5_nm(pv(foe)-position)/900.,1.,4.5);
        V2 block=predictedFoe-position-velocity*1.6;
        V2 camp=CP[foe.NX]+v5_un(pv(foe)-CP[foe.NX])*380.-position-velocity*3.1;
        for (int power:{200,TB,TS,105}) {
            aim(race-velocity*2.6,power);
            aim(block,power);
        }
        aim(race-velocity*4.4,200);
        aim(race-velocity*2.6,0);
        aim(camp,int(CL(v5_nm(camp)*.42,0,200)));
        aim(camp,TS);
        for (int delta:{-9,9,-18,18,0}) {
            for (int power:{200,105,0,TS,TB}) add(axis+delta*DR,power);
        }
        if (!world.turn) {
            for (int delta:{-6,6,-14,14,-24,24,-38,38,-52,52,-74,74,-98,98}) {
                add(axis+delta*DR,TB);
                add(axis+delta*DR,200);
            }
            // Starting pods may point anywhere. Aim for either side of the predicted first collision.
            for (int enemy=0; enemy<2; ++enemy) {
                const P& other=world.PD[enemy];
                const M& command=replies[0][enemy];
                V2 dir=v5_un(V2{command.tx-other.x,command.ty-other.y});
                int power=command.TH==TB?650:mx(0,command.TH);
                V2 center=pv(other)+dir*(.85*power)-position;
                double heading=py_atan2(center.y,center.x);
                for (int delta:{0,-20,20,-39,39}) add(heading+delta*DR,TB);
            }
        }
    }
    bool seen[96][96]={};
    for (int j=0; j<old; ++j) seen[present[j][0]][present[j][1]]=true;
    RootPair proposals[420];
    int total=0, top[2][4], used[2]={};
    float quality[2][96];
    for (auto& list:quality) for (float& v:list) v=-9;
    auto value=[&](int a,int b,int reply,int depth) {
        alignas(64) float f[OD];
        M all[4]={replies[reply][0],replies[reply][1],moves[0][a],moves[1][b]};
        G g=world;
        g.step(all);
        float sum=0, weight=1;
        for (int ply=0; ; ++ply) {
            float q;
            if (g.done) {
                q=(g.winner==1)-(g.winner==0);
                return sum+weight*q;
            }
            if (ply==depth) {
                xf(g,1,f);
                FW(f,0,&q);
                return sum+weight*q;
            }
            int order[4];
            Y orientation[4], mask[2][2][8];
            float logits[30];
            xf(g,0,f,order);
            FW(f,logits,&q);
            sum-=.27f*weight*q;
            weight*=.73f;
            for (int i=0;i<4;++i) orientation[i]=order[i];
            lg(g,orientation,mask);
            int pair[2]={};
            for (int team=0;team<2;++team) for(int role=0;role<2;++role) {
                int head=14*team+(7+team)*role, best=0;
                for(int i=1;i<7+team;++i)
                    if(mask[team][role][i] && logits[head+i]>logits[head+best]) best=i;
                pair[team]=pair[team]*8+(team?best:K7[best]);
            }
            G next;
            stp(g,next,orientation,pair[0],pair[1]);
            g=next;
        }
    };
    auto test=[&](int a,int b,int side) {
        if (seen[a][b] || total>=420) return;
        seen[a][b]=true;
        float v=value(a,b,0,0);
        proposals[total++]={a,b,v};
        if (side>=0) {
            int idx=side?b:a;
            quality[side][idx]=mx(quality[side][idx],v);
        }
    };
    // Alternate the two pods so both receive candidates on a slow turn.
    for (int i=0; i<mx(count[0],count[1]); ++i) {
        if (!(i&3) && ms()>=limit) break;
        for (int k=0;k<2;++k) {
            if (i<count[0]) test(i,anchors[k][1],0);
            if (i<count[1]) test(anchors[k][0],i,1);
        }
    }
    for (int side=0;side<2;++side) {
        for (int q=0;q<4;++q) {
            int best=0;
            for (int i=1;i<count[side];++i) if(quality[side][i]>quality[side][best]) best=i;
            if (quality[side][best]<-2) break;
            top[side][used[side]++]=best;
            for (int i=0;i<count[side];++i)
                if(closeMove(side,moves[side][best],moves[side][i],.998,45)) quality[side][i]=-9;
        }
    }
    for (int i=0;i<used[0];++i) for(int j=0;j<used[1];++j)
        if(ms()<limit) test(top[0][i],top[1][j],-1);
    auto compare=[](const RootPair& a,const RootPair& b){return a.score>b.score;};
    sort(proposals,proposals+total,compare);
    int tested=0, shortlist=mn(total,world.turn?26:54);
    for (;tested<shortlist && ms()<limit;++tested) {
        RootPair& p=proposals[tested];
        float main=value(p.left,p.right,0,world.turn?2:3);
        float alt=predicted==alternate?main:value(p.left,p.right,1,world.turn?1:3);
        p.score=.14f*p.score+.86f*(main+(alt-main)*(certain?.14f:.27f));
    }
    if(tested) total=tested;
    sort(proposals,proposals+total,compare);
    int added=0;
    for (int i=0;i<total && added<mn(KM-old,world.turn?6:8);++i) {
        const RootPair& p=proposals[i];
        M pair[2]={moves[0][p.left],moves[1][p.right]};
        bool similar=false;
        for(int j=0;j<added;++j)
            if(closeMove(0,pair[0],wideMoves[j][0],.99905,42) &&
               closeMove(1,pair[1],wideMoves[j][1],.99905,42)) similar=true;
        if(similar) continue;
        for(int k=0;k<2;++k) wideMoves[added][k]=pair[k];
        root.c[1][old+added]={.26f,0,0,64+added};
        ++added;
    }
    int width=old+added, base=KU;
    if(!added || KU+rows*width>KC) return;
    KU+=rows*width;
    fill(KD+base,KD+KU,-1);
    for(int r=0;r<rows;++r)
        copy_n(KD+root.id+r*old,old,KD+base+r*width);
    root.k[1]=width;
    root.id=base;
    int visits=1;
    for(int j=0;j<old;++j) {
        A& act=root.c[1][j];
        int n=act.N;
        float avg=n?act.W/n:-root.v;
        auto conditional=[&](int r) {
            int child=KD[base+r*width+j];
            if(child<0) return avg;
            const N& branch=PL[child];
            float v=branch.v;
            for(int i=0;i<branch.k[0];++i) v+=branch.c[0][i].W;
            return -(branch.r+T.g*v/branch.n);
        };
        float p=conditional(predicted), a=conditional(alternate);
        act.N=mn(n,22);
        act.W=act.N*(.14f*avg+.86f*(p+(a-p)*(certain?.14f:.27f)));
        act.P*=.74f;
        visits+=act.N;
        before[j]=act.N;
    }
    for(int j=old;j<width;++j) root.c[1][j].P/=added;
    root.n=visits;
    for(int pass=0;pass<7;++pass)
        for(int j=old;j<width;++j) it(pass==2||pass==6?alternate:predicted,j);
}
