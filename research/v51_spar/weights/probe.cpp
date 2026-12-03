// Append after the unchanged SB source with SB_NO_MAIN. Inputs are referee world snapshots.
int main(int argc, char** argv) {
    using namespace sb;
    if ((argc != 2 && argc != 3) || !NET.load(NN_WEIGHTS) || NET.vh > 128 || !(NET.fl & 1)) return 1;
    std::FILE* file = std::fopen(argv[1], "wb");
    if (!file) return 2;
    auto* reference=argc==3 ? std::fopen(argv[2],"wb") : nullptr;
    if (argc==3 && !reference) return 2;
    std::printf("%d %.9g %.9g", NET.vh, NET.vb, NET.ae);
    for (int j=0; j<NET.vh; ++j) std::printf(" %.9g", NET.v2[j]);
    std::puts("");
    int count, laps, coords[2*MAXCP], frames, decisions=0;
    while (std::scanf("%d%d",&count,&laps)==2) {
        if (count<2 || count>MAXCP) return 3;
        for (int j=0; j<2*count; ++j) if (std::scanf("%d",&coords[j]) != 1) return 3;
        TR.init(laps,count,coords);
        if (std::scanf("%d",&frames)!=1) return 3;
        for (int t=0; t<frames; ++t) {
            Game g{};
            g.laps=laps; g.n=count; g.total=laps*count;
            for (int j=0; j<count; ++j) {g.cx[j]=coords[2*j];g.cy[j]=coords[2*j+1];}
            if (std::scanf("%d%d%d",&g.turn,&g.timer[0],&g.timer[1])!=3) return 3;
            for (auto &p:g.pod) {
                int heading, shield, boost;
                if (std::scanf("%lf%lf%lf%lf%d%d%d%d%d",&p.x,&p.y,&p.vx,&p.vy,
                           &heading,&p.next,&p.passed,&shield,&boost)!=9) return 3;
                set_heading(p,heading); p.scd=shield; p.boost=boost;
            }
            for (int team=0; team<2; ++team) {
                g.sums[team]=g.pod[2*team].passed+g.pod[2*team+1].passed;
                if (!g.sums[team]) g.timer[team]=std::max(0,g.timer[team]-1);
            }
            for (int team=0; team<2; ++team) {
                alignas(64) float obs[OD], scores[30], value, row[132];
                xf(g,team,obs);
                NET.forward(obs,scores,&value);
                if (reference && decisions%97==0) {
                    if (std::fwrite(obs,sizeof(float),NET.ni,reference)!=size_t(NET.ni) ||
                        std::fwrite(scores,sizeof(float),30,reference)!=30 ||
                        std::fwrite(&value,sizeof(float),1,reference)!=1) return 4;
                }
                row[0]=value; row[1]=obs[NET.ei];
                row[2]=NET.vb+NET.ae*row[1]+nn::vd(NET.ap[2],NET.v2,NET.vh);
                if (std::abs(std::tanh(row[2])-value)>1e-6f) return 5;
                for (int j=0; j<NET.vh; ++j) {
                    float a=NET.ap[2][j];
                    row[3+j]=std::max(a,.1f*a);
                }
                if (std::fwrite(row,sizeof(float),3+NET.vh,file) != size_t(3+NET.vh)) return 4;
                ++decisions;
            }
        }
    }
    if (std::fclose(file) || !decisions) return 4;
    if (reference && std::fclose(reference)) return 4;
    std::fprintf(stderr,"%d positions\n",decisions);
}
