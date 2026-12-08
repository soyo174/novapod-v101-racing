import os
"""Build novazero_sp_v114.exe: Gen-6 V113-Search Self-Play Engine!
Upgrades novazero_sp.exe with ALL of V113's +600 Elo search breakthroughs:
  1. k_root = 12, k_int = 8 (2x deeper tactical counterplay at internal nodes!)
  2. vs(v) = 0.30 + 0.70*(1 - v^2) variance-scaled PUCT (1.10 / 0.60) & FPU (0.30 * vs(v))
  3. Exact V113 dv(tr, g, v) smooth blocking-aware CPTO risk shaping (tm < 48, enemy camp +20, segment block +10, 0.45*q^2)
  4. Odd-depth (d & 1) value-only leaves + exact dv1 = 0.5*(v0 - X.v) zero-sum backprop correction on 2nd visit (with randomized pov_flip!)
  5. Shield & boost reserve guarantees in expand() + 4-way sym root eval on deep turns + 100% zero-sum Nash!
  6. KataGo zero-poison single-fork CF (75% clean + 25% single-fork with hist.clear()), 30% procedural maps, 45 eval seeds excluded!
"""
import json, subprocess
from pathlib import Path

ROOT = Path(r"F:\novapod-v101-racing")
ZIG = Path(os.environ.get("ZIG_EXE", "zig"))
OUT = Path(os.environ.get("NOVAZERO_WORK", Path(__file__).resolve().parents[1]))

excl = []
for jf in [ROOT / "research" / "v105_pipeline" / "eval_seeds_base25.json",
           ROOT / "research" / "v105_pipeline" / "eval_seeds_holdout20.json"]:
    excl.extend(json.loads(jf.read_text(encoding="utf-8"))["seeds"])
excl_list = ", ".join(str(int(x)) for x in sorted(set(excl)))

cpp_code = r'''
#include "mpr_net_and_physics.hpp"
#include <atomic>
#include <chrono>
#include <fstream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

using namespace 勣;
using namespace std;

static constexpr int NZ_KEEP7[7] = {0, 1, 2, 3, 5, 6, 7};
static constexpr int NZ_FLIP7[7] = {2, 1, 0, 4, 3, 5, 6};
static constexpr int NZ_INV7[8]  = {0, 1, 2, 3, -1, 4, 5, 6};
static constexpr int NZ_MAX_NODES = 2048;
static constexpr int NZ_MAX_EDGES = 2048 * 64;
static constexpr int NZ_ROOT_ARMS = 12;
static constexpr int NZ_INT_ARMS  = 8;
static constexpr float NZ_TEMP_PRIOR = 1.12f;
static constexpr float NZ_PUCT_ROOT  = 1.10f;
static constexpr float NZ_PUCT_INT   = 0.60f;
static constexpr float NZ_FPU        = 0.30f;
static constexpr float NZ_GAMMA      = 0.995f;

static const int64_t EXCLUDED_SEEDS[] = { ''' + excl_list + r''' };
static constexpr int N_EXCLUDED = (int)(sizeof(EXCLUDED_SEEDS) / sizeof(EXCLUDED_SEEDS[0]));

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

static inline uint16_t f32_to_f16(float f) {
    uint32_t x; memcpy(&x, &f, 4);
    uint32_t sign = (x >> 16) & 0x8000u;
    int exp = (int)((x >> 23) & 0xFFu) - 127 + 15;
    uint32_t mant = x & 0x7FFFFFu;
    if (exp <= 0) return (uint16_t)sign;
    if (exp >= 31) return (uint16_t)(sign | 0x7C00u);
    return (uint16_t)(sign | ((uint32_t)exp << 10) | ((mant + 0x1000u) >> 13));
}

static constexpr int REC_LEN = 550;
struct CompactRec { uint16_t h[REC_LEN]; };

struct Rng64 {
    uint64_t s;
    inline uint64_t next() { uint64_t x = s; x ^= x << 13; x ^= x >> 7; x ^= x << 17; return s = x; }
    inline float uf() { return (next() >> 40) * (1.0f / 16777216.0f); }
    inline int ri(int b) { return (int)(next() % (uint64_t)b); }
    inline float gamma03() {
        float u1 = max(1e-6f, uf()), u2 = max(1e-6f, uf());
        float g13 = -logf(u1) * (0.7f + 0.6f * u2);
        return g13 * powf(max(1e-6f, uf()), 3.333333f);
    }
};

static inline bool is_excluded_seed(int64_t sd) {
    for (int i = 0; i < N_EXCLUDED; ++i) if (EXCLUDED_SEEDS[i] == sd) return true;
    return false;
}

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

static inline float nz_vs(float v) { return 0.30f + 0.70f * (1.0f - v * v); }

// Exact V113 smooth blocking-aware timeout risk shaping (100% symmetric between team 0 and team 1!)
static inline void nz_dv(const 凜& tr, const 刢& g, float& v) {
    if (min(g.凇[0], g.凇[1]) < 48) {
        auto trisk = [&](int s) -> float {
            int tm = g.凇[s];
            if (tm >= 48) return 0.0f;
            float ef = 1e9f;
            int e0 = 2 * (1 - s);
            for (int k = 0; k < 2; ++k) {
                const 剋& p = g.匊[2 * s + k];
                double cx = tr.劊[p.冺].x, cy = tr.劊[p.冺].y;
                double sx = cx - p.x, sy = cy - p.y;
                double s2 = sx * sx + sy * sy;
                float pen = 0.0f;
                for (int j = 0; j < 2; ++j) {
                    double ex = g.匊[e0 + j].x, ey = g.匊[e0 + j].y;
                    double ed = sqrt((cx - ex) * (cx - ex) + (cy - ey) * (cy - ey));
                    if (ed < 3000.0) pen += 20.0f * (float)(1.0 - ed * (1.0 / 3000.0));
                    if (s2 > 1.0) {
                        double t = max(0.0, min(1.0, ((ex - p.x) * sx + (ey - p.y) * sy) / s2));
                        if (t > 0.1 && t < 0.95) {
                            double dx = ex - (p.x + sx * t), dy = ey - (p.y + sy * t);
                            double sd = sqrt(dx * dx + dy * dy);
                            if (sd < 1600.0) pen += 10.0f * (float)(1.0 - sd * (1.0 / 1600.0));
                        }
                    }
                }
                float ep = (float)凳(tr, p) + pen;
                if (ep < ef) ef = ep;
            }
            float m = (float)tm - ef;
            if (m < 24.0f) {
                float q = max(0.0f, min(1.0f, (24.0f - m) * (1.0f / 32.0f)));
                float r = 0.45f * q * q;
                return r > 0.92f ? 0.92f : r;
            }
            return 0.0f;
        };
        float r0 = trisk(0), r1 = trisk(1);
        if (r0 > 0.0f || r1 > 0.0f) v = (1.0f - r0 - r1 + 2.0f * r0 * r1) * v + (r1 - r0);
    }
    if (min(g.凇[0], g.凇[1]) <= 15) {
        int a = (min(凳(tr, g.匊[0]), 凳(tr, g.匊[1])) > g.凇[0]);
        int b = (min(凳(tr, g.匊[2]), 凳(tr, g.匊[3])) > g.凇[1]);
        if (a | b) v = 0.98f * (a != b ? (float)(b - a) : (float)((g.凇[0] > g.凇[1]) - (g.凇[0] < g.凇[1])));
    }
}

static inline bool nz_step_lattice(const 凜& tr, const 刢& in_g, 刢& out_g, const uint8_t* o, int a0, int a1) {
    out_g = in_g;
    Move mv[4];
    for (int t = 0; t < 2; ++t) {
        for (int k = 0; k < 2; ++k) {
            int p = o[2 * t + k];
            int a = t ? a1 : a0;
            int act = k ? (a & 7) : (a >> 3);
            double h = 0.0;
            int u = 凷(tr, in_g, p, o[2 - 2 * t], !k, act, h);
            if (in_g.匊[p].a >= 0 && act >= 0 && act < 6) {
                double dh = 凄(in_g.匊[p].剮, h);
                if (fabs(dh) > 凕 - 1e-6) h = 击(in_g.匊[p].剮 + (dh > 0 ? 19.0 * 凒 : -19.0 * 凒));
            }
            mv[p] = {floor(in_g.匊[p].x + 勣::cos(h) * 1e5 + 0.5),
                     floor(in_g.匊[p].y + 勣::sin(h) * 1e5 + 0.5), u};
        }
    }
    return out_g.匮(mv);
}

struct NzArm { float P, W; int N, a; };
struct NzNode {
    刢 g;
    float r, v;
    int n, edge_off;
    uint8_t k[2], term, o[4];
    NzArm c[2][NZ_INT_ARMS];
};

struct Worker {
    勯::Net net;
    凜 tr;
    NzNode nodes[NZ_MAX_NODES];
    NzArm root_c[2][NZ_ROOT_ARMS];
    int edges[NZ_MAX_EDGES];
    int n_nodes = 0, n_edges = 0;
    Rng64 rng;
    int fast_vis, deep_vis, pov_flip = 0;
    float deep_prob, cf_prob;
    uint64_t eval_cnt = 0;

    inline NzArm* arms(int idx, int side) { return idx == 0 ? root_c[side] : nodes[idx].c[side]; }
    inline const NzArm* arms(int idx, int side) const { return idx == 0 ? root_c[side] : nodes[idx].c[side]; }

    inline int select_arm(int idx, int side, float q) const {
        const NzNode& X = nodes[idx];
        const NzArm* c = arms(idx, side);
        int k = X.k[side], best = 0;
        float fpu = (side ? -X.v : X.v) - NZ_FPU * nz_vs(X.v), best_s = -1e30f;
        for (int i = 0; i < k; ++i) {
            float s = c[i].N ? (c[i].W / c[i].N + q * c[i].P / (1 + c[i].N)) : (fpu + q * c[i].P);
            if (s > best_s) { best_s = s; best = i; }
        }
        return best;
    }

    void expand(int idx_n, int d, const float* own_l, const float* opp_l, bool add_noise) {
        NzNode& X = nodes[idx_n];
        uint8_t mask[2][2][8];
        bool sh[4]; 凹(X.g, sh);
        for (int k = 0; k < 2; ++k) {
            凶(X.g.匊[X.o[k]], sh[X.o[k]], mask[0][k]);
            凶(X.g.匊[X.o[2 + k]], sh[X.o[2 + k]], mask[1][k]);
        }
        int cap = (d == 0) ? NZ_ROOT_ARMS : NZ_INT_ARMS;
        const float* lptr[2] = {own_l, opp_l};
        for (int side = 0; side < 2; ++side) {
            int acts[49], na = 0;
            float sc[49], mx = -1e30f;
            for (int a = 0; a < 7; ++a) {
                int a8 = NZ_KEEP7[a];
                if (!mask[side][0][a8]) continue;
                for (int b = 0; b < 7; ++b) {
                    int b8 = NZ_KEEP7[b];
                    if (!mask[side][1][b8]) continue;
                    float z = lptr[side][7 * a + b];
                    acts[na] = (a8 << 3) | b8; sc[na] = z;
                    if (z > mx) mx = z;
                    ++na;
                }
            }
            if (na == 0) { X.k[side] = 0; continue; }
            int K = min(cap, na);
            int ord[49]; for (int i = 0; i < na; ++i) ord[i] = i;
            partial_sort(ord, ord + K, ord + na, [&](int u, int v){ return sc[u] > sc[v]; });

            // V113-style reserve guarantee: ensure SHIELD (both pods) and at root BOOST (both pods) aren't pruned!
            static constexpr int RSV[4] = {6, 14, 7, 15}; // pod0-sh, pod1-sh, pod0-boost, pod1-boost
            int nrsv = (d == 0) ? 4 : 2;
            int tail = K - 1;
            for (int ri = 0; ri < nrsv && tail >= 2; ++ri) {
                int pod = RSV[ri] >> 3, act8 = RSV[ri] & 7;
                if (!mask[side][pod][act8]) continue;
                bool has = false;
                for (int i = 0; i < K; ++i) if ((pod ? (acts[ord[i]] & 7) : (acts[ord[i]] >> 3)) == act8) { has = true; break; }
                if (!has) {
                    int best_r = -1;
                    for (int i = K; i < na; ++i)
                        if ((pod ? (acts[ord[i]] & 7) : (acts[ord[i]] >> 3)) == act8)
                            if (best_r < 0 || sc[ord[i]] > sc[ord[best_r]]) best_r = i;
                    if (best_r >= 0) { swap(ord[tail], ord[best_r]); --tail; }
                }
            }

            NzArm* dst = arms(idx_n, side);
            float sum_p = 0.0f, inv_t = 1.0f / NZ_TEMP_PRIOR;
            for (int i = 0; i < K; ++i) {
                float p = expf((sc[ord[i]] - mx) * inv_t);
                dst[i] = {p, 0.0f, 0, acts[ord[i]]};
                sum_p += p;
            }
            for (int i = 0; i < K; ++i) dst[i].P /= sum_p;
            if (add_noise && K > 1) {
                // KataGo-clean Dirichlet noise: lighter 0.14 mix & never boost forced tail RSV arms!
                float dir[NZ_ROOT_ARMS], ds = 0.0f;
                int nk = min(K, tail + 1);
                for (int i = 0; i < nk; ++i) { dir[i] = rng.gamma03(); ds += dir[i]; }
                if (ds > 1e-8f) for (int i = 0; i < nk; ++i) dst[i].P = 0.86f * dst[i].P + 0.14f * (dir[i] / ds);
                float sp = 0.0f; for (int i = 0; i < K; ++i) sp += dst[i].P;
                if (sp > 1e-8f) for (int i = 0; i < K; ++i) dst[i].P /= sp;
            }
            X.k[side] = (uint8_t)K;
        }
    }

    float eval_node(int idx_n, int d, bool sym4_root = false) {
        NzNode& X = nodes[idx_n];
        if (X.term) { X.v = 0.0f; X.k[0] = X.k[1] = 0; return 0.0f; }
        alignas(64) float f[256];
        float l[98] = {};
        int o_tmp[4] = {};
        if (d == 0) {
            float lo[98] = {};
            if (sym4_root) {
                float s = 0.0f, v = 0.0f;
                凑(tr, X.g, 0, f, o_tmp);
                for (int m = 0; m < 2; ++m) {
                    if (m) 凯(f);
                    float t[98]; net.劻(f, t, &v); s += v;
                    for (int a = 0; a < 7; ++a) for (int b = 0; b < 7; ++b)
                        l[7 * a + b] += t[7 * (m ? NZ_FLIP7[a] : a) + (m ? NZ_FLIP7[b] : b)];
                }
                凑(tr, X.g, 1, f);
                for (int m = 0; m < 2; ++m) {
                    if (m) 凯(f);
                    float t[98]; net.劻(f, t, &v); s -= v;
                    for (int a = 0; a < 7; ++a) for (int b = 0; b < 7; ++b)
                        lo[7 * a + b] += t[7 * (m ? NZ_FLIP7[a] : a) + (m ? NZ_FLIP7[b] : b)];
                }
                eval_cnt += 4;
                X.v = 0.25f * s;
                for (int i = 0; i < 49; ++i) { l[i] *= 0.5f; lo[i] *= 0.5f; }
            } else {
                float v0 = 0.0f, v1 = 0.0f;
                凑(tr, X.g, 0, f, o_tmp);
                net.劻(f, l, &v0);
                凑(tr, X.g, 1, f);
                net.劻(f, lo, &v1);
                eval_cnt += 2;
                X.v = 0.5f * (v0 - v1);
            }
            nz_dv(tr, X.g, X.v);
            for (int k = 0; k < 4; ++k) X.o[k] = (uint8_t)o_tmp[k];
            // KataGo PCR rule: add Dirichlet noise ONLY on deep (full-search) turns, NEVER on fast turns!
            expand(idx_n, 0, l, lo, sym4_root);
            return X.v;
        }
        // V113 odd-depth value-only leaf (using randomized pov_flip for 100% zero-sum symmetry!)
        if (d & 1) {
            int pov = 1 ^ pov_flip;
            凑(tr, X.g, pov, f, o_tmp);
            net.劻(f, nullptr, &X.v);
            ++eval_cnt;
            if (pov == 1) { X.v = -X.v; swap(o_tmp[0], o_tmp[2]); swap(o_tmp[1], o_tmp[3]); }
            nz_dv(tr, X.g, X.v);
            for (int k = 0; k < 4; ++k) X.o[k] = (uint8_t)o_tmp[k];
            X.k[0] = X.k[1] = 0;
            return X.v;
        } else {
            int pov = 0 ^ pov_flip;
            凑(tr, X.g, pov, f, o_tmp);
            net.劻(f, l, &X.v);
            ++eval_cnt;
            if (pov == 1) { X.v = -X.v; swap(o_tmp[0], o_tmp[2]); swap(o_tmp[1], o_tmp[3]); }
            nz_dv(tr, X.g, X.v);
            for (int k = 0; k < 4; ++k) X.o[k] = (uint8_t)o_tmp[k];
            if (pov == 0) expand(idx_n, d, l, l + 49, false);
            else          expand(idx_n, d, l + 49, l, false);
            return X.v;
        }
    }

    void mcts_iter() {
        int pn[64], pi[64], pj[64], d = 0, x = 0;
        float V = 0.0f;
        for (;;) {
            NzNode& X = nodes[x];
            if (d >= 48 || X.term) { V = X.v; break; }
            if (!X.k[0]) {
                // V113 2nd visit to odd-depth leaf: run opposite-POV full eval + exact dv1 zero-sum backprop correction!
                alignas(64) float f[256]; float l[98], v0 = 0.0f;
                int pov = 0 ^ pov_flip;
                凑(tr, X.g, pov, f);
                net.劻(f, l, &v0);
                ++eval_cnt;
                if (pov == 1) v0 = -v0;
                nz_dv(tr, X.g, v0);
                float dv1 = 0.5f * (v0 - X.v);
                X.v += dv1;
                if (X.n == 1) {
                    float u = dv1;
                    for (int t = d - 1; t >= 0; --t) {
                        u *= NZ_GAMMA;
                        arms(pn[t], 0)[pi[t]].W += u;
                        arms(pn[t], 1)[pj[t]].W -= u;
                    }
                }
                if (pov == 0) expand(x, d, l, l + 49, false);
                else          expand(x, d, l + 49, l, false);
            }
            if (!X.k[0] || !X.k[1]) { V = X.v; break; }
            float q = (d ? NZ_PUCT_INT : NZ_PUCT_ROOT) * sqrtf((float)max(1, X.n)) * nz_vs(X.v);
            int i = select_arm(x, 0, q), j = select_arm(x, 1, q);
            int kk = X.k[0] * X.k[1];
            if (X.edge_off < 0) {
                if (n_edges + kk > NZ_MAX_EDGES) { V = X.v; break; }
                X.edge_off = n_edges; n_edges += kk;
                memset(edges + X.edge_off, -1, kk * sizeof(int));
            }
            int eidx = X.edge_off + i * X.k[1] + j;
            pn[d] = x; pi[d] = i; pj[d] = j; ++d;
            if (edges[eidx] < 0) {
                if (n_nodes >= NZ_MAX_NODES) { V = X.v; break; }
                int cid = n_nodes++;
                edges[eidx] = cid;
                NzNode& C = nodes[cid];
                C = {}; C.n = 1; C.edge_off = -1;
                C.term = nz_step_lattice(tr, X.g, C.g, X.o, arms(x, 0)[i].a, arms(x, 1)[j].a) ? 1 : 0;
                if (C.term) {
                    C.v = 0.0f;
                    C.r = (C.g.卷 == 刐) ? 0.0f : (C.g.卷 ? -1.0f : 1.0f);
                    V = 0.0f;
                } else {
                    C.r = 0.0f;
                    V = eval_node(cid, d);
                }
                break;
            }
            int cid = edges[eidx];
            if (nodes[cid].term) { V = 0.0f; break; }
            x = cid;
        }
        for (int t = d - 1; t >= 0; --t) {
            NzNode& X = nodes[pn[t]];
            int cid = edges[X.edge_off + pi[t] * X.k[1] + pj[t]];
            V = nodes[cid].r + NZ_GAMMA * V;
            arms(pn[t], 0)[pi[t]].N++; arms(pn[t], 0)[pi[t]].W += V;
            arms(pn[t], 1)[pj[t]].N++; arms(pn[t], 1)[pj[t]].W -= V;
            X.n++;
        }
    }

    void solve_root_nash(float out_p[NZ_ROOT_ARMS], float out_q[NZ_ROOT_ARMS], float& out_v) const {
        const NzNode& Z = nodes[0];
        int R = Z.k[0], C = Z.k[1];
        for (int i = 0; i < R; ++i) out_p[i] = 0.0f;
        for (int j = 0; j < C; ++j) out_q[j] = 0.0f;
        if (R <= 0 || C <= 0) { out_v = Z.v; return; }
        int ri[NZ_ROOT_ARMS], cj[NZ_ROOT_ARMS], r = 0, c = 0;
        for (int i = 0; i < R; ++i) if (root_c[0][i].N > 0) ri[r++] = i;
        for (int j = 0; j < C; ++j) if (root_c[1][j].N > 0) cj[c++] = j;
        if (r == 0 || c == 0) { out_p[0] = 1.0f; out_q[0] = 1.0f; out_v = Z.v; return; }
        if (r == 1 && c == 1) {
            out_p[ri[0]] = 1.0f; out_q[cj[0]] = 1.0f;
            out_v = root_c[0][ri[0]].W / root_c[0][ri[0]].N;
            return;
        }
        float qi[NZ_ROOT_ARMS], qj[NZ_ROOT_ARMS];
        for (int a = 0; a < r; ++a) qi[a] = root_c[0][ri[a]].W / root_c[0][ri[a]].N;
        for (int b = 0; b < c; ++b) qj[b] = -root_c[1][cj[b]].W / root_c[1][cj[b]].N;
        float M[NZ_ROOT_ARMS * NZ_ROOT_ARMS];
        for (int a = 0; a < r; ++a) {
            for (int b = 0; b < c; ++b) {
                int cid = (Z.edge_off >= 0) ? edges[Z.edge_off + ri[a] * C + cj[b]] : -1;
                if (cid >= 0) {
                    const NzNode& Ch = nodes[cid];
                    if (Ch.term) M[a * c + b] = Ch.r;
                    else {
                        double ws = Ch.v; int ns = 1;
                        for (int k = 0; k < Ch.k[0]; ++k) { ws += Ch.c[0][k].W; ns += Ch.c[0][k].N; }
                        M[a * c + b] = (float)(ws / ns);
                    }
                } else {
                    M[a * c + b] = 0.5f * (qi[a] + qj[b]);
                }
            }
        }
        float p[NZ_ROOT_ARMS] = {}, q[NZ_ROOT_ARMS] = {}, rp[NZ_ROOT_ARMS] = {}, rq[NZ_ROOT_ARMS] = {};
        float sp[NZ_ROOT_ARMS] = {}, sq[NZ_ROOT_ARMS] = {};
        for (int a = 0; a < r; ++a) p[a] = 1.0f / r;
        for (int b = 0; b < c; ++b) q[b] = 1.0f / c;
        for (int it = 0; it < 160; ++it) {
            float ev = 0.0f, ui[NZ_ROOT_ARMS] = {}, uj[NZ_ROOT_ARMS] = {};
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
        float np_s[NZ_ROOT_ARMS], nq_s[NZ_ROOT_ARMS];
        for (int a = 0; a < r; ++a) { np_s[a] = sum_p > 1e-9f ? (sp[a] / sum_p) : (1.0f / r); out_p[ri[a]] = np_s[a]; }
        for (int b = 0; b < c; ++b) { nq_s[b] = sum_q > 1e-9f ? (sq[b] / sum_q) : (1.0f / c); out_q[cj[b]] = nq_s[b]; }
        float vn = 0.0f;
        for (int a = 0; a < r; ++a) for (int b = 0; b < c; ++b) vn += np_s[a] * M[a * c + b] * nq_s[b];
        out_v = max(-1.0f, min(1.0f, vn));
    }

    int sample_action_dist(const float* dist, int K, float temp, bool force_alt) {
        if (K <= 1) return 0;
        int best = 0;
        for (int i = 1; i < K; ++i) if (dist[i] > dist[best]) best = i;
        if (force_alt) { int p = rng.ri(K - 1); if (p >= best) ++p; return p; }
        if (temp <= 0.05f) return best;
        float w[NZ_ROOT_ARMS], sw = 0.0f, inv_t = 1.0f / temp;
        for (int i = 0; i < K; ++i) { w[i] = (dist[i] > 1e-6f) ? powf(dist[i], inv_t) : 0.0f; sw += w[i]; }
        if (sw <= 0.0f) return best;
        float r = rng.uf() * sw, acc = 0.0f;
        for (int i = 0; i < K; ++i) { acc += w[i]; if (r <= acc) return i; }
        return best;
    }

    bool play_one_game(std::vector<CompactRec>& out_recs) {
        int xy[16] = {}, n_cp = 4;
        if (rng.uf() < 0.70f) {
            int64_t sd = 0;
            do { sd = (int64_t)(rng.next() % 2000000000ULL) + 1; } while (is_excluded_seed(sd));
            uint64_t jrng = ((uint64_t)sd ^ 0x5DEECE66DULL) & ((1ULL << 48) - 1);
            const BaseMap& bm = OFFICIAL_MAPS[java_next_int(jrng, 13)];
            n_cp = bm.n; int rot = java_next_int(jrng, n_cp);
            for (int i = 0; i < n_cp; ++i) {
                int src = (i + n_cp - rot) % n_cp;
                xy[2 * i]     = bm.xy[2 * src] + java_next_int(jrng, 61) - 30;
                xy[2 * i + 1] = bm.xy[2 * src + 1] + java_next_int(jrng, 59) - 30;
            }
        } else {
            n_cp = 3 + rng.ri(4);
            for (int i = 0; i < n_cp; ++i) {
                for (int tries = 0; tries < 64; ++tries) {
                    int px = 1400 + rng.ri(13200), py = 1400 + rng.ri(6200);
                    bool ok = true;
                    for (int j = 0; j < i; ++j) {
                        double dx = px - xy[2 * j], dy = py - xy[2 * j + 1];
                        if (dx * dx + dy * dy < 2200.0 * 2200.0) { ok = false; break; }
                    }
                    if (ok || tries == 63) { xy[2 * i] = px; xy[2 * i + 1] = py; break; }
                }
            }
        }

        tr.init(3, n_cp, xy);
        刢 g = {};
        g.n = n_cp; g.動 = 3; g.十 = 3 * n_cp; g.冹 = 200; g.冸 = 500;
        for (int i = 0; i < n_cp; ++i) { g.劍[i] = xy[2 * i]; g.劎[i] = xy[2 * i + 1]; }
        g.凇[0] = g.凇[1] = 100;
        double dx = xy[2] - xy[0], dy = xy[3] - xy[1], dd = std::sqrt(dx * dx + dy * dy);
        dx /= dd; dy /= dd;
        static const double SM[4][2] = {{500,-500},{-500,500},{1500,-1500},{-1500,1500}};
        int swap_lanes = rng.ri(2);
        for (int p = 0; p < 4; ++p) {
            int sp = swap_lanes ? (p ^ 2) : p;
            剋& pod = g.匊[p]; pod = {};
            pod.x = std::round(xy[0] + dy * SM[sp][0]); pod.y = std::round(xy[1] + dx * SM[sp][1]);
            pod.a = -1.0; pod.剮 = -1.0 * 凒; pod.冺 = 1 % n_cp; pod.凢 = true;
        }

        std::vector<CompactRec> hist;
        hist.reserve(96);
        int cf_fork_turn = (cf_prob > 0.0f && rng.uf() < 0.25f) ? (10 + rng.ri(110)) : -1;
        int turn = 1;
        while (!g.劝 && turn <= 500) {
            pov_flip = rng.ri(2);
            bool low_t = (min(g.凇[0], g.凇[1]) <= 55);
            bool is_deep = (rng.uf() < (low_t ? max(deep_prob, 0.50f) : deep_prob));
            bool do_cf = (turn == cf_fork_turn);
            if (do_cf) hist.clear();
            int cap = is_deep ? deep_vis : fast_vis;
            n_nodes = 1; n_edges = 0;
            nodes[0] = {}; nodes[0].g = g; nodes[0].n = 1; nodes[0].edge_off = -1;
            eval_node(0, 0, is_deep);
            for (int it = 1; it < cap && n_nodes < NZ_MAX_NODES - 2 && n_edges < NZ_MAX_EDGES - 144; ++it) mcts_iter();

            const NzNode& Z = nodes[0];
            float nash_p[NZ_ROOT_ARMS] = {}, nash_q[NZ_ROOT_ARMS] = {}, v_nash = Z.v;
            float mix_p[NZ_ROOT_ARMS] = {}, mix_q[NZ_ROOT_ARMS] = {};
            double sw = 0.0, sn0 = 0.0, sn1 = 0.0;
            for (int i = 0; i < Z.k[0]; ++i) { sw += root_c[0][i].W; sn0 += root_c[0][i].N; }
            for (int j = 0; j < Z.k[1]; ++j) { sn1 += root_c[1][j].N; }
            if (Z.k[0] > 0 && Z.k[1] > 0) {
                solve_root_nash(nash_p, nash_q, v_nash);
                for (int i = 0; i < Z.k[0]; ++i)
                    mix_p[i] = 0.65f * nash_p[i] + 0.35f * (sn0 > 0.0 ? (float)(root_c[0][i].N / sn0) : (1.0f / Z.k[0]));
                for (int j = 0; j < Z.k[1]; ++j)
                    mix_q[j] = 0.65f * nash_q[j] + 0.35f * (sn1 > 0.0 ? (float)(root_c[1][j].N / sn1) : (1.0f / Z.k[1]));
            }
            if (!do_cf && (is_deep || (low_t && rng.uf() < 0.45f) || rng.uf() < 0.15f) && Z.k[0] > 0 && Z.k[1] > 0 && sn0 >= 8.0 && sn1 >= 8.0) {
                float raw[REC_LEN];
                凑(tr, Z.g, 0, raw);
                凑(tr, Z.g, 1, raw + 224);
                uint8_t mask[2][2][8]; bool sh[4]; 凹(Z.g, sh);
                for (int k = 0; k < 2; ++k) {
                    凶(Z.g.匊[Z.o[k]], sh[Z.o[k]], mask[0][k]);
                    凶(Z.g.匊[Z.o[2 + k]], sh[Z.o[2 + k]], mask[1][k]);
                }
                float* pu = raw + 448; float* po = raw + 497;
                for (int a = 0; a < 7; ++a) for (int b = 0; b < 7; ++b) {
                    pu[7 * a + b] = (mask[0][0][NZ_KEEP7[a]] && mask[0][1][NZ_KEEP7[b]]) ? 0.0f : -1.0f;
                    po[7 * a + b] = (mask[1][0][NZ_KEEP7[a]] && mask[1][1][NZ_KEEP7[b]]) ? 0.0f : -1.0f;
                }
                double su = 0.0, so = 0.0;
                for (int i = 0; i < Z.k[0]; ++i) {
                    int p0 = NZ_INV7[root_c[0][i].a >> 3], p1 = NZ_INV7[root_c[0][i].a & 7];
                    if (p0 >= 0 && p1 >= 0 && pu[7 * p0 + p1] >= 0.0f) { pu[7 * p0 + p1] += mix_p[i]; su += mix_p[i]; }
                }
                for (int j = 0; j < Z.k[1]; ++j) {
                    int p0 = NZ_INV7[root_c[1][j].a >> 3], p1 = NZ_INV7[root_c[1][j].a & 7];
                    if (p0 >= 0 && p1 >= 0 && po[7 * p0 + p1] >= 0.0f) { po[7 * p0 + p1] += mix_q[j]; so += mix_q[j]; }
                }
                if (su > 1e-5 && so > 1e-5) {
                    for (int i = 0; i < 49; ++i) {
                        if (pu[i] >= 0.0f) pu[i] = (float)(pu[i] / su);
                        if (po[i] >= 0.0f) po[i] = (float)(po[i] / so);
                    }
                    float v_vis = (sn0 > 0.0) ? (float)max(-1.0, min(1.0, sw / sn0)) : Z.v;
                    raw[546] = 0.50f * v_nash + 0.50f * v_vis;
                    raw[547] = 0.0f;
                    raw[548] = is_deep ? 1.0f : 0.0f;
                    raw[549] = (float)turn;
                    CompactRec cr;
                    for (int i = 0; i < REC_LEN; ++i) cr.h[i] = f32_to_f16(raw[i]);
                    hist.push_back(cr);
                }
            }

            float temp = (turn <= 8) ? 0.85f : (turn <= 18 ? 0.20f : 0.0f);
            int cf_side = do_cf ? rng.ri(2) : -1;
            int i0 = (Z.k[0] > 0) ? sample_action_dist(temp <= 0.05f ? nash_p : mix_p, Z.k[0], temp, cf_side == 0) : 0;
            int i1 = (Z.k[1] > 0) ? sample_action_dist(temp <= 0.05f ? nash_q : mix_q, Z.k[1], temp, cf_side == 1) : 0;
            int a0 = (Z.k[0] > 0) ? root_c[0][i0].a : 0;
            int a1 = (Z.k[1] > 0) ? root_c[1][i1].a : 0;
            刢 ng; nz_step_lattice(tr, g, ng, Z.o, a0, a1);
            g = ng; ++turn;
        }

        if (g.劝 && g.卷 != 刐 && !hist.empty()) {
            uint16_t zh = f32_to_f16((g.卷 == 0) ? 1.0f : -1.0f);
            for (auto& cr : hist) { cr.h[547] = zh; out_recs.push_back(cr); }
            return true;
        }
        return false;
    }
};

int main(int argc, char** argv) {
    string w_path, out_path;
    int n_games = 1000, n_threads = 10, fast_vis = 192, deep_vis = 1024;
    float deep_prob = 0.25f, cf_prob = 0.06f;
    uint64_t seed = 20261208ULL;

    for (int i = 1; i < argc; ++i) {
        string a = argv[i];
        if (a == "--weights" && i + 1 < argc) w_path = argv[++i];
        else if (a == "--out" && i + 1 < argc) out_path = argv[++i];
        else if (a == "--games" && i + 1 < argc) n_games = atoi(argv[++i]);
        else if (a == "--threads" && i + 1 < argc) n_threads = atoi(argv[++i]);
        else if (a == "--fast-vis" && i + 1 < argc) fast_vis = atoi(argv[++i]);
        else if (a == "--deep-vis" && i + 1 < argc) deep_vis = atoi(argv[++i]);
        else if (a == "--deep-prob" && i + 1 < argc) deep_prob = (float)atof(argv[++i]);
        else if (a == "--cf-prob" && i + 1 < argc) cf_prob = (float)atof(argv[++i]);
        else if (a == "--seed" && i + 1 < argc) seed = strtoull(argv[++i], nullptr, 10);
    }
    if (w_path.empty() || out_path.empty()) {
        fprintf(stderr, "Usage: novazero_sp_v113 --weights <w.txt> --out <out.f16> [--games N --threads T]\n");
        return 1;
    }
    ifstream ifs(w_path);
    string w_str((istreambuf_iterator<char>(ifs)), istreambuf_iterator<char>());
    while (!w_str.empty() && (w_str.back() == '\n' || w_str.back() == '\r' || w_str.back() == ' ')) w_str.pop_back();

    FILE* fp = fopen(out_path.c_str(), "wb");
    if (!fp) { fprintf(stderr, "Failed to open %s\n", out_path.c_str()); return 2; }

    atomic<int> games_done{0};
    atomic<uint64_t> tot_samples{0}, tot_evals{0};
    mutex io_mtx;
    auto t0 = chrono::steady_clock::now();

    vector<thread> pool;
    for (int t = 0; t < n_threads; ++t) {
        pool.emplace_back([&, t]() {
            auto w = make_unique<Worker>();
            {
                lock_guard<mutex> lk(io_mtx);
                if (!w->net.load(w_str.c_str())) { fprintf(stderr, "Thread %d net load failed!\n", t); exit(3); }
            }
            w->rng.s = seed ^ ((uint64_t)(t + 1) * 0x9E3779B97F4A7C15ULL);
            w->fast_vis = fast_vis; w->deep_vis = deep_vis; w->deep_prob = deep_prob; w->cf_prob = cf_prob;
            vector<CompactRec> buf;
            buf.reserve(4096);
            while (true) {
                int g_idx = games_done.fetch_add(1);
                if (g_idx >= n_games) break;
                w->play_one_game(buf);
                if (buf.size() >= 2048) {
                    lock_guard<mutex> lk(io_mtx);
                    fwrite(buf.data(), sizeof(CompactRec), buf.size(), fp);
                    tot_samples.fetch_add(buf.size());
                    buf.clear();
                }
                if ((g_idx + 1) % max(500, n_games / 14) == 0 || g_idx + 1 == n_games) {
                    double dt = chrono::duration<double>(chrono::steady_clock::now() - t0).count();
                    lock_guard<mutex> lk(io_mtx);
                    fprintf(stderr, "  games %6d/%d | samples=%9llu | %.1f games/s (%.0f/hr) | %.1fs\n",
                            min(g_idx + 1, n_games), n_games, (unsigned long long)tot_samples.load(),
                            (g_idx + 1) / max(1e-6, dt), (g_idx + 1) / max(1e-6, dt) * 3600.0, dt);
                    fflush(stderr);
                }
            }
            if (!buf.empty()) {
                lock_guard<mutex> lk(io_mtx);
                fwrite(buf.data(), sizeof(CompactRec), buf.size(), fp);
                tot_samples.fetch_add(buf.size());
            }
            tot_evals.fetch_add(w->eval_cnt);
        });
    }
    for (auto& th : pool) th.join();
    fclose(fp);
    double dt = chrono::duration<double>(chrono::steady_clock::now() - t0).count();
    printf("DONE! games=%d | samples=%llu | evals=%.2fM (%.2fM/s) | %.1f games/s = %.0f games/hour | time=%.1fs\n",
           n_games, (unsigned long long)tot_samples.load(), tot_evals.load() / 1e6,
           tot_evals.load() / 1e6 / max(1e-6, dt), n_games / max(1e-6, dt),
           n_games / max(1e-6, dt) * 3600.0, dt);
    return 0;
}
'''

cpp_path = OUT / "novazero_sp_v114.cpp"
exe_path = OUT / "novazero_sp_v114.exe"
cpp_path.write_text(cpp_code, encoding="utf-8")

cmd = [
    str(ZIG), "c++", "-std=c++17", "-O3", "-march=native", "-mavx2", "-mfma", "-mbmi2",
    "-mpopcnt", "-mlzcnt", "-fno-math-errno", "-DNDEBUG", "-Wno-everything",
    str(cpp_path), "-o", str(exe_path)
]
r = subprocess.run(cmd, capture_output=True, text=True)
assert r.returncode == 0, f"Build failed:\n{r.stderr[:2500]}"
print(f"SUCCESS! Built {exe_path} ({exe_path.stat().st_size:,} B)", flush=True)
