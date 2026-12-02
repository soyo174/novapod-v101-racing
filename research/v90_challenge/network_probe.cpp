// Compile with -DNOVAPOD_NN_LIB -include <standalone.cpp>.
#include <fstream>
int main(int argc, char** argv) {
    using namespace zaC;
    if (argc != 2) return 1;
    std::vector<std::array<float,zbg>> samples;
    Track track;
    while (std::cin >> track.n >> track.laps) {
        for (int i=0;i<track.n;++i) std::cin>>track.cp[i].x>>track.cp[i].y;
        track.prepare();
        int count;
        std::cin>>count;
        for (int t=0;t<count;++t) {
            World world;
            std::cin>>world.tick>>world.zak[0]>>world.zak[1];
            for (auto& pod:world.pods) {
                int degrees;
                std::cin>>pod.p.x>>pod.p.y>>pod.v.x>>pod.v.y>>degrees>>pod.next>>pod.passed>>pod.shield>>pod.boost;
                pod.angle=degrees<0?bearing(track.cp[pod.next]-pod.p):wrap(degrees*RAD);
            }
            for(int team=0;team<2;++team){
                int order[4];
                samples.emplace_back();
                zaI(track,world,team,samples.back().data(),order);
            }
        }
    }
    if(samples.empty())return 2;
    static zaD model;
    model.init();
    std::ofstream out(argv[1],std::ios::binary);
    float logits[zbj],value;
    for(const auto& obs:samples){
        model.zac(obs.data(),logits,value);
        out.write(reinterpret_cast<const char*>(logits),sizeof(logits));
        out.write(reinterpret_cast<const char*>(&value),sizeof(value));
    }
    out.close();
    std::vector<double> cycle;
    volatile double checksum=0;
    for(int repeat=0;repeat<9;++repeat){
        auto first=std::chrono::steady_clock::now();
        for(const auto& obs:samples){
            model.zac(obs.data(),logits,value);
            checksum+=value+logits[repeat%zbj];
        }
        cycle.push_back(std::chrono::duration<double,std::micro>(std::chrono::steady_clock::now()-first).count()/samples.size());
    }
    std::sort(cycle.begin(),cycle.end());
    std::cout<<samples.size()<<" "<<cycle[4]<<" "<<checksum<<"\n";
    return !out;
}
