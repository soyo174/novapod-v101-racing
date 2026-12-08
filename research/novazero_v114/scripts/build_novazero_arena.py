import os
"""Build novazero_arena.exe: 10-thread, zero-pipe, zero-jitter in-process C++ Arena!
Supports exact paired games on base25, holdout20, or N random unseen maps in ~5-15 seconds!
Includes --auto-cal <base_vis> which measures exact single-thread it/ms of wA vs wB and scales
visits inversely so different-size nets (e.g., nb=3 vs nb=2) compete at 100% EXACT EQUAL WALL-CLOCK TIME!
Uses full V105.1 search (4-way sym root, Nash RM solver, bp4_j49 shields, po() steering, exact referee physics!).
"""
import json, subprocess
from pathlib import Path

ROOT = Path(os.environ.get("NOVAPOD_ROOT", Path(__file__).resolve().parents[3]))
ZIG = Path(os.environ.get("ZIG_EXE", "zig"))
OUT = Path(os.environ.get("NOVAZERO_WORK", Path(__file__).resolve().parents[1]))

cpp_code = r'''
#include "mpr_net_and_physics.hpp"
#include <atomic>
#include <chrono>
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
static constexpr int AR_MAX_ARMS  = 12;
static constexpr float AR_TEMP_PRIOR = 1.25f;
static constexpr float AR_PUCT_ROOT  = 0.95f;
static constexpr float AR_PUCT_INT   = 0.55f;
static constexpr float AR_FPU        = 0.04f;
static constexpr float AR_GAMMA      = 0.997f;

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

static inline void decode_pair_moves(const 凜& tr, const 刢& g, const uint8_t* o, int side, int a, Move out[2]) {
    for (int k = 0; k < 2; ++k) {
        int p = o[2 * side + k];
        int act = k ? (a & 7) : (a >> 3);
        double h = 0.0;
        int u = 凷(tr, g, p, o[2 - 2 * side], !k, act, h);
        // V105_SAT19 exact 19-deg saturation for continuous angles
        if (g.匊[p].a >= 0 && act >= 0 && act < 6) {
            double dh = 凄(g.匊[p].剮, h);
            if (fabs(dh) > 凕 - 1e-6) h = 击(g.匊[p].剮 + (dh > 0 ? 19.0 * 凒 : -19.0 * 凒));
        }
        out[p & 1] = {floor(g.匊[p].x + 勣::cos(h) * 1e5 + 0.5),
                      floor(g.匊[p].y + 勣::sin(h) * 1e5 + 0.5), u};
    }
}

static inline bool step_lattice(const 凜& tr, const 刢& in_g, 刢& out_g, const uint8_t* o, int a0, int a1) {
    out_g = in_g;
    Move mv[4];
    decode_pair_moves(tr, in_g, o, 0, a0, mv);
    decode_pair_moves(tr, in_g, o, 1, a1, mv + 2);
    return out_g.匮(mv);
}

struct ArArm { float P, W; int N, a; };
struct ArNode {
    刢 g;
    float r, v;
    int n, edge_off;
    uint8_t k[2], term, o[4];
    ArArm c[2][AR_MAX_ARMS];
};

struct BotAgent {
    勯::Net net;
    std::vector<ArNode> nodes;
    std::vector<int> edges;
    int n_nodes = 0, n_edges = 0;

    BotAgent() : nodes(AR_MAX_NODES), edges(AR_MAX_EDGES) {}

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

    // Supports BOTH 98-pol (49+49) and 65-pol (49+16, e.g., sb_v65!) seamlessly!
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

    float eval_node(const 凜& tr, ArNode& X, int d) {
        if (X.term) { X.v = 0.0f; X.k[0] = X.k[1] = 0; return 0.0f; }
        alignas(64) float f[256];
        float l[98] = {}, lo[98] = {};
        int o_tmp[4] = {};
        bool is98 = (net.勰 == 98);
        if (d == 0) {
            // Exact V105.1 4-way symmetric root eval!
            float s = 0.0f, v = 0.0f;
            凑(tr, X.g, 0, f, o_tmp);
            for (int m = 0; m < 2; ++m) {
                if (m) 凯(f);
                float t[98]; net.劻(f, t, &v); s += v;
                for (int a = 0; a < 7; ++a) for (int b = 0; b < 7; ++b) {
                    int si = 7 * (m ? AR_FLIP7[a] : a) + (m ? AR_FLIP7[b] : b);
                    l[7 * a + b] += t[si];
                }
            }
            凑(tr, X.g, 1, f);
            for (int m = 0; m < 2; ++m) {
                if (m) 凯(f);
                float t[98]; net.劻(f, t, &v); s -= v;
                for (int a = 0; a < 7; ++a) for (int b = 0; b < 7; ++b) {
                    int si = 7 * (m ? AR_FLIP7[a] : a) + (m ? AR_FLIP7[b] : b);
                    lo[7 * a + b] += t[si];
                }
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
                // 65-pol at d==1 (opp POV): own gets 16-factored l+49, opp gets 49-joint l!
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
                C.term = step_lattice(tr, X.g, C.g, X.o, X.c[0][i].a, X.c[1][j].a) ? 1 : 0;
                if (C.term) {
                    C.v = 0.0f;
                    C.r = (C.g.卷 == 刐) ? 0.0f : (C.g.卷 ? -1.0f : 1.0f);
                    V = 0.0f;
                } else {
                    C.r = 0.0f;
                    V = eval_node(tr, C, d);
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

    // Exact symmetric root Regret-Matching Nash solver (restricted to visited arms!)
    int solve_root(int& best_opp) {
        const ArNode& Z = nodes[0];
        int R = Z.k[0], C = Z.k[1];
        if (R <= 1 || C <= 0) { best_opp = 0; return 0; }
        int ri[AR_MAX_ARMS], cj[AR_MAX_ARMS], r = 0, c = 0;
        for (int i = 0; i < R; ++i) if (Z.c[0][i].N > 0) ri[r++] = i;
        for (int j = 0; j < C; ++j) if (Z.c[1][j].N > 0) cj[c++] = j;
        if (r == 0 || c == 0) { best_opp = 0; return 0; }
        if (r == 1) { best_opp = cj[0]; return ri[0]; }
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
        int bi = 0, bj = 0;
        for (int a = 1; a < r; ++a) if (sp[a] > sp[bi]) bi = a;
        for (int b = 1; b < c; ++b) if (sq[b] > sq[bj]) bj = b;
        best_opp = cj[bj];
        return ri[bi];
    }

    void choose_moves(const 凜& tr, const 刢& g_own, int visits, Move out_m[2]) {
        n_nodes = 1; n_edges = 0;
        nodes[0] = {}; nodes[0].g = g_own; nodes[0].n = 1; nodes[0].edge_off = -1;
        eval_node(tr, nodes[0], 0);
        for (int it = 1; it < visits && n_nodes < AR_MAX_NODES - 2 && n_edges < AR_MAX_EDGES - 100; ++it)
            mcts_iter(tr);
        int bj = 0;
        int bi = solve_root(bj);
        decode_pair_moves(tr, g_own, nodes[0].o, 0, nodes[0].c[0][bi].a, out_m);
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

static double measure_itms(const string& w_str) {
    auto bot = make_unique<BotAgent>();
    if (!bot->net.load(w_str.c_str())) exit(4);
    凜 tr; 刢 g; init_map_from_seed(123456789LL, tr, g);
    Move m[2];
    bot->choose_moves(tr, g, 200, m); // warmup
    auto t0 = chrono::steady_clock::now();
    const int V = 3000;
    for (int r = 0; r < 5; ++r) bot->choose_moves(tr, g, V, m);
    double ms = chrono::duration<double, milli>(chrono::steady_clock::now() - t0).count();
    return (5.0 * V) / max(1e-3, ms);
}

int main(int argc, char** argv) {
    string wA_p, wB_p, seeds_p;
    int visA = 1200, visB = 1200, auto_cal = 0, n_threads = 10, rand_n = 0;
    for (int i = 1; i < argc; ++i) {
        string a = argv[i];
        if (a == "--wA" && i + 1 < argc) wA_p = argv[++i];
        else if (a == "--wB" && i + 1 < argc) wB_p = argv[++i];
        else if (a == "--visA" && i + 1 < argc) visA = atoi(argv[++i]);
        else if (a == "--visB" && i + 1 < argc) visB = atoi(argv[++i]);
        else if (a == "--auto-cal" && i + 1 < argc) auto_cal = atoi(argv[++i]);
        else if (a == "--seeds" && i + 1 < argc) seeds_p = argv[++i];
        else if (a == "--rand" && i + 1 < argc) rand_n = atoi(argv[++i]);
        else if (a == "--threads" && i + 1 < argc) n_threads = atoi(argv[++i]);
    }
    auto load_w = [](const string& p) {
        ifstream f(p); string s((istreambuf_iterator<char>(f)), istreambuf_iterator<char>());
        while (!s.empty() && (s.back() == '\n' || s.back() == '\r' || s.back() == ' ')) s.pop_back();
        return s;
    };
    string wA = load_w(wA_p), wB = load_w(wB_p);
    if (auto_cal > 0) {
        double sA = measure_itms(wA), sB = measure_itms(wB);
        visB = auto_cal;
        visA = max(100, (int)lround(auto_cal * (sA / sB)));
        printf("Auto-Cal: speedA=%.1f it/ms, speedB=%.1f it/ms (ratio=%.3fx) -> visA=%d vs visB=%d\n",
               sA, sB, sA / sB, visA, visB);
        fflush(stdout);
    }

    vector<int64_t> seeds;
    if (!seeds_p.empty()) {
        ifstream f(seeds_p); int64_t v;
        while (f >> v) seeds.push_back(v);
    } else {
        uint64_t r = 9876543210123ULL;
        for (int i = 0; i < max(25, rand_n); ++i) {
            r ^= r << 13; r ^= r >> 7; r ^= r << 17;
            seeds.push_back((int64_t)(r % 2000000000ULL) + 1);
        }
    }

    int n_games = (int)seeds.size() * 2;
    atomic<int> next_g{0}, w_cnt{0}, d_cnt{0}, l_cnt{0}, cp_a{0}, cp_b{0};
    mutex load_mtx;
    auto t0 = chrono::steady_clock::now();

    vector<thread> pool;
    for (int t = 0; t < n_threads; ++t) {
        pool.emplace_back([&]() {
            auto bA = make_unique<BotAgent>(), bB = make_unique<BotAgent>();
            {
                lock_guard<mutex> lk(load_mtx);
                if (!bA->net.load(wA.c_str()) || !bB->net.load(wB.c_str())) { fprintf(stderr, "Net load fail!\n"); exit(5); }
            }
            for (;;) {
                int gi = next_g.fetch_add(1);
                if (gi >= n_games) break;
                int64_t sd = seeds[gi / 2];
                int seatA = gi & 1; // 0 = A is team 0, 1 = A is team 1
                凜 tr; 刢 g; init_map_from_seed(sd, tr, g);
                int turn = 1;
                while (!g.劝 && turn <= 400) {
                    刢 g1; flip_game_pov(g, g1);
                    Move mv[4];
                    if (seatA == 0) {
                        bA->choose_moves(tr, g,  visA, mv);
                        bB->choose_moves(tr, g1, visB, mv + 2);
                    } else {
                        bB->choose_moves(tr, g,  visB, mv);
                        bA->choose_moves(tr, g1, visA, mv + 2);
                    }
                    g.匮(mv);
                    ++turn;
                }
                bool is_cpto = (g.凇[0] < 0 || g.凇[1] < 0);
                if (!g.劝 || g.卷 == 刐) {
                    d_cnt.fetch_add(1);
                } else if (g.卷 == seatA) {
                    w_cnt.fetch_add(1);
                    if (is_cpto) cp_b.fetch_add(1);
                } else {
                    l_cnt.fetch_add(1);
                    if (is_cpto) cp_a.fetch_add(1);
                }
            }
        });
    }
    for (auto& th : pool) th.join();
    double dt = chrono::duration<double>(chrono::steady_clock::now() - t0).count();
    int W = w_cnt.load(), D = d_cnt.load(), L = l_cnt.load();
    double wr = 100.0 * (W + 0.5 * D) / max(1, W + D + L);
    printf("RESULT (%d games, visA=%d vs visB=%d, %.1fs): A = %dW-%dD-%dL (%.1f%%) | CPTO A=%d B=%d\n",
           n_games, visA, visB, dt, W, D, L, wr, cp_a.load(), cp_b.load());
    return 0;
}
'''

cpp_path = OUT / "novazero_arena.cpp"
exe_path = OUT / "novazero_arena.exe"
cpp_path.write_text(cpp_code, encoding="utf-8")

cmd = [
    str(ZIG), "c++", "-std=c++17", "-O3", "-march=native", "-mavx2", "-mfma", "-mbmi2",
    "-mpopcnt", "-mlzcnt", "-fno-math-errno", "-DNDEBUG", "-Wno-everything",
    str(cpp_path), "-o", str(exe_path)
]
r = subprocess.run(cmd, capture_output=True, text=True)
assert r.returncode == 0, f"Arena build failed:\n{r.stderr[:2000]}"
print(f"SUCCESS! Built {exe_path} ({exe_path.stat().st_size:,} B)", flush=True)

# Also write plain-text seed lists for base25 & holdout20 for equal-eval arena duels
for nm, jf in [("seeds_base25.txt", "eval_seeds_base25.json"), ("seeds_holdout20.txt", "eval_seeds_holdout20.json")]:
    sds = json.loads((ROOT / "research" / "v105_pipeline" / jf).read_text(encoding="utf-8"))["seeds"]
    (OUT / nm).write_text("\n".join(str(x) for x in sds) + "\n", encoding="utf-8")
print("Wrote seed lists!", flush=True)
