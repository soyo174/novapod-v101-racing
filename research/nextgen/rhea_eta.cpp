// Target the next increase in team race progress. Either car can take the lead.
int teamProgress(const G& game) {
    return std::max(game.匊[0].冽,game.匊[1].冽);
}
double remainingGateTurns(const G& game) {
    int progress=teamProgress(game);
    double best=1e9;
    for(int p=0;p<2;++p) {
        if(game.匊[p].冽==progress)
            best=std::min(best,凳(剗,game.匊[p]));
    }
    return best;
}
static int initialProgress;
static double initialGateTurns;
float withGateTime(float value, const G& last, int crossedAt) {
    double arrival=crossedAt ? double(crossedAt) : horizon+remainingGateTurns(last);
    double gain=std::clamp(initialGateTurns-arrival,-8.,8.);
    // Keep non-terminal values inside the original win/loss scale.
    return float(.8*value+.025*gain);
}
