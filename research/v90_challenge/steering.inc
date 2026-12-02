// Pick the middle steering angle from the exit line or interception line.
// The hard-left and hard-right actions retain their full 18-degree travel.
int trim(const Track& track, int id, int heading) const {
    const Pod& pod = pods[id];
    const Pod& mate = pods[id ^ 1];
    auto distance = [&](const Pod& racer) { return (track.cp[racer.next] - racer.p).norm2(); };
    auto leads = [&](const Pod& a, const Pod& b) {
        return a.passed != b.passed ? a.passed > b.passed : distance(a) < distance(b);
    };
    Vec target = track.cp[pod.next] + track.za8[pod.next] * 360.0;
    double drift = 2.45;
    if (leads(mate, pod)) {
        int foe = id < 2 ? 2 : 0;
        if (leads(pods[foe+1], pods[foe])) ++foe;
        const Pod& leader = pods[foe];
        if ((pod.p-leader.p).norm2() < 4700.0*4700.0) {
            target = leader.p + leader.v * 2.8;
            drift = 1.7;
        } else if (distance(pod) < 1900.0*1900.0) {
            return 0;
        }
    } else {
        Vec toGate = track.cp[pod.next] - pod.p;
        double coasting = pod.v.norm2();
        if (coasting > 1) {
            double ticks = clampd(toGate.dot(pod.v)/coasting, 0.0, 2.6);
            if (ticks > 0 && (toGate - pod.v*ticks).norm2() < 480.0*480.0)
                target = track.cp[(pod.next+1)%track.n];
        }
    }
    Vec desired = target - pod.p - pod.v * drift;
    const Vec forward = zbM[heading*10];
    double lateral = forward.cross(desired), along = std::max(120.0, forward.dot(desired));
    return int(std::round(clampd(57.29578*lateral/along, -TRIM_DEGREES, TRIM_DEGREES)));
}
