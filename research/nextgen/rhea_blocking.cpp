// Alternative reply in the second rollout. Roles are recomputed after every physics step.
void blockingReply(const G& game, const N& node, M moves[4]) {
    int id=node.o[3];
    const P& defender=game.匊[id];
    const P& runner=game.匊[node.o[0]];
    if(defender.a<0 || moves[id].匽==剘) return;

    auto gate=剗.劊[runner.冺];
    auto toGate=gate-匍(runner);
    auto separation=匍(runner)-匍(defender);
    auto relativeSpeed=危(runner)-危(defender);
    double closing=-凐(separation,relativeSpeed);
    double closest=std::clamp(closing/std::max(1.,凰(relativeSpeed)),0.,3.);
    auto aim=separation;
    if(closing>0 && 凰(separation)<3000.*3000. &&
       凰(separation+relativeSpeed*closest)<1150.*1150.) {
        // Contest a crossing line while compensating for the defender's own drift.
        aim=separation+relativeSpeed*std::max(1.,closest);
    } else if(凰(toGate)<4500.*4500. && 凰(gate-匍(defender))<2200.*2200. &&
              凰(gate-匍(defender))<凰(toGate)) {
        // Occupy the approach side of the gate, and coast when already on station.
        aim=gate-出(toGate)*400.-匍(defender)-危(defender)*2.;
    } else return;
    if(凰(aim)<1.) return;
    double angle=凄(bearing(defender),冾(aim.y,aim.x));
    int power=(凰(aim)<250.*250. || fabs(angle)>1.57) ? 0 : 200;
    moves[id]=勡(defender,aim,power);
}
