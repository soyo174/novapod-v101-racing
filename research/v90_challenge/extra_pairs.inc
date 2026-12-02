bool included[25][25]{};
std::array<std::pair<U8,U8>,192> pairs{};
int pairCount=0;
Cmd commands[2][25];
int proxy[2][25], canonical[2][25];
bool legal[2][25]{};
for(int side=0;side<2;++side){
    int id=2+side;
    const Pod& pod=world.pods[id];
    for(int action=0;action<25;++action){
        auto move=maneuver(track,world,id,action);
        commands[side][action]=move;
        bool allowed=action<8?zaL(world,id,action):
            (move.power==-2?pod.boost&&!pod.shield:move.power==-1?zaL(world,id,6):true);
        legal[side][action]=allowed;
        canonical[side][action]=action;
        for(int prev=0;prev<action&&allowed;++prev){
            const auto& prior=commands[side][prev];
            if(legal[side][prev]&&prior.power==move.power&&(prior.target-move.target).norm2()<36.0){
                canonical[side][action]=canonical[side][prev];break;
            }
        }
        if(action<8){proxy[side][action]=action;continue;}
        int nearest=0;double lowest=1e100;
        for(int j=0;j<8;++j){
            if(!legal[side][j])continue;
            const auto& ref=commands[side][j];
            double cost=(move.target-ref.target).norm2();
            if(move.power!=ref.power)cost+=(move.power<0||ref.power<0)?1e12:1.7e7;
            if(cost<lowest){lowest=cost;nearest=j;}
        }
        proxy[side][action]=nearest;
    }
}
auto insert=[&](int a,int b){
    if(!legal[0][a]||!legal[1][b])return;
    a=canonical[0][a];b=canonical[1][b];
    if(included[a][b])return;
    included[a][b]=true;
    pairs[pairCount++]={U8(a),U8(b)};
};
for(int i=0;i<columns;++i)included[canonical[0][ours[i].ix[0]]][canonical[1][ours[i].ix[1]]]=true;
for(int a=0;a<8;++a)for(int b=0;b<8;++b)insert(a,b);
int leaders[2]={-1,-1};
for(int i=0;i<columns;++i){
    if(leaders[0]<0||ours[i].N>ours[leaders[0]].N){leaders[1]=leaders[0];leaders[0]=i;}
    else if(leaders[1]<0||ours[i].N>ours[leaders[1]].N)leaders[1]=i;
}
for(int index:leaders){
    if(index<0)continue;
    for(int action=8;action<25;++action){
        insert(action,ours[index].ix[1]);insert(ours[index].ix[0],action);
    }
}
insert(16,18);insert(18,16);insert(16,16);
