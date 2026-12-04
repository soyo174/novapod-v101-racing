// Appended after the V105.1 observation tracker in place of the decision loop.
    勯::batch4::Rows views;
    int order[4];
    rootViews(分, views, order);
    float policy[2][4][98], value[2][4];
    for (int withPolicy = 0; withPolicy <= 1; ++withPolicy) {
        auto run = [&](int method) {
            auto* head = withPolicy ? policy[method] : nullptr;
            if (method) 勯::batch4::evaluate(NET, views, head, value[1]);
            else for (int b = 0; b < 4; ++b)
                NET.劻(views.data[b], head ? head[b] : nullptr, &value[0][b]);
            asm volatile("" : : "r"(value), "r"(policy) : "memory");
        };
        run(0);
        run(1);
        if (memcmp(value[0], value[1], sizeof(value[0])) ||
            (withPolicy && memcmp(policy[0], policy[1], sizeof(policy[0])))) {
            fprintf(stderr, "different output on turn %d, policy=%d\n", n, withPolicy);
            return 4;
        }
        for (int rep = 0; rep < 4; ++rep) {
            long long ns[2];
            for (int pos = 0; pos < 2; ++pos) {
                int method = (rep + n + pos) % 2;
                auto start = std::chrono::steady_clock::now();
                for (int repeat = 0; repeat < 16; ++repeat) run(method);
                ns[method] = std::chrono::duration_cast<std::chrono::nanoseconds>(
                    std::chrono::steady_clock::now() - start).count();
            }
            printf("%d %d %d %lld %lld\n", n, withPolicy, rep, ns[0], ns[1]);
        }
    }
    for (auto& command : 剉)
        if (scanf("%lf%lf%d", &command.卅, &command.卆, &command.匽) != 3) return 3;
}}
