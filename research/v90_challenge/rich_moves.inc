// Extra maneuvers enter the ordinary four-pod tree. Every successor keeps
// the collision impulse, shield lock, checkpoint clock and boost state.
static Cmd maneuver(const Track& track, const World& world, int id, int action) {
    if (action < 8) return zaK(world, id, action);
    const Pod& pod = world.pods[id];
    double heading = pod.angle;
    int power = 200;
    if (action < 16) {
        int kind = (action - 8) / 2;
        int sign = (action % 2) ? 1 : -1;
        heading += sign * (kind == 1 || kind == 2 ? 18 : 9) * RAD;
        const int powers[] = {200, -1, -2, 0};
        power = powers[kind];
    } else {
        const Vec gate = track.cp[pod.next];
        const Vec offset = gate - pod.p;
        bool intercept = action == 18 || action == 19 || action == 21;
        Vec direction;
        if (intercept) {
            int foe = (id < 2 ? 2 : 0);
            auto remaining = [&](int i) {
                const Pod& rival = world.pods[i];
                return (track.cp[rival.next] - rival.p).norm() - 16000 * rival.passed;
            };
            if (remaining(foe + 1) < remaining(foe)) ++foe;
            const Pod& rival = world.pods[foe];
            double ticks = clampd((rival.p - pod.p).norm() / 950.0, 1.0, 5.5);
            Vec movement = rival.v * ticks + zaj(rival.angle) * (world.tick ? 170.0 : 850.0);
            direction = rival.p + movement - pod.p - pod.v * 1.7;
        } else {
            double distance = offset.norm();
            bool coasting = distance < 3400 && pod.v.dot(offset) > 0 &&
                            zbR(pod.p, pod.v, gate, 2.65) < 500.0 * 500.0;
            Vec target = coasting ? track.cp[(pod.next + 1) % track.n] :
                                    gate + track.za8[pod.next] * std::min(410.0, distance * 0.12);
            direction = target - pod.p - pod.v * (coasting ? 2.0 : 2.65);
        }
        if (direction.norm2() > 1) heading = bearing(direction);
        if (world.tick) heading = pod.angle + clampd(wrap(heading-pod.angle), -zbm, zbm);
        if (action == 17) power = 0;
        if (action == 19) power = -1;
        if (action == 20 || action == 21) power = -2;
    }
    return zae(pod, wrap(heading), pod.shield && power >= 0 ? 0 : power);
}
