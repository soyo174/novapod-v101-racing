"""Evaluate legal curved shields, intermediate steering and partial thrust against predicted replies."""
from build_candidate import HERE, replace_once
from matrix_search import assemble as baseline


def assemble(original):
    source=baseline(original)
    maneuver=(HERE/"rich_moves.inc").read_text(encoding="utf-8")
    maneuver=replace_once(maneuver,"if (action < 8) return zaK(world, id, action);","""
    if (action < 8) return zaK(world,id,action);
    if (action >= 22) {
        Cmd move=zaK(world,id,1+2*(action-22));
        move.power=world.pods[id].shield?0:100;
        return move;
    }""")
    source=replace_once(source,"aW zaF{",maneuver+"\naW zaF{\nconst Track* layout=nullptr;")
    source=replace_once(source,"net=m;","net=m;layout=&Q;")
    start=source.index("Y zaz zaU ")
    end=source.index("Y A zaP",start)
    source=source[:start]+source[start:end].replace("zaK(","maneuver(*layout,")+source[end:]
    start=source.index("E(cw.aJ==0){")
    end=source.index("cw.step(Q,all);",start)
    new=source[start:end].replace("E(cw.aJ==0){","if(!cw.tick||a1.ix[0]>=8||a1.ix[1]>=8){").replace("zaK(","maneuver(Q,")
    source=source[:start]+new+source[end:]
    start=source.index("bool included[8][8]{};")
    end=source.index("struct Proposed",start)
    source=source[:start]+(HERE/"extra_pairs.inc").read_text(encoding="utf-8")+"\n"+source[end:]
    source=replace_once(source,"std::array<Proposed, 64>","std::array<Proposed, 192>")
    start=source.index("    for (int a = 0; a < 8; ++a)")
    end=source.index("            if (std::chrono::steady_clock",start)
    source=source[:start]+"for(int idx=0;idx<pairCount;++idx){int a=pairs[idx].first,b=pairs[idx].second;\n"+source[end:]
    start=source.index("                if (world.tick) next.zbP")
    end=source.index("                int result = next.winner",start)
    source=source[:start]+"""
                if(world.tick && a<8 && b<8)next.zbP(track,moves);
                else{
                    Cmd all[4]={zaK(world,0,moves[0]),zaK(world,1,moves[1]),commands[0][a],commands[1][b]};
                    next.step(track,all);
                }
"""+source[end:]
    source=replace_once(source,"probabilities[2*zbk+a] + probabilities[3*zbk+b]",
                        "probabilities[2*zbk+proxy[0][a]] + probabilities[3*zbk+proxy[1][b]]")
    source=replace_once(source,"        }\n    }\n    std::sort(proposals.begin()", "    }\n    std::sort(proposals.begin()")
    return source


def guarded(original):
    source = assemble(original)
    start = 'const auto predictionEnd=t0+chrono::microseconds(long(bud*490));'
    source = replace_once(source, start, '''
zaz Z{};
if (!mc.pl[0].k[0] || !mc.pl[0].k[1]) {
    // A live referee input can follow a terminal estimate by the opponent model.
    // Provide two legal gate-seeking commands without dereferencing the empty root.
    for (int i = 0; i < 2; ++i) Z[i] = maneuver(Q, w, 2+i, 16);
} else {
''' + start)
    return replace_once(source, 'zaz Z=mc.zaU(0,ownTeam,chosen);',
                        'Z=mc.zaU(0,ownTeam,chosen);\n}')
