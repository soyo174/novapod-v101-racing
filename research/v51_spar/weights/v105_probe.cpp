// Appended to the exact V105.1 ladder source with its own main renamed.
int main(int argc,char** argv) {
    using namespace 匪;
    if(argc!=2||!NET.load(NN_WEIGHTS)||NET.卭!=48||!(NET.劺&1)) return 1;
    FILE* file=fopen(argv[1],"wb");
    if(!file)return 2;
    constexpr float scale=1.06f;
    printf("%d %.9g %.9g",NET.卭,scale*NET.卪,scale*NET.剪);
    for(int j=0;j<NET.卭;++j)printf(" %.9g",scale*NET.卑[j]);
    puts("");
    int count,laps,coords[2*凔],frames;
    while(scanf("%d%d",&count,&laps)==2){
        if(count<2||count>凔||laps<1)return 3;
        for(int j=0;j<2*count;++j)if(scanf("%d",coords+j)!=1)return 3;
        剗.init(laps,count,coords);
        if(scanf("%d",&frames)!=1)return 3;
        for(int t=0;t<frames;++t){
            G race{};
            race.n=count;
            race.動=laps;
            race.十=laps*count;
            for(int j=0;j<count;++j){
                race.劍[j]=coords[2*j];
                race.劎[j]=coords[2*j+1];
            }
            if(scanf("%d%d%d",&race.卄,&race.凇[0],&race.凇[1])!=3)return 3;
            for(auto& pod:race.匊){
                int heading,shield,boost;
                if(scanf("%lf%lf%lf%lf%d%d%d%d%d",&pod.x,&pod.y,&pod.卲,&pod.即,
                         &heading,&pod.冺,&pod.冽,&shield,&boost)!=9)return 3;
                凂(pod,heading);
                pod.匫=shield;
                pod.凢=boost!=0;
            }
            for(int i=0;i<2;++i)race.准[i]=race.匊[2*i].冽+race.匊[2*i+1].冽;
            for(int team=0;team<2;++team){
                alignas(64) float features[剁],row[51];
                卻(race,team,features);
                NET.劻(features,nullptr,row);
                row[1]=features[NET.劭];
                row[2]=scale*(NET.卪+NET.剪*row[1]+勯::卫(NET.剭[2],NET.卑,NET.卭));
                if(fabsf(tanhf(row[2])-row[0])>1e-6f)return 4;
                for(int j=0;j<NET.卭;++j){
                    float h=NET.剭[2][j];
                    row[3+j]=std::max(h,.1f*h);
                }
                if(fwrite(row,sizeof(float),51,file)!=51)return 5;
            }
        }
    }
    return fclose(file)!=0;
}
