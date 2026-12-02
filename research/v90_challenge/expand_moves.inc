int ordinaryCount = k;
if (tm == 0 && dp <= 2) {
    const int anchors[] = {ps[0].a, ps[0].b};
    for (int side = 0; side < 2; ++side) {
        const int anchor = anchors[side];
        const Pod& pod = nw.pods[side];
        const Cmd base = zaK(nw, side, anchor);
        auto add = [&](int action, int proxy, float penalty) {
            if (k == zbG || !zaL(nw, side, proxy)) return;
            Cmd move = maneuver(Q, nw, side, action);
            if (move.power == base.power && (move.target - base.target).norm2() < 50000) return;
            int a = side ? anchors[0] : action;
            int b = side ? action : anchors[1];
            float prior = side ? lA[anchors[0]] + lB[proxy] : lA[proxy] + lB[anchors[1]];
            ps[k++] = {U8(a), U8(b), prior - penalty};
        };
        add(16, anchor, 0.85f);
        if (dp > 0) continue;
        add(17, anchor, 1.4f);
        add(8, 1, 1.05f);
        add(9, 5, 1.05f);
        if (zaL(nw, side, 6)) {
            add(10, 6, 0.7f);
            add(11, 6, 0.7f);
        }
        if (pod.boost && !pod.shield) add(20, 7, 0.75f);
        if (nw.tick == 0 && pod.boost) add(21, 7, 1.45f);
        add(18, anchor, 1.45f);
    }
}
