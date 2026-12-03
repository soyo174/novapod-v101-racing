// Compiled with the verified V6 attachment and its original policy network.
int main(int argc, char** argv) {
    using namespace sb;
    if (argc!=2 || !NET.load(NN_WEIGHTS) || NET.np<49 || NET.np>113) return 1;
    FILE* stream=fopen(argv[1],"wb");
    if (!stream) return 2;
    int count,laps,coordinates[2*MAXCP],frames;
    while (scanf("%d%d",&count,&laps)==2) {
        if (count<2 || count>MAXCP || laps<1) return 3;
        for (int i=0;i<2*count;++i) if (scanf("%d",&coordinates[i])!=1) return 3;
        TR.init(laps,count,coordinates);
        if (scanf("%d",&frames)!=1) return 3;
        for (int t=0;t<frames;++t) {
            G game{};
            game.n=count;game.laps=laps;game.total=count*laps;
            for (int i=0;i<count;++i) {
                game.cx[i]=coordinates[2*i];game.cy[i]=coordinates[2*i+1];
            }
            if (scanf("%d%d%d",&game.turn,&game.timer[0],&game.timer[1])!=3) return 3;
            for (auto& p:game.pod) {
                int angle,shield,boost;
                if (scanf("%lf%lf%lf%lf%d%d%d%d%d",&p.x,&p.y,&p.vx,&p.vy,&angle,&p.next,
                          &p.passed,&shield,&boost)!=9) return 3;
                set_heading(p,angle);p.scd=shield;p.boost=boost;
            }
            for (int i=0;i<2;++i)
                game.sums[i]=game.pod[2*i].passed+game.pod[2*i+1].passed;
            bool contact=false;
            for (int i=0;i<2;++i) for (int j=2;j<4;++j)
                contact|=v5_n2(pv(game.pod[i])-pv(game.pod[j]))<1850.*1850.;
            for (int team=0;team<2;++team) {
                if (team) {
                    for (int i=0;i<2;++i) std::swap(game.pod[i],game.pod[i+2]);
                    std::swap(game.timer[0],game.timer[1]);
                    std::swap(game.sums[0],game.sums[1]);
                }
                alignas(64) float features[OD],logits[113],row[50];
                int order[4];
                xf(game,0,features,order);
                const Y podOrder[4]={Y(order[0]),Y(order[1]),Y(order[2]),Y(order[3])};
                Y legal[2][2][8];
                lg(game,podOrder,legal);
                NET.forward(features,logits);
                row[0]=contact;
                for (int i=0;i<7;++i) for (int j=0;j<7;++j)
                    row[1+7*i+j]=legal[0][0][i] && legal[0][1][j]?logits[7*i+j]:-1e20f;
                if (fwrite(row,sizeof(float),50,stream)!=50) return 4;
            }
        }
    }
    return fclose(stream)!=0;
}
