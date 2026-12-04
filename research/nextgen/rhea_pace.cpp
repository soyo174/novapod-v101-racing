// Use the same remaining-course estimate as the policy's runner assignment.
double finishMargin(const G& game) {
    double ours=std::min(凴(剗,game.匊[0]),凴(剗,game.匊[1]));
    double theirs=std::min(凴(剗,game.匊[2]),凴(剗,game.匊[3]));
    return theirs-ours;
}

static double initialFinishMargin;
float withCoursePace(float value, const G& last, int crossedAt) {
    double arrival=crossedAt ? double(crossedAt) : horizon+remainingGateTurns(last);
    double gateGain=std::clamp(initialGateTurns-arrival,-8.,8.);
    double raceGain=std::clamp(finishMargin(last)-initialFinishMargin,-6.,6.);
    // Keep the whole nonterminal score smaller than a decisive finish.
    return float(.25*value+.025*gateGain+.08*raceGain);
}
