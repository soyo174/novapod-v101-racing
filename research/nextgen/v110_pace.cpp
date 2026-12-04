double nextLeadingGate(const G& game,int side){
    const P& a=game.匊[side*2];
    const P& b=game.匊[side*2+1];
    double first=a.冽>=b.冽?凳(剗,a):1e9;
    double second=b.冽>=a.冽?凳(剗,b):1e9;
    return std::min(first,second);
}

F paceValue(const G& game,F network){
    double ours=std::min(凴(剗,game.匊[0]),凴(剗,game.匊[1]));
    double theirs=std::min(凴(剗,game.匊[2]),凴(剗,game.匊[3]));
    double race=std::clamp(theirs-ours,-6.,6.);
    double gate=std::clamp(nextLeadingGate(game,1)-nextLeadingGate(game,0),-8.,8.);
    // This is an absolute state score so a reused child keeps the same value.
    return F(.25*network+.08*race+.025*gate);
}
