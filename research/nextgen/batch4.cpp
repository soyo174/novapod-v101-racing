// Compute four V105.1 evaluations using the existing quantizer and packed weights.
// Each SIMD lane is an output channel. One weight vector feeds four accumulators.
namespace 勯 {
namespace batch4 {
constexpr int count = 4, stride = 224;
struct alignas(64) Rows { float data[count][stride]; };

inline __m256i broadcastWord(const void* address) {
    int32_t word;
    memcpy(&word, address, sizeof(word));
    return _mm256_set1_epi32(word);
}

template<bool bytes, bool residual>
void linear(const 刱& layer, const 剌 (&input)[count], Rows& output) {
    const __m256i ones = _mm256_set1_epi16(1);
    constexpr int step = bytes ? 16 : 8;
    for (int block = 0; block < layer.p;) {
        const int width = 匎(layer.p - block);
        for (int row = block; row < block + width; row += 8) {
            __m256i sum[count] = {};
            const int8_t* base = layer.c + block * layer.n + (row - block) * step;
            for (int i = 0; i < layer.n; i += step) {
                const int8_t* w = base + i * width;
                if constexpr (bytes) {
                    const auto weights = reinterpret_cast<const __m256i*>(w);
                    const auto w0 = _mm256_load_si256(weights), w1 = _mm256_load_si256(weights + 1);
                    const auto w2 = _mm256_load_si256(weights + 2), w3 = _mm256_load_si256(weights + 3);
                    for (int b = 0; b < count; ++b) {
                        const auto* x = input[b].u + i;
                        auto p0 = _mm256_maddubs_epi16(broadcastWord(x), w0);
                        auto p1 = _mm256_maddubs_epi16(broadcastWord(x + 4), w1);
                        auto p2 = _mm256_maddubs_epi16(broadcastWord(x + 8), w2);
                        auto p3 = _mm256_maddubs_epi16(broadcastWord(x + 12), w3);
                        auto lo = _mm256_madd_epi16(_mm256_add_epi16(p0, p1), ones);
                        auto hi = _mm256_madd_epi16(_mm256_add_epi16(p2, p3), ones);
                        sum[b] = _mm256_add_epi32(sum[b], _mm256_add_epi32(lo, hi));
                    }
                } else {
                    for (int pair = 0; pair < 4; ++pair) {
                        const auto* wp = reinterpret_cast<const __m128i*>(w + pair * 16);
                        auto weight = _mm256_cvtepi8_epi16(_mm_load_si128(wp));
                        for (int b = 0; b < count; ++b) {
                            auto x = broadcastWord(input[b].s + i + 2 * pair);
                            sum[b] = _mm256_add_epi32(sum[b], _mm256_madd_epi16(x, weight));
                        }
                    }
                }
            }
            for (int b = 0; b < count; ++b) {
                auto bias = _mm256_load_ps(layer.b + row);
                if constexpr (bytes)
                    bias = _mm256_fmadd_ps(_mm256_load_ps(layer.r + row), _mm256_set1_ps(input[b].m), bias);
                auto scale = _mm256_mul_ps(_mm256_load_ps(layer.k + row), _mm256_set1_ps(input[b].x));
                auto y = _mm256_fmadd_ps(_mm256_cvtepi32_ps(sum[b]), scale, bias);
                if constexpr (residual) y = _mm256_add_ps(y, _mm256_load_ps(output.data[b] + row));
                _mm256_store_ps(output.data[b] + row, y);
            }
        }
        block += width;
    }
}

template<bool residual = false>
void applyLayer(const 刱& layer, const 剌 (&q)[count], Rows& output) {
    if (layer.m) linear<false, residual>(layer, q, output);
    else linear<true, residual>(layer, q, output);
}

void evaluate(const Net& net, const Rows& x, float (*policy)[98], float (&value)[count]) {
    Rows h, u, temp;
    剌 q[count];
    const auto* layers = net.L;
    for (int b = 0; b < count; ++b) 匕(x.data[b], layers[0].i, layers[0].n, q[b]);
    applyLayer(layers[0], q, h);
    for (int b = 0; b < count; ++b) 勅(h.data[b], net.卶, layers[1].n, q[b], !layers[1].m);
    for (int block = 0; block < net.勩; ++block) {
        const auto& gate = layers[2 * block + 1];
        const auto& project = layers[2 * block + 2];
        for (int b = 0; b < count; ++b) {
            if (gate.m) 匕(h.data[b], net.卶, gate.n, q[b]);
            else if (block) 化(h.data[b], net.卶, gate.n, q[b]);
        }
        applyLayer(gate, q, temp);
        for (int b = 0; b < count; ++b) {
            勀(temp.data[b], u.data[b], net.劙, project.n, q[b], !project.m);
            if (project.m) 匕(u.data[b], net.劙, project.n, q[b]);
        }
        applyLayer<true>(project, q, h);
    }
    const auto& p = layers[2 * net.勩 + 1];
    const auto& v = layers[2 * net.勩 + 2];
    if (policy) {
        for (int b = 0; b < count; ++b) {
            if (p.m) 匕(h.data[b], net.卶, p.n, q[b]);
            else 化(h.data[b], net.卶, p.n, q[b]);
        }
        applyLayer(p, q, temp);
        for (int b = 0; b < count; ++b) memcpy(policy[b], temp.data[b], sizeof(policy[b]));
    }
    if (!policy || !p.m)
        for (int b = 0; b < count; ++b) 匕(h.data[b], net.卶, v.n, q[b]);
    applyLayer(v, q, temp);
    for (int b = 0; b < count; ++b) {
        float s = net.卪 + net.剪 * x.data[b][net.劭] + 卫(temp.data[b], net.卑, net.卭);
        value[b] = net.劺 & 1 ? tanhf(s * 1.06f) : s;
    }
}
} // namespace batch4
} // namespace 勯
