// During the response search, the second pair belongs to our actual team.
// Evaluate that team's own policy in one pass, including the value head.
float policy[30];
xf(g,1,f,o);
FW(f,policy,&X.v);
X.v=-X.v;
swap(o[0],o[2]);
swap(o[1],o[3]);
for(int role=0;role<2;++role) {
    int our=7*role, their=14+8*role;
    for(int a=0;a<7;++a) {
        l[our+a]=policy[their+K7[a]];
        l[their+K7[a]]=policy[our+a];
    }
    // Straight coasting is missing from the trained seven-action head.
    // Keep it legal, with a conservative prior from the two coasting turns.
    l[their+4]=mn(policy[our+3],policy[our+4])-.5f;
}
