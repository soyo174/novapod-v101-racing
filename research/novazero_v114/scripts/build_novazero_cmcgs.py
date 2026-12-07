import os
"""Build novazero_cmcgs.exe: Path B CMCGS (4-Step Continuous Physics Trajectory CEM +
Adversarial Root Injection into Simultaneous Nash MCTS) vs Pure Discrete MCTS 10-Thread Arena!
Measures STRICT equal-eval AND exact wall-clock ms/turn parity on holdout20 & base25.
"""
import subprocess
from pathlib import Path

ZIG = Path(os.environ.get("ZIG_EXE", "zig"))
OUT = Path(os.environ.get("NOVAZERO_WORK", Path(__file__).resolve().parents[1]))

cpp_code = r'''
#include "mpr_net_and_physics.hpp"
#include <atomic>
#include <chrono>
#include <cmath>
#include <fstream>
#include <mutex>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

using namespace 勣;
using namespace std;

static constexpr int AR_KEEP7[7] = {0, 1, 2, 3, 5, 6, 7};
static constexpr int AR_FLIP7[7] = {2, 1, 0, 4, 3, 5, 6};
static constexpr int AR_MAX_NODES = 16384;
static constexpr int AR_MAX_EDGES = 16384 * 16;
static constexpr int AR_MAX_ARMS  = 15; // up to 10 discrete + up to 3-4 continuous CEM arms!
static constexpr float AR_TEMP_PRIOR = 1.25f;
static constexpr float AR_PUCT_ROOT  = 0.95f;
static constexpr float AR_PUCT_INT   = 0.55f;
static constexpr float AR_FPU        = 0.04f;
static constexpr float AR_GAMMA      = 0.997f;
static constexpr int CEM_H           = 4;
static constexpr int CEM_POP         = 40;
static constexpr int CEM_GENS        = 8;
static constexpr int CEM_ELITES      = 6;

struct BaseMap { int n; int xy[12]; };
static const BaseMap OFFICIAL_MAPS[13] = {
    {4, {12460,1350, 10540,5980, 3580,5180, 13580,7600}},
    {5, {3600,5280, 13840,5080, 10680,2280, 8700,7460, 7200,2160}},
    {6, {4560,2180, 7350,4940, 3320,7230, 14580,7700, 10560,5060, 13100,2320}},
    {3, {5010,5260, 11480,6080, 9100,1840}},
    {4, {14660,1410, 3450,7220, 9420,7240, 5970,4240}},
    {4, {3640,4420, 8000,7900, 13300,5540, 9560,1400}},
    {4, {4100,7420, 13500,2340, 12940,7220, 5640,2580}},
    {6, {14520,7780, 6320,4290, 7800,860, 7660,5970, 3140,7540, 9520,4380}},
    {4, {10040,5970, 13920,1940, 8020,3260, 2670,7020}},
    {3, {7500,6940, 6000,5360, 11300,2820}},
    {5, {4060,4660, 13040,1900, 6560,7840, 7480,1360, 12700,7100}},
    {6, {3020,5190, 6280,7760, 14100,7760, 13880,1220, 10240,4920, 6100,2200}},
    {4, {10323,3366, 11203,5425, 7259,6656, 5425,2838}},
};

struct Rng64 {
    uint64_t s = 0x123456789ABCDEFULL;
    inline uint64_t next() { uint64_t x = s; x ^= x << 13; x ^= x >> 7; x ^= x << 17; return s = x; }
    inline float uf() { return (next() >> 40) * (1.0f / 16777216.0f); }
    inline float gauss() {
        // Fast Irwin-Hall / Box-Muller normal(0,1)
        float u1 = max(1e-6f, uf()), u2 = uf();
        return sqrtf(-2.0f * logf(u1)) * cosf(6.2831853f * u2);
    }
};

static inline int java_next_int(uint64_t& rng, int64_t bound) {
    constexpr uint64_t mult = 0x5DEECE66DULL, mask = (1ULL << 48) - 1;
    for (;;) {
        rng = (rng * mult + 0xBULL) & mask;
        int64_t bits = (int64_t)(rng >> 17);
        if ((bound & (bound - 1)) == 0) return (int)((bound * bits) >> 31);
        int64_t val = bits % bound;
        if (bits - val + bound - 1 < (1LL << 31)) return (int)val;
    }
}

static inline void flip_game_pov(const 刢& src, 刢& dst) {
    dst = src;
    swap(dst.匊[0], dst.匊[2]); swap(dst.匊[1], dst.匊[3]);
    swap(dst.凇[0], dst.凇[1]); swap(dst.准[0], dst.准[1]);
    swap(dst.冼[0], dst.冼[2]); swap(dst.冼[1], dst.冼[3]);
    swap(dst.冻[0], dst.冻[2]); swap(dst.冻[1], dst.冻[3]);
    swap(dst.凧[0], dst.凧[2]); swap(dst.凧[1], dst.凧[3]);
    if (dst.卷 == 0) dst.卷 = 1; else if (dst.卷 == 1) dst.卷 = 0;
}

static inline Move make_cont_move(const 凜& tr, const 剋& p, double da_rad, int thr) {
    bool f = (p.a < 0.0);
    double base_h = f ? 冾(tr.劊[p.冺].y - p.y, tr.劊[p.冺].x - p.x) : p.剮;
    if (!f) {
        if (da_rad > 凕 - 1e-6) da_rad = 19.0 * 凒;
        else if (da_rad < -凕 + 1e-6) da_rad = -19.0 * 凒;
    }
    double h = 击(base_h + da_rad);
    int u = thr;
    if (u == 凚) { /* SHIELD */ }
    else if (u == 凙) { u = (!p.匫 && p.凢) ? 凙 : (p.匫 ? 0 : 200); }
    else { u = p.匫 ? 0 : max(0, min(200, u)); }
    return {floor(p.x + 勣::cos(h) * 1e5 + 0.5),
            floor(p.y + 勣::sin(h) * 1e5 + 0.5), u};
}

static inline void decode_pair_moves(const 凜& tr, const 刢& g, const uint8_t* o, int side, int a,
                                     const Move custom_mv[4][2], const float custom_t1_da[4][2],
                                     const float custom_t1_th[4][2], Move out[2]) {
    if (side == 0 && a >= 64) {
        if (a < 68) {
            out[0] = custom_mv[a - 64][0];
            out[1] = custom_mv[a - 64][1];
        } else {
            int idx = a - 68;
            for (int p = 0; p < 2; ++p)
                out[p] = make_cont_move(tr, g.匊[p], (double)custom_t1_da[idx][p] * 凒, (int)roundf(custom_t1_th[idx][p]));
        }
        return;
    }
    for (int k = 0; k < 2; ++k) {
        int p = o[2 * side + k];
        int act = k ? (a & 7) : (a >> 3);
        double h = 0.0;
        int u = 凷(tr, g, p, o[2 - 2 * side], !k, act, h);
        if (g.匊[p].a >= 0 && act >= 0 && act < 6) {
            double dh = 凄(g.匊[p].剮, h);
            if (fabs(dh) > 凕 - 1e-6) h = 击(g.匊[p].剮 + (dh > 0 ? 19.0 * 凒 : -19.0 * 凒));
        }
        out[p & 1] = {floor(g.匊[p].x + 勣::cos(h) * 1e5 + 0.5),
                      floor(g.匊[p].y + 勣::sin(h) * 1e5 + 0.5), u};
    }
}

static inline bool move_to_dath(const 凜& tr, const 剋& p, const Move& m, float& da_deg, float& th, int& sp) {
    bool f = (p.a < 0.0);
    double base_h = f ? 冾(tr.劊[p.冺].y - p.y, tr.劊[p.冺].x - p.x) : p.剮;
    double h = 冾(m.卆 - p.y, m.卅 - p.x);
    double dh = 凄(base_h, h);
    if (!f) dh = max(-凕, min(凕, dh));
    da_deg = (float)(dh / 凒);
    if (m.匽 == 凚) { sp = 1; th = 0.0f; }
    else if (m.匽 == 凙) { sp = 2; th = 200.0f; }
    else { sp = 0; th = (float)max(0, min(200, m.匽)); }
    return true;
}

static inline bool moves_close(const 剋& p, const Move& a, const Move& b) {
    if ((a.匽 == 凚) != (b.匽 == 凚)) return false;
    if ((a.匽 == 凙) != (b.匽 == 凙)) return false;
    if (a.匽 >= 0 && b.匽 >= 0 && abs(a.匽 - b.匽) > 12) return false;
    double ha = 冾(a.卆 - p.y, a.卅 - p.x), hb = 冾(b.卆 - p.y, b.卅 - p.x);
    if (p.a >= 0) {
        double da = max(-凕, min(凕, 凄(p.剮, ha)));
        double db = max(-凕, min(凕, 凄(p.剮, hb)));
        return fabs(da - db) < 0.9 * 凒;
    }
    return fabs(凄(ha, hb)) < 1.5 * 凒;
}

struct ArArm { float P, W; int N, a; };
struct ArNode {
    刢 g;
    float r, v;
    int n, edge_off;
    uint8_t k[2], term, o[4];
    ArArm c[2][AR_MAX_ARMS];
};

struct CemTraj {
    float da[CEM_H][2]; // degrees
    float th[CEM_H][2]; // [0, 200]
    int sp0[2];         // t=0 special: 0=thrust, 1=SHIELD, 2=BOOST
    float score;
};

struct BotAgent {
    勯::Net net;
    std::vector<ArNode> nodes;
    std::vector<int> edges;
    int n_nodes = 0, n_edges = 0;
    Move custom_mv[4][2];
    float custom_t1_da[4][2] = {};
    float custom_t1_th[4][2] = {};
    int n_custom = 0;
    Rng64 rng;
    bool use_cmcgs = false;
    bool use_d1_cont = false;
    float cem_share = 0.14f;
    float cem_margin = 0.004f;
    // Diagnostics
    uint64_t stat_turns = 0, stat_inj_turns = 0, stat_pick_turns = 0, stat_evals = 0;
    double stat_ms = 0.0;

    BotAgent() : nodes(AR_MAX_NODES), edges(AR_MAX_EDGES) {}

    inline bool step_node(const 凜& tr, const 刢& in_g, 刢& out_g, const uint8_t* o, int a0, int a1) const {
        out_g = in_g;
        Move mv[4];
        decode_pair_moves(tr, in_g, o, 0, a0, custom_mv, custom_t1_da, custom_t1_th, mv);
        decode_pair_moves(tr, in_g, o, 1, a1, custom_mv, custom_t1_da, custom_t1_th, mv + 2);
        return out_g.匮(mv);
    }

    inline int select_arm(const ArNode& X, int side, float q) const {
        const ArArm* c = X.c[side];
        int k = X.k[side], best = 0;
        float fpu = (side ? -X.v : X.v) - AR_FPU, best_s = -1e30f;
        for (int i = 0; i < k; ++i) {
            float s = c[i].N ? (c[i].W / c[i].N + q * c[i].P / (1 + c[i].N)) : (fpu + q * c[i].P);
            if (s > best_s) { best_s = s; best = i; }
        }
        return best;
    }

    void expand(ArNode& X, int d, const float* own49, const float* opp_raw, bool opp_is_49) {
        uint8_t mask[2][2][8]; bool sh[4]; 凹(X.g, sh);
        for (int k = 0; k < 2; ++k) {
            凶(X.g.匊[X.o[k]], sh[X.o[k]], mask[0][k]);
            凶(X.g.匊[X.o[2 + k]], sh[X.o[2 + k]], mask[1][k]);
        }
        int cap = (d == 0) ? 10 : 4;
        for (int side = 0; side < 2; ++side) {
            int acts[49], na = 0;
            float sc[49], mx = -1e30f;
            for (int a = 0; a < 7; ++a) {
                int a8 = AR_KEEP7[a];
                if (!mask[side][0][a8]) continue;
                for (int b = 0; b < 7; ++b) {
                    int b8 = AR_KEEP7[b];
                    if (!mask[side][1][b8]) continue;
                    float z = (side == 0) ? own49[7 * a + b]
                                          : (opp_is_49 ? opp_raw[7 * a + b] : (opp_raw[a8] + opp_raw[8 + b8]));
                    acts[na] = (a8 << 3) | b8; sc[na] = z;
                    if (z > mx) mx = z;
                    ++na;
                }
            }
            if (na == 0) { X.k[side] = 0; continue; }
            int K = min(cap, na);
            int idx[49]; for (int i = 0; i < na; ++i) idx[i] = i;
            partial_sort(idx, idx + K, idx + na, [&](int u, int v){ return sc[u] > sc[v]; });

            if (d > 0 && K == 4) {
                bool s0 = mask[side][0][6] != 0, s1 = mask[side][1][6] != 0;
                if (s0 || s1) {
                    auto has_sh = [&](int pod, int up) {
                        for (int i = 0; i < up; ++i) if ((pod == 0 ? (acts[idx[i]] >> 3) : (acts[idx[i]] & 7)) == 6) return true;
                        return false;
                    };
                    bool ok0 = !s0 || has_sh(0, K), ok1 = !s1 || has_sh(1, K);
                    if (!ok0 || !ok1) {
                        auto best_sh = [&](int pod) {
                            int bi = -1;
                            for (int i = K; i < na; ++i)
                                if ((pod == 0 ? (acts[idx[i]] >> 3) : (acts[idx[i]] & 7)) == 6)
                                    if (bi < 0 || sc[idx[i]] > sc[idx[bi]]) bi = i;
                            return bi;
                        };
                        if (!ok0 && !ok1) {
                            int b0 = best_sh(0), b1 = best_sh(1);
                            if (b0 >= 0) swap(idx[2], idx[b0]);
                            if (b1 >= 0 && b1 != b0) swap(idx[3], idx[b1]);
                        } else if (!ok0) {
                            int b0 = best_sh(0);
                            if (b0 >= 0) { int sl = (s1 && (acts[idx[3]] & 7) == 6 && !has_sh(1, 3)) ? 2 : 3; swap(idx[sl], idx[b0]); }
                        } else if (!ok1) {
                            int b1 = best_sh(1);
                            if (b1 >= 0) { int sl = (s0 && (acts[idx[3]] >> 3) == 6 && !has_sh(0, 3)) ? 2 : 3; swap(idx[sl], idx[b1]); }
                        }
                    }
                }
            }
            float sum_p = 0.0f, inv_t = 1.0f / AR_TEMP_PRIOR;
            for (int i = 0; i < K; ++i) {
                float p = expf((sc[idx[i]] - mx) * inv_t);
                X.c[side][i] = {p, 0.0f, 0, acts[idx[i]]};
                sum_p += p;
            }
            for (int i = 0; i < K; ++i) X.c[side][i].P /= sum_p;
            X.k[side] = (uint8_t)K;
        }
    }

    float eval_value_only(const 凜& tr, const 刢& g) {
        if (g.劝) return (g.卷 == 刐) ? 0.0f : (g.卷 ? -1.0f : 1.0f);
        if (min(g.凇[0], g.凇[1]) <= 22) {
            int a = (min(凳(tr, g.匊[0]), 凳(tr, g.匊[1])) > g.凇[0]);
            int b = (min(凳(tr, g.匊[2]), 凳(tr, g.匊[3])) > g.凇[1]);
            if (a | b) return 0.98f * (a != b ? (float)(b - a) : (float)((g.凇[0] > g.凇[1]) - (g.凇[0] < g.凇[1])));
        }
        alignas(64) float f[256];
        float v = 0.0f;
        凑(tr, g, 0, f);
        net.劻(f, nullptr, &v);
        ++stat_evals;
        return v;
    }

    float eval_node(const 凜& tr, ArNode& X, int d) {
        if (X.term) { X.v = 0.0f; X.k[0] = X.k[1] = 0; return 0.0f; }
        alignas(64) float f[256];
        float l[98] = {}, lo[98] = {};
        int o_tmp[4] = {};
        bool is98 = (net.勰 == 98);
        if (d == 0) {
            float s = 0.0f, v = 0.0f;
            凑(tr, X.g, 0, f, o_tmp);
            for (int m = 0; m < 2; ++m) {
                if (m) 凯(f);
                float t[98]; net.劻(f, t, &v); s += v; ++stat_evals;
                for (int a = 0; a < 7; ++a) for (int b = 0; b < 7; ++b)
                    l[7 * a + b] += t[7 * (m ? AR_FLIP7[a] : a) + (m ? AR_FLIP7[b] : b)];
            }
            凑(tr, X.g, 1, f);
            for (int m = 0; m < 2; ++m) {
                if (m) 凯(f);
                float t[98]; net.劻(f, t, &v); s -= v; ++stat_evals;
                for (int a = 0; a < 7; ++a) for (int b = 0; b < 7; ++b)
                    lo[7 * a + b] += t[7 * (m ? AR_FLIP7[a] : a) + (m ? AR_FLIP7[b] : b)];
            }
            X.v = s * 0.25f;
            for (int i = 0; i < 49; ++i) { l[i] *= 0.5f; lo[i] *= 0.5f; }
            for (int k = 0; k < 4; ++k) X.o[k] = (uint8_t)o_tmp[k];
            if (min(X.g.凇[0], X.g.凇[1]) <= 22) {
                int a = (min(凳(tr, X.g.匊[0]), 凳(tr, X.g.匊[1])) > X.g.凇[0]);
                int b = (min(凳(tr, X.g.匊[2]), 凳(tr, X.g.匊[3])) > X.g.凇[1]);
                if (a | b) X.v = 0.98f * (a != b ? (float)(b - a) : (float)((X.g.凇[0] > X.g.凇[1]) - (X.g.凇[0] < X.g.凇[1])));
            }
            expand(X, 0, l, lo, true);
            return X.v;
        }
        int pov = d & 1;
        凑(tr, X.g, pov, f, o_tmp);
        bool need_pol = (d == 1 || (d % 2 == 0));
        net.劻(f, need_pol ? l : nullptr, &X.v);
        ++stat_evals;
        if (pov == 1) { X.v = -X.v; swap(o_tmp[0], o_tmp[2]); swap(o_tmp[1], o_tmp[3]); }
        for (int k = 0; k < 4; ++k) X.o[k] = (uint8_t)o_tmp[k];
        if (min(X.g.凇[0], X.g.凇[1]) <= 22) {
            int a = (min(凳(tr, X.g.匊[0]), 凳(tr, X.g.匊[1])) > X.g.凇[0]);
            int b = (min(凳(tr, X.g.匊[2]), 凳(tr, X.g.匊[3])) > X.g.凇[1]);
            if (a | b) X.v = 0.98f * (a != b ? (float)(b - a) : (float)((X.g.凇[0] > X.g.凇[1]) - (X.g.凇[0] < X.g.凇[1])));
        }
        if (need_pol) {
            if (pov == 0) expand(X, d, l, l + 49, is98);
            else if (is98) expand(X, d, l + 49, l, true);
            else {
                float own49[49];
                for (int a = 0; a < 7; ++a) for (int b = 0; b < 7; ++b)
                    own49[7 * a + b] = l[49 + AR_KEEP7[a]] + l[49 + 8 + AR_KEEP7[b]];
                expand(X, d, own49, l, true);
            }
        } else {
            X.k[0] = X.k[1] = 0;
        }
        return X.v;
    }

    void mcts_iter(const 凜& tr) {
        int pn[64], pi[64], pj[64], d = 0, x = 0;
        float V = 0.0f;
        bool is98 = (net.勰 == 98);
        for (;;) {
            ArNode& X = nodes[x];
            if (d >= 48 || X.term) { V = X.v; break; }
            if (!X.k[0]) {
                alignas(64) float f[256]; float l[98];
                凑(tr, X.g, 0, f);
                net.劻(f, l, nullptr);
                ++stat_evals;
                expand(X, d, l, l + 49, is98);
            }
            if (!X.k[0] || !X.k[1]) { V = X.v; break; }
            float q = (d ? AR_PUCT_INT : AR_PUCT_ROOT) * sqrtf((float)max(1, X.n));
            int i = select_arm(X, 0, q), j = select_arm(X, 1, q);
            int kk = X.k[0] * X.k[1];
            if (X.edge_off < 0) {
                if (n_edges + kk > AR_MAX_EDGES) { V = X.v; break; }
                X.edge_off = n_edges; n_edges += kk;
                memset(edges.data() + X.edge_off, -1, kk * sizeof(int));
            }
            int eidx = X.edge_off + i * X.k[1] + j;
            pn[d] = x; pi[d] = i; pj[d] = j; ++d;
            if (edges[eidx] < 0) {
                if (n_nodes >= AR_MAX_NODES) { V = X.v; break; }
                int cid = n_nodes++;
                edges[eidx] = cid;
                ArNode& C = nodes[cid];
                C = {}; C.n = 1; C.edge_off = -1;
                C.term = step_node(tr, X.g, C.g, X.o, X.c[0][i].a, X.c[1][j].a) ? 1 : 0;
                if (C.term) {
                    C.v = 0.0f;
                    C.r = (C.g.卷 == 刐) ? 0.0f : (C.g.卷 ? -1.0f : 1.0f);
                    V = 0.0f;
                } else {
                    C.r = 0.0f;
                    V = eval_node(tr, C, d);
                    // CMCGS v3: When d==1 child comes from continuous root arm (64+m), inject its t=1 continuous follow-up (68+m)!
                    if (use_d1_cont && d == 1 && X.c[0][i].a >= 64 && X.c[0][i].a < 68 && C.k[0] > 0 && C.k[0] < AR_MAX_ARMS) {
                        int m = X.c[0][i].a - 64;
                        float p_inj = 0.30f;
                        for (int q = 0; q < C.k[0]; ++q) C.c[0][q].P *= (1.0f - p_inj);
                        C.c[0][C.k[0]++] = {p_inj, 0.0f, 0, 68 + m};
                    }
                }
                break;
            }
            int cid = edges[eidx];
            if (nodes[cid].term) { V = 0.0f; break; }
            x = cid;
        }
        for (int t = d - 1; t >= 0; --t) {
            ArNode& X = nodes[pn[t]];
            int cid = edges[X.edge_off + pi[t] * X.k[1] + pj[t]];
            V = nodes[cid].r + AR_GAMMA * V;
            X.c[0][pi[t]].N++; X.c[0][pi[t]].W += V;
            X.c[1][pj[t]].N++; X.c[1][pj[t]].W -= V;
            X.n++;
        }
    }

    int solve_root(int& best_opp, float out_p[AR_MAX_ARMS] = nullptr, float out_q[AR_MAX_ARMS] = nullptr) const {
        const ArNode& Z = nodes[0];
        int R = Z.k[0], C = Z.k[1];
        if (out_p) for (int i = 0; i < R; ++i) out_p[i] = 0.0f;
        if (out_q) for (int j = 0; j < C; ++j) out_q[j] = 0.0f;
        if (R <= 1 || C <= 0) { best_opp = 0; if (out_p && R > 0) out_p[0] = 1.0f; if (out_q && C > 0) out_q[0] = 1.0f; return 0; }
        int ri[AR_MAX_ARMS], cj[AR_MAX_ARMS], r = 0, c = 0;
        for (int i = 0; i < R; ++i) if (Z.c[0][i].N > 0) ri[r++] = i;
        for (int j = 0; j < C; ++j) if (Z.c[1][j].N > 0) cj[c++] = j;
        if (r == 0 || c == 0) { best_opp = 0; return 0; }
        if (r == 1) { best_opp = cj[0]; if (out_p) out_p[ri[0]] = 1.0f; if (out_q) out_q[cj[0]] = 1.0f; return ri[0]; }
        float qi[AR_MAX_ARMS], qj[AR_MAX_ARMS];
        for (int a = 0; a < r; ++a) qi[a] = Z.c[0][ri[a]].W / Z.c[0][ri[a]].N;
        for (int b = 0; b < c; ++b) qj[b] = -Z.c[1][cj[b]].W / Z.c[1][cj[b]].N;
        float M[AR_MAX_ARMS * AR_MAX_ARMS];
        for (int a = 0; a < r; ++a) {
            for (int b = 0; b < c; ++b) {
                int cid = (Z.edge_off >= 0) ? edges[Z.edge_off + ri[a] * C + cj[b]] : -1;
                if (cid >= 0) {
                    const ArNode& Ch = nodes[cid];
                    if (Ch.term) M[a * c + b] = Ch.r;
                    else {
                        double ws = Ch.v; int ns = 1;
                        for (int k = 0; k < Ch.k[0]; ++k) { ws += Ch.c[0][k].W; ns += Ch.c[0][k].N; }
                        M[a * c + b] = (float)(ws / ns);
                    }
                } else M[a * c + b] = 0.5f * (qi[a] + qj[b]);
            }
        }
        float p[AR_MAX_ARMS] = {}, q[AR_MAX_ARMS] = {}, rp[AR_MAX_ARMS] = {}, rq[AR_MAX_ARMS] = {};
        float sp[AR_MAX_ARMS] = {}, sq[AR_MAX_ARMS] = {};
        for (int a = 0; a < r; ++a) p[a] = 1.0f / r;
        for (int b = 0; b < c; ++b) q[b] = 1.0f / c;
        for (int it = 0; it < 200; ++it) {
            float ev = 0.0f, ui[AR_MAX_ARMS] = {}, uj[AR_MAX_ARMS] = {};
            for (int a = 0; a < r; ++a) {
                float s = 0.0f; for (int b = 0; b < c; ++b) s += M[a * c + b] * q[b];
                ui[a] = s; ev += p[a] * s;
            }
            for (int b = 0; b < c; ++b) {
                float s = 0.0f; for (int a = 0; a < r; ++a) s += p[a] * M[a * c + b];
                uj[b] = s;
            }
            float spn = 0.0f, sqn = 0.0f;
            for (int a = 0; a < r; ++a) { rp[a] = max(0.0f, rp[a] + ui[a] - ev); spn += rp[a]; }
            for (int b = 0; b < c; ++b) { rq[b] = max(0.0f, rq[b] + ev - uj[b]); sqn += rq[b]; }
            for (int a = 0; a < r; ++a) { p[a] = spn > 1e-9f ? rp[a] / spn : 1.0f / r; if (it >= 40) sp[a] += p[a]; }
            for (int b = 0; b < c; ++b) { q[b] = sqn > 1e-9f ? rq[b] / sqn : 1.0f / c; if (it >= 40) sq[b] += q[b]; }
        }
        float sum_p = 0.0f, sum_q = 0.0f;
        for (int a = 0; a < r; ++a) sum_p += sp[a];
        for (int b = 0; b < c; ++b) sum_q += sq[b];
        if (out_p) for (int a = 0; a < r; ++a) out_p[ri[a]] = sum_p > 1e-9f ? sp[a] / sum_p : 1.0f / r;
        if (out_q) for (int b = 0; b < c; ++b) out_q[cj[b]] = sum_q > 1e-9f ? sq[b] / sum_q : 1.0f / c;
        int bi = 0, bj = 0;
        for (int a = 1; a < r; ++a) if (sp[a] > sp[bi]) bi = a;
        for (int b = 1; b < c; ++b) if (sq[b] > sq[bj]) bj = b;
        best_opp = cj[bj];
        return ri[bi];
    }

    // === PATH B v2: 4-Step Continuous CEM + Exact t=0 Coordinate Polish + 3-Arm Root Injection ===
    int run_cmcgs_phase2(const 凜& tr, int max_evals) {
        ArNode& Z = nodes[0];
        int k0 = Z.k[0], k1 = Z.k[1];
        if (k0 == 0 || k1 == 0 || k0 + 3 > AR_MAX_ARMS || n_edges + (k0 + 3) * k1 > AR_MAX_EDGES) return 0;

        float np[AR_MAX_ARMS] = {}, nq[AR_MAX_ARMS] = {};
        int opp_top = 0;
        int us_top = solve_root(opp_top, np, nq);

        // Pick top-2 opponent Nash arms (or just 1 if dominant >= 0.85!)
        int opp_arms[2] = {opp_top, -1};
        float opp_w[2] = {1.0f, 0.0f};
        int n_opp = 1;
        int opp2 = -1;
        for (int j = 0; j < k1; ++j) if (j != opp_top && (opp2 < 0 || nq[j] > nq[opp2])) opp2 = j;
        if (opp2 >= 0 && nq[opp2] >= 0.16f && nq[opp_top] < 0.84f) {
            opp_arms[1] = opp2;
            float s = nq[opp_top] + nq[opp2];
            opp_w[0] = nq[opp_top] / s; opp_w[1] = nq[opp2] / s;
            n_opp = 2;
        }

        // Also find our 2nd-best discrete arm for warm-start diversity
        int us2 = -1;
        for (int i = 0; i < k0; ++i) if (i != us_top && (us2 < 0 || Z.c[0][i].N > Z.c[0][us2].N)) us2 = i;

        // Extract H-turn Opponent Continuation Trajectories (recording valid length olen[b] to NEVER read uninit moves!)
        Move opp_seq[2][CEM_H][2] = {};
        int opp_len[2] = {0, 0};
        CemTraj anchor[2] = {};
        auto fallback_opp = [&](const 刢& gs, Move out_o[2]) {
            for (int p = 0; p < 2; ++p) {
                const 剋& pod = gs.匊[2 + p];
                double tx = tr.劊[pod.冺].x - pod.x - pod.卲 * 2.5;
                double ty = tr.劊[pod.冺].y - pod.y - pod.即 * 2.5;
                double bh = (pod.a < 0) ? 冾(tr.劊[pod.冺].y - pod.y, tr.劊[pod.冺].x - pod.x) : pod.剮;
                out_o[p] = make_cont_move(tr, pod, 凄(bh, 冾(ty, tx)), 200);
            }
        };
        auto extract_pv = [&](int root_i, int root_j, Move out_opp[CEM_H][2], int& out_len, CemTraj* out_us) {
            out_len = 0;
            int cur = 0;
            刢 g = Z.g;
            for (int t = 0; t < CEM_H; ++t) {
                int a0 = 0, a1 = 0;
                uint8_t o_cur[4];
                if (t == 0) {
                    memcpy(o_cur, Z.o, 4);
                    a0 = Z.c[0][root_i].a; a1 = Z.c[1][root_j].a;
                    cur = (Z.edge_off >= 0) ? edges[Z.edge_off + root_i * k1 + root_j] : -1;
                } else if (cur >= 0 && !nodes[cur].term && nodes[cur].k[0] > 0 && nodes[cur].k[1] > 0) {
                    const ArNode& X = nodes[cur];
                    memcpy(o_cur, X.o, 4);
                    int bi = 0, bj = 0;
                    for (int i = 1; i < X.k[0]; ++i) if (X.c[0][i].N > X.c[0][bi].N) bi = i;
                    for (int j = 1; j < X.k[1]; ++j) if (X.c[1][j].N > X.c[1][bj].N) bj = j;
                    a0 = X.c[0][bi].a; a1 = X.c[1][bj].a;
                    cur = (X.edge_off >= 0) ? edges[X.edge_off + bi * X.k[1] + bj] : -1;
                } else {
                    for (int side = 0; side < 2; ++side) {
                        Move mv2[2];
                        for (int p = 0; p < 2; ++p) {
                            const 剋& pod = g.匊[2 * side + p];
                            double tx = tr.劊[pod.冺].x - pod.x - pod.卲 * 2.5;
                            double ty = tr.劊[pod.冺].y - pod.y - pod.即 * 2.5;
                            double bh = (pod.a < 0) ? 冾(tr.劊[pod.冺].y - pod.y, tr.劊[pod.冺].x - pod.x) : pod.剮;
                            mv2[p] = make_cont_move(tr, pod, 凄(bh, 冾(ty, tx)), 200);
                        }
                        if (side == 1) { out_opp[t][0] = mv2[0]; out_opp[t][1] = mv2[1]; out_len = t + 1; }
                        else if (out_us) {
                            for (int p = 0; p < 2; ++p) {
                                int sp = 0; move_to_dath(tr, g.匊[p], mv2[p], out_us->da[t][p], out_us->th[t][p], sp);
                                if (t == 0) out_us->sp0[p] = sp;
                            }
                        }
                    }
                    Move all4[4] = {
                        out_us ? make_cont_move(tr, g.匊[0], out_us->da[t][0] * 凒, (int)out_us->th[t][0]) : Move{g.匊[0].x, g.匊[0].y, 200},
                        out_us ? make_cont_move(tr, g.匊[1], out_us->da[t][1] * 凒, (int)out_us->th[t][1]) : Move{g.匊[1].x, g.匊[1].y, 200},
                        out_opp[t][0], out_opp[t][1]
                    };
                    if (g.匮(all4)) break;
                    continue;
                }
                Move m_us[2], m_op[2];
                decode_pair_moves(tr, g, o_cur, 0, a0, custom_mv, custom_t1_da, custom_t1_th, m_us);
                decode_pair_moves(tr, g, o_cur, 1, a1, custom_mv, custom_t1_da, custom_t1_th, m_op);
                out_opp[t][0] = m_op[0]; out_opp[t][1] = m_op[1]; out_len = t + 1;
                if (out_us) {
                    for (int p = 0; p < 2; ++p) {
                        int sp = 0; move_to_dath(tr, g.匊[p], m_us[p], out_us->da[t][p], out_us->th[t][p], sp);
                        if (t == 0) out_us->sp0[p] = sp;
                    }
                }
                Move all4[4] = {m_us[0], m_us[1], m_op[0], m_op[1]};
                if (g.匮(all4)) break;
            }
        };

        extract_pv(us_top, opp_arms[0], opp_seq[0], opp_len[0], &anchor[0]);
        if (n_opp == 2) extract_pv(us_top, opp_arms[1], opp_seq[1], opp_len[1], nullptr);
        if (us2 >= 0) { Move dummy[CEM_H][2]; int dl = 0; extract_pv(us2, opp_arms[0], dummy, dl, &anchor[1]); }
        else anchor[1] = anchor[0];

        bool sh_ok[4]; 凹(Z.g, sh_ok);
        bool turn1 = (Z.g.卄 == 0);
        float ang_lim = turn1 ? 180.0f : 18.0f;

        int eval_budget_used = 0;
        auto eval_traj = [&](const CemTraj& trj) -> float {
            float tot = 0.0f;
            for (int b = 0; b < n_opp; ++b) {
                刢 g = Z.g;
                float disc = 1.0f;
                bool done = false;
                float val = 0.0f;
                for (int t = 0; t < CEM_H; ++t) {
                    Move all4[4];
                    for (int p = 0; p < 2; ++p) {
                        int thr = (int)roundf(max(0.0f, min(200.0f, trj.th[t][p])));
                        if (t == 0) {
                            if (trj.sp0[p] == 1 && sh_ok[p]) thr = 凚;
                            else if (trj.sp0[p] == 2 && Z.g.匊[p].凢 && !Z.g.匊[p].匫) thr = 凙;
                        }
                        all4[p] = make_cont_move(tr, g.匊[p], (double)trj.da[t][p] * 凒, thr);
                    }
                    if (t < opp_len[b]) { all4[2] = opp_seq[b][t][0]; all4[3] = opp_seq[b][t][1]; }
                    else { fallback_opp(g, all4 + 2); }
                    if (g.匮(all4)) {
                        val = disc * ((g.卷 == 刐) ? 0.0f : (g.卷 ? -1.0f : 1.0f));
                        done = true; break;
                    }
                    disc *= AR_GAMMA;
                }
                if (!done) {
                    val = disc * eval_value_only(tr, g);
                    ++eval_budget_used;
                }
                tot += opp_w[b] * val;
            }
            return tot;
        };

        // Evaluate discrete anchor 0 under the EXACT same H=4 rollout!
        anchor[0].score = eval_traj(anchor[0]);
        float base_score = anchor[0].score;

        // Build smooth geometric continuous seed (velocity-compensated CP drift + enemy intercept!)
        CemTraj geom = anchor[0];
        {
            刢 g = Z.g;
            for (int t = 0; t < CEM_H; ++t) {
                Move all4[4];
                int o_tmp[4]; 凲(tr, g, 0, o_tmp);
                const 剋& er = g.匊[o_tmp[2]];
                for (int p = 0; p < 2; ++p) {
                    const 剋& pod = g.匊[p];
                    bool is_run = (p == o_tmp[0]);
                    double tx, ty;
                    if (is_run) {
                        int ncp = (g.十 - pod.冽 > 1 && 凍(tr, pod, 3)) ? ((pod.冺 + 1) % g.n) : pod.冺;
                        tx = tr.劊[ncp].x + tr.劳[ncp].x * (g.十 - pod.冽 > 1 ? 350.0 : 0.0) - pod.x - pod.卲 * 2.6;
                        ty = tr.劊[ncp].y + tr.劳[ncp].y * (g.十 - pod.冽 > 1 ? 350.0 : 0.0) - pod.y - pod.即 * 2.6;
                    } else {
                        double dist = sqrt((er.x - pod.x)*(er.x - pod.x) + (er.y - pod.y)*(er.y - pod.y));
                        double lt = max(1.0, min(4.0, dist / 900.0));
                        tx = er.x + er.卲 * lt - pod.x - pod.卲 * 1.6;
                        ty = er.y + er.即 * lt - pod.y - pod.即 * 1.6;
                    }
                    double h = 冾(ty, tx);
                    double base_h = (pod.a < 0) ? 冾(tr.劊[pod.冺].y - pod.y, tr.劊[pod.冺].x - pod.x) : pod.剮;
                    double dh = 凄(base_h, h);
                    if (pod.a >= 0) dh = max(-凕, min(凕, dh));
                    geom.da[t][p] = (float)(dh / 凒);
                    geom.th[t][p] = (fabs(dh) > 1.2) ? 60.0f : 200.0f;
                    if (t == 0) geom.sp0[p] = 0;
                    all4[p] = make_cont_move(tr, pod, dh, (int)geom.th[t][p]);
                }
                if (t < opp_len[0]) { all4[2] = opp_seq[0][t][0]; all4[3] = opp_seq[0][t][1]; }
                else { fallback_opp(g, all4 + 2); }
                if (g.匮(all4)) break;
            }
        }

        // Initialize CEM Gaussian around anchor[0]
        float mu_da[CEM_H][2], sd_da[CEM_H][2], mu_th[CEM_H][2], sd_th[CEM_H][2];
        for (int t = 0; t < CEM_H; ++t) for (int p = 0; p < 2; ++p) {
            mu_da[t][p] = anchor[0].da[t][p];
            sd_da[t][p] = turn1 && t == 0 ? 42.0f : 11.0f;
            mu_th[t][p] = anchor[0].th[t][p];
            sd_th[t][p] = 75.0f;
        }

        CemTraj pop[CEM_POP];
        CemTraj best_all[6]; int n_best_all = 0;
        CemTraj best_special = {}; bool has_special = false; best_special.score = -1e9f;

        int cem_eval_cap = max(80, (int)(max_evals * 0.80f));
        int pop_sz = min(CEM_POP, max(12, cem_eval_cap / max(1, CEM_GENS * n_opp)));
        for (int gen = 0; gen < CEM_GENS && eval_budget_used < cem_eval_cap; ++gen) {
            for (int i = 0; i < pop_sz; ++i) {
                CemTraj& trj = pop[i];
                if (gen == 0 && i == 0) { trj = anchor[0]; trj.score = base_score; continue; }
                if (gen == 0 && i == 1) { trj = anchor[1]; }
                else if (gen == 0 && i == 2) { trj = geom; }
                else if (gen == 0 && i == 3 && (sh_ok[0] || sh_ok[1])) {
                    trj = anchor[0];
                    if (sh_ok[0]) trj.sp0[0] = 1;
                    if (sh_ok[1] && !sh_ok[0]) trj.sp0[1] = 1;
                } else if (gen == 0 && i == 4 && ((Z.g.匊[0].凢 && !Z.g.匊[0].匫) || (Z.g.匊[1].凢 && !Z.g.匊[1].匫))) {
                    trj = geom;
                    if (Z.g.匊[0].凢 && !Z.g.匊[0].匫) trj.sp0[0] = 2;
                    else trj.sp0[1] = 2;
                } else if (gen == 0 && i == 5) {
                    // Geometric runner + Anchor blocker blend (captures pure runner drift while keeping MCTS blocker!)
                    trj = anchor[0];
                    int rpod = Z.o[0];
                    for (int t = 0; t < CEM_H; ++t) { trj.da[t][rpod] = geom.da[t][rpod]; trj.th[t][rpod] = geom.th[t][rpod]; }
                } else if (gen == 0 && i == 6) {
                    // Anchor runner + Geometric blocker intercept blend!
                    trj = anchor[0];
                    int bpod = Z.o[1];
                    for (int t = 0; t < CEM_H; ++t) { trj.da[t][bpod] = geom.da[t][bpod]; trj.th[t][bpod] = geom.th[t][bpod]; }
                } else if (gen > 0 && i < 2 && n_best_all > i) {
                    trj = best_all[i];
                    for (int p = 0; p < 2; ++p) {
                        float lim0 = turn1 ? 180.0f : 18.0f;
                        trj.da[0][p] = max(-lim0, min(lim0, trj.da[0][p] + rng.gauss() * (turn1 ? 5.0f : 2.2f)));
                        trj.th[0][p] = max(0.0f, min(200.0f, trj.th[0][p] + rng.gauss() * 16.0f));
                    }
                } else {
                    for (int t = 0; t < CEM_H; ++t) {
                        float lim = (turn1 && t == 0) ? 180.0f : 18.0f;
                        for (int p = 0; p < 2; ++p) {
                            trj.da[t][p] = max(-lim, min(lim, mu_da[t][p] + rng.gauss() * sd_da[t][p]));
                            float thv = mu_th[t][p] + rng.gauss() * sd_th[t][p];
                            if (thv > 188.0f) thv = 200.0f; else if (thv < 12.0f) thv = 0.0f;
                            trj.th[t][p] = max(0.0f, min(200.0f, thv));
                        }
                    }
                    for (int p = 0; p < 2; ++p) {
                        trj.sp0[p] = anchor[0].sp0[p];
                        float u = rng.uf();
                        if (sh_ok[p] && u < 0.14f) trj.sp0[p] = 1;
                        else if (Z.g.匊[p].凢 && !Z.g.匊[p].匫 && u < 0.24f) trj.sp0[p] = 2;
                        else if (u < 0.72f) trj.sp0[p] = 0;
                    }
                }
                trj.score = eval_traj(trj);
                if ((trj.sp0[0] != 0 || trj.sp0[1] != 0) && trj.score > best_special.score) {
                    best_special = trj; has_special = true;
                }
            }
            sort(pop, pop + pop_sz, [](const CemTraj& a, const CemTraj& b){ return a.score > b.score; });
            for (int e = 0; e < min(3, pop_sz); ++e) {
                if (n_best_all < 6) best_all[n_best_all++] = pop[e];
                else if (pop[e].score > best_all[5].score) best_all[5] = pop[e];
                sort(best_all, best_all + n_best_all, [](const CemTraj& a, const CemTraj& b){ return a.score > b.score; });
            }
            int E = min(CEM_ELITES, pop_sz);
            for (int t = 0; t < CEM_H; ++t) for (int p = 0; p < 2; ++p) {
                float md = 0.0f, mt = 0.0f;
                for (int e = 0; e < E; ++e) { md += pop[e].da[t][p]; mt += pop[e].th[t][p]; }
                md /= E; mt /= E;
                float vd = 0.0f, vt = 0.0f;
                for (int e = 0; e < E; ++e) {
                    float dd = pop[e].da[t][p] - md, dt = pop[e].th[t][p] - mt;
                    vd += dd * dd; vt += dt * dt;
                }
                mu_da[t][p] = 0.30f * mu_da[t][p] + 0.70f * md;
                mu_th[t][p] = 0.30f * mu_th[t][p] + 0.70f * mt;
                sd_da[t][p] = max(turn1 && t == 0 ? 3.5f : 1.2f, 0.35f * sd_da[t][p] + 0.65f * sqrtf(vd / E + 0.8f));
                sd_th[t][p] = max(8.0f, 0.35f * sd_th[t][p] + 0.65f * sqrtf(vt / E + 20.0f));
            }
        }

        // Exact Coordinate-Descent Local Polish on t=0 of #1 Elite (snaps onto 1-turn-faster CP grazes & exact rams!)
        if (n_best_all > 0 && eval_budget_used < max_evals) {
            CemTraj cur = best_all[0];
            float lim0 = turn1 ? 180.0f : 18.0f;
            static constexpr float ANG_STEPS[4] = {-4.5f, 4.5f, -1.8f, 1.8f};
            static constexpr float THR_STEPS[4] = {-45.0f, 45.0f, 200.0f, 0.0f};
            for (int p = 0; p < 2 && eval_budget_used < max_evals; ++p) {
                for (float d : ANG_STEPS) {
                    if (eval_budget_used >= max_evals) break;
                    CemTraj cand = cur;
                    cand.da[0][p] = max(-lim0, min(lim0, cur.da[0][p] + (turn1 ? d * 2.5f : d)));
                    cand.score = eval_traj(cand);
                    if (cand.score > cur.score + 1e-4f) cur = cand;
                }
                if (cur.sp0[p] == 0) {
                    for (int ti = 0; ti < 4 && eval_budget_used < max_evals; ++ti) {
                        CemTraj cand = cur;
                        cand.th[0][p] = (ti < 2) ? max(0.0f, min(200.0f, cur.th[0][p] + THR_STEPS[ti])) : THR_STEPS[ti];
                        if (fabsf(cand.th[0][p] - cur.th[0][p]) < 6.0f) continue;
                        cand.score = eval_traj(cand);
                        if (cand.score > cur.score + 1e-4f) cur = cand;
                    }
                }
            }
            if (cur.score > best_all[0].score) best_all[0] = cur;
        }

        // Collect up to 3 distinct winning continuous root moves (top-2 overall + optional dedicated free-angle SHIELD/BOOST!)
        Move disc_mvs[AR_MAX_ARMS][2];
        int disc_sig[AR_MAX_ARMS];
        auto move_sig = [&](const Move m[2]) {
            刢 g1 = Z.g;
            Move a4[4] = {m[0], m[1], opp_seq[0][0][0], opp_seq[0][0][1]};
            g1.匮(a4);
            return ((g1.劝 ? (g1.卷 + 2) : 0) << 12) | ((g1.匊[0].冽 & 31) << 6) | (g1.匊[1].冽 & 31);
        };
        for (int i = 0; i < k0; ++i) {
            decode_pair_moves(tr, Z.g, Z.o, 0, Z.c[0][i].a, custom_mv, custom_t1_da, custom_t1_th, disc_mvs[i]);
            disc_sig[i] = move_sig(disc_mvs[i]);
        }

        int added = 0;
        int cust_sig[4] = {};
        auto try_add = [&](const CemTraj& trj) {
            if (added >= 3 || trj.score < base_score + cem_margin) return;
            Move cand[2];
            for (int p = 0; p < 2; ++p) {
                int thr = (int)roundf(max(0.0f, min(200.0f, trj.th[0][p])));
                if (trj.sp0[p] == 1 && sh_ok[p]) thr = 凚;
                else if (trj.sp0[p] == 2 && Z.g.匊[p].凢 && !Z.g.匊[p].匫) thr = 凙;
                cand[p] = make_cont_move(tr, Z.g.匊[p], (double)trj.da[0][p] * 凒, thr);
            }
            int cs = move_sig(cand);
            for (int i = 0; i < k0; ++i)
                if (cs == disc_sig[i] && moves_close(Z.g.匊[0], cand[0], disc_mvs[i][0]) && moves_close(Z.g.匊[1], cand[1], disc_mvs[i][1])) return;
            for (int j = 0; j < added; ++j)
                if (cs == cust_sig[j] && moves_close(Z.g.匊[0], cand[0], custom_mv[j][0]) && moves_close(Z.g.匊[1], cand[1], custom_mv[j][1])) return;
            custom_mv[added][0] = cand[0]; custom_mv[added][1] = cand[1];
            custom_t1_da[added][0] = trj.da[1][0]; custom_t1_da[added][1] = trj.da[1][1];
            custom_t1_th[added][0] = trj.th[1][0]; custom_t1_th[added][1] = trj.th[1][1];
            cust_sig[added] = cs;
            ++added;
        };
        for (int b = 0; b < n_best_all && added < 2; ++b) try_add(best_all[b]);
        if (has_special && added < 3) try_add(best_special);
        if (added < 3) for (int b = 0; b < n_best_all && added < 3; ++b) try_add(best_all[b]);

        if (added > 0) {
            int new_k0 = k0 + added;
            int new_off = n_edges;
            n_edges += new_k0 * k1;
            memset(edges.data() + new_off, -1, new_k0 * k1 * sizeof(int));
            if (Z.edge_off >= 0) memcpy(edges.data() + new_off, edges.data() + Z.edge_off, k0 * k1 * sizeof(int));
            Z.edge_off = new_off;
            float top_p = 0.0f;
            for (int i = 0; i < k0; ++i) top_p = max(top_p, Z.c[0][i].P);
            float inj_p = max(0.22f, top_p * 0.90f);
            for (int j = 0; j < added; ++j) {
                Z.c[0][k0 + j] = {inj_p, 0.0f, 0, 64 + j};
            }
            Z.k[0] = (uint8_t)new_k0;
            float sp = 0.0f;
            for (int i = 0; i < new_k0; ++i) sp += Z.c[0][i].P;
            for (int i = 0; i < new_k0; ++i) Z.c[0][i].P /= sp;
            n_custom = added;
            ++stat_inj_turns;
        }
        return eval_budget_used;
    }

    void choose_moves(const 凜& tr, const 刢& g_own, int total_evals, Move out_m[2]) {
        auto t0 = chrono::steady_clock::now();
        uint64_t ev0 = stat_evals;
        n_nodes = 1; n_edges = 0; n_custom = 0;
        nodes[0] = {}; nodes[0].g = g_own; nodes[0].n = 1; nodes[0].edge_off = -1;
        eval_node(tr, nodes[0], 0);

        if (!use_cmcgs) {
            for (int it = 0; it < total_evals && (int)(stat_evals - ev0) < total_evals && n_nodes < AR_MAX_NODES - 2 && n_edges < AR_MAX_EDGES - 120; ++it)
                mcts_iter(tr);
        } else {
            int p1_cap = (int)(total_evals * 0.50f);
            for (int it = 0; it < p1_cap && (int)(stat_evals - ev0) < p1_cap && n_nodes < AR_MAX_NODES - 64 && n_edges < AR_MAX_EDGES - 500; ++it)
                mcts_iter(tr);
            int cem_cap = max(120, (int)(total_evals * cem_share));
            run_cmcgs_phase2(tr, cem_cap);
            int rem_it = max(100, total_evals - (int)(stat_evals - ev0));
            for (int it = 0; it < rem_it && (int)(stat_evals - ev0) < total_evals && n_nodes < AR_MAX_NODES - 2 && n_edges < AR_MAX_EDGES - 120; ++it)
                mcts_iter(tr);
        }

        int bj = 0;
        int bi = solve_root(bj);
        int chosen_a = nodes[0].c[0][bi].a;
        if (chosen_a >= 64) ++stat_pick_turns;
        ++stat_turns;
        decode_pair_moves(tr, g_own, nodes[0].o, 0, chosen_a, custom_mv, custom_t1_da, custom_t1_th, out_m);
        stat_ms += chrono::duration<double, milli>(chrono::steady_clock::now() - t0).count();
    }
};

static void init_map_from_seed(int64_t seed, 凜& tr, 刢& g) {
    uint64_t jrng = ((uint64_t)seed ^ 0x5DEECE66DULL) & ((1ULL << 48) - 1);
    const BaseMap& bm = OFFICIAL_MAPS[java_next_int(jrng, 13)];
    int n_cp = bm.n, rot = java_next_int(jrng, n_cp), xy[16] = {};
    for (int i = 0; i < n_cp; ++i) {
        int src = (i + n_cp - rot) % n_cp;
        xy[2 * i]     = bm.xy[2 * src] + java_next_int(jrng, 61) - 30;
        xy[2 * i + 1] = bm.xy[2 * src + 1] + java_next_int(jrng, 59) - 30;
    }
    tr.init(3, n_cp, xy);
    g = {}; g.n = n_cp; g.動 = 3; g.十 = 3 * n_cp; g.冹 = 200; g.冸 = 500;
    for (int i = 0; i < n_cp; ++i) { g.劍[i] = xy[2 * i]; g.劎[i] = xy[2 * i + 1]; }
    g.凇[0] = g.凇[1] = 100;
    double dx = xy[2] - xy[0], dy = xy[3] - xy[1], dd = std::sqrt(dx * dx + dy * dy);
    dx /= dd; dy /= dd;
    static const double SM[4][2] = {{500,-500},{-500,500},{1500,-1500},{-1500,1500}};
    for (int p = 0; p < 4; ++p) {
        剋& pod = g.匊[p]; pod = {};
        pod.x = std::round(xy[0] + dy * SM[p][0]); pod.y = std::round(xy[1] + dx * SM[p][1]);
        pod.a = -1.0; pod.剮 = -1.0 * 凒; pod.冺 = 1 % n_cp; pod.凢 = true;
    }
}

int main(int argc, char** argv) {
    string wA_p, wB_p, seeds_p, modeA = "cmcgs", modeB = "mcts";
    int evA = 3000, evB = 3000, n_threads = 10;
    float cem_share = 0.14f, cem_margin = 0.004f;
    for (int i = 1; i < argc; ++i) {
        string a = argv[i];
        if (a == "--wA" && i + 1 < argc) wA_p = argv[++i];
        else if (a == "--wB" && i + 1 < argc) wB_p = argv[++i];
        else if (a == "--modeA" && i + 1 < argc) modeA = argv[++i];
        else if (a == "--modeB" && i + 1 < argc) modeB = argv[++i];
        else if (a == "--evA" && i + 1 < argc) evA = atoi(argv[++i]);
        else if (a == "--evB" && i + 1 < argc) evB = atoi(argv[++i]);
        else if (a == "--cem-share" && i + 1 < argc) cem_share = (float)atof(argv[++i]);
        else if (a == "--cem-margin" && i + 1 < argc) cem_margin = (float)atof(argv[++i]);
        else if (a == "--seeds" && i + 1 < argc) seeds_p = argv[++i];
        else if (a == "--threads" && i + 1 < argc) n_threads = atoi(argv[++i]);
    }
    auto load_w = [](const string& p) {
        ifstream f(p); string s((istreambuf_iterator<char>(f)), istreambuf_iterator<char>());
        while (!s.empty() && (s.back() == '\n' || s.back() == '\r' || s.back() == ' ')) s.pop_back();
        return s;
    };
    string wA = load_w(wA_p), wB = load_w(wB_p);
    vector<int64_t> seeds;
    { ifstream sf(seeds_p); int64_t x; while (sf >> x) seeds.push_back(x); }

    struct GameJob { int64_t seed; int swap_sides; };
    vector<GameJob> jobs;
    for (int64_t s : seeds) { jobs.push_back({s, 0}); jobs.push_back({s, 1}); }

    atomic<int> next_job{0}, winsA{0}, winsB{0}, draws{0}, cptoA{0}, cptoB{0};
    atomic<uint64_t> tot_turnsA{0}, tot_injA{0}, tot_pickA{0}, tot_evalsA{0}, tot_evalsB{0};
    double tot_msA = 0.0, tot_msB = 0.0;
    mutex io_mtx;
    auto t0 = chrono::steady_clock::now();

    vector<thread> pool;
    for (int t = 0; t < n_threads; ++t) {
        pool.emplace_back([&, t]() {
            auto botA = make_unique<BotAgent>();
            auto botB = make_unique<BotAgent>();
            {
                lock_guard<mutex> lk(io_mtx);
                if (!botA->net.load(wA.c_str()) || !botB->net.load(wB.c_str())) exit(3);
            }
            botA->use_cmcgs = (modeA == "cmcgs" || modeA == "cmcgs3");
            botB->use_cmcgs = (modeB == "cmcgs" || modeB == "cmcgs3");
            botA->use_d1_cont = (modeA == "cmcgs3");
            botB->use_d1_cont = (modeB == "cmcgs3");
            botA->cem_share = botB->cem_share = cem_share;
            botA->cem_margin = botB->cem_margin = cem_margin;
            botA->rng.s = 0x9E3779B97F4A7C15ULL * (uint64_t)(t + 17);
            botB->rng.s = 0xBF58476D1CE4E5B9ULL * (uint64_t)(t + 31);
            凜 tr;
            while (true) {
                int jid = next_job.fetch_add(1);
                if (jid >= (int)jobs.size()) break;
                刢 g; init_map_from_seed(jobs[jid].seed, tr, g);
                bool sw = jobs[jid].swap_sides != 0;
                for (int turn = 1; !g.劝 && turn <= 340; ++turn) {
                    刢 g1; flip_game_pov(g, g1);
                    Move m0[2], m1[2];
                    if (!sw) {
                        botA->choose_moves(tr, g, evA, m0);
                        botB->choose_moves(tr, g1, evB, m1);
                    } else {
                        botB->choose_moves(tr, g, evB, m0);
                        botA->choose_moves(tr, g1, evA, m1);
                    }
                    Move all4[4] = {m0[0], m0[1], m1[0], m1[1]};
                    g.匮(all4);
                }
                int resA = 0;
                if (g.劝 && g.卷 != 刐) {
                    int w_team = g.卷;
                    bool a_won = (!sw && w_team == 0) || (sw && w_team == 1);
                    resA = a_won ? 1 : -1;
                    bool is_cpto = (g.凇[0] <= 0 || g.凇[1] <= 0);
                    if (is_cpto) { if (a_won) cptoB++; else cptoA++; }
                }
                if (resA > 0) winsA++; else if (resA < 0) winsB++; else draws++;
            }
            tot_turnsA += botA->stat_turns;
            tot_injA += botA->stat_inj_turns;
            tot_pickA += botA->stat_pick_turns;
            tot_evalsA += botA->stat_evals;
            tot_evalsB += botB->stat_evals;
            lock_guard<mutex> lk(io_mtx);
            tot_msA += botA->stat_ms;
            tot_msB += botB->stat_ms;
        });
    }
    for (auto& th : pool) th.join();
    double dt = chrono::duration<double>(chrono::steady_clock::now() - t0).count();
    int tot = (int)jobs.size();
    double wr = 100.0 * (winsA.load() + 0.5 * draws.load()) / max(1, tot);
    double tA = max(1.0, (double)tot_turnsA.load());
    printf("CMCGS RESULT (%d games, A=%s[%d] vs B=%s[%d], %.1fs): A = %dW-%dD-%dL (%.1f%%) | CPTO A=%d B=%d\n",
           tot, modeA.c_str(), evA, modeB.c_str(), evB, dt,
           winsA.load(), draws.load(), winsB.load(), wr, cptoA.load(), cptoB.load());
    printf("  DIAG A: inj=%.1f%% pick=%.1f%% | mean_ms A=%.2fms vs B=%.2fms (ratio=%.3fx) | mean_evals A=%.0f B=%.0f\n",
           100.0 * tot_injA.load() / tA, 100.0 * tot_pickA.load() / tA,
           tot_msA / tA, tot_msB / tA, (tot_msA / max(1e-6, tot_msB)),
           (double)tot_evalsA.load() / tA, (double)tot_evalsB.load() / tA);
    return 0;
}
'''

cpp_path = OUT / "novazero_cmcgs.cpp"
exe_path = OUT / "novazero_cmcgs.exe"
cpp_path.write_text(cpp_code, encoding="utf-8")

cmd = [
    str(ZIG), "c++", "-std=c++17", "-O3", "-march=native", "-mavx2", "-mfma", "-mbmi2",
    "-mpopcnt", "-mlzcnt", "-fno-math-errno", "-DNDEBUG", "-Wno-everything",
    str(cpp_path), "-o", str(exe_path)
]
r = subprocess.run(cmd, capture_output=True, text=True)
assert r.returncode == 0, f"Build failed:\n{r.stderr[:2000]}"
print(f"SUCCESS! Built {exe_path} ({exe_path.stat().st_size:,} B)", flush=True)
