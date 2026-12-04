// Improve the alternative defender reply only when it delays a plausible approach.
double interceptDelay(const G& state, int progress) {
    if(state.劝 && state.卷==1) return 100.;
    if(teamProgress(state)>progress) return 0.;
    return 1.+remainingGateTurns(state);
}

void blockingReply(const G& game, const N& node, M moves[4]) {
    const int id=node.o[3];
    const P& defender=game.匊[id];
    if(defender.a<0 || moves[id].匽<0) return;

    const int progress=teamProgress(game);
    bool nearby=false;
    for(int i=0;i<2;++i) {
        const P& runner=game.匊[i];
        if(runner.冽<progress) continue;
        auto offset=匍(runner)-匍(defender);
        auto drift=危(runner)-危(defender);
        double closest=std::clamp(-凐(offset,drift)/std::max(1.,凰(drift)),0.,1.5);
        nearby |= 凰(offset+drift*closest)<1500.*1500.;
    }
    if(!nearby) return;

    // Predict our approach with the same policy seen by the opponent at this state.
    // The reply never sees the trial's hidden steering and thrust.
    M expected[4];
    劓(game,node.o,0,node.c[0][0].a,expected);
    expected[2]=moves[2];
    expected[3]=moves[3];
    G original=game;
    original.匮(expected);
    const int enemyProgress=std::max(original.匊[2].冽,original.匊[3].冽);
    double best=interceptDelay(original,progress)+.6;
    for(int turn : {-1,0,1}) {
        for(int power : {0,200,剘}) {
            if(power!=0 && defender.匫) continue;
            M alternative=emitControl(defender,{float(turn*刷),power});
            expected[id]=alternative;
            G trial=game;
            trial.匮(expected);
            if((trial.劝 && trial.卷!=1) ||
               std::max(trial.匊[2].冽,trial.匊[3].冽)<enemyProgress) continue;
            double delay=interceptDelay(trial,progress)-(power==剘?.75:0.);
            if(delay>best) { best=delay; moves[id]=alternative; }
        }
    }
}
