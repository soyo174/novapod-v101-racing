"""Lossless decoder, PyTorch NetV5 module, and rANS/Base-63248 encoder for NovaPod Net v5."""
import math
import re
import struct
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from pathlib import Path

B = 63248
R0 = 61440
RANGES = [161, 172, 174, 1563, 1565, 8202, 8208, 8231, 8239, 8287, 8304, 55295, 57344, 64975, 65008, 65278, 65280, 65519]

ALPHABET = []
CHAR2ID = {}
for i in range(0, len(RANGES), 2):
    for cp in range(RANGES[i], RANGES[i + 1] + 1):
        CHAR2ID[cp] = len(ALPHABET)
        ALPHABET.append(chr(cp))
assert len(ALPHABET) == B, f"Alphabet size {len(ALPHABET)} != {B}"


def decode_v5(weight_str: str) -> dict:
    assert weight_str[0] == "~"
    d = [CHAR2ID[ord(ch)] for ch in weight_str[1:]]
    n = len(d)
    p = 0
    ver = d[p]; p += 1
    assert ver == 5
    bits = d[p]; p += 1
    flags, nb, ni, wi, df, npol, vh, ei = d[p:p + 8]
    p += 8
    nl = 2 * nb + 3

    b_rem = 0
    h_shift = 32 - bits
    u_buf = 0

    def read_f():
        nonlocal p, b_rem, u_buf
        r = 0
        w = bits
        while w > 0:
            if b_rem == 0:
                u_buf = (d[p] * B + d[p + 1]) * B + d[p + 2]
                p += 3
                b_rem = 47
            t = min(w, b_rem)
            b_rem -= t
            w -= t
            r = (r << t) | ((u_buf >> b_rem) & ((1 << t) - 1))
        k = (r << h_shift) & 0xFFFFFFFF
        return struct.unpack("<f", struct.pack("<I", k))[0]

    layers = []
    for l in range(nl):
        e = (0 < l <= 2 * nb)
        o_flag = e and (l % 2 == 0)
        in_d = ni if l == 0 else (df if o_flag else wi)
        out_d = wi if (l == 0 or o_flag) else (2 * df if e else (npol if l == nl - 2 else vh))
        scale = np.array([read_f() for _ in range(out_d)], dtype=np.float32)
        bias = np.array([read_f() for _ in range(out_d)], dtype=np.float32)
        layers.append({"in": in_d, "out": out_d, "scale": scale, "bias": bias})

    v2 = np.array([read_f() for _ in range(vh)], dtype=np.float32)
    vb = np.float32(read_f())
    ae = np.float32(read_f())

    for l in range(nl):
        m_off = d[p] - 16384; p += 1
        K = d[p]; p += 1
        fq = d[p:p + K]; p += K
        cd = []
        sy = [0] * 4096
        c = 0
        for i in range(K):
            cd.append(c)
            for _ in range(fq[i]):
                sy[c] = i
                c += 1
        assert c == 4096
        x = d[p] * B + d[p + 1]; p += 2
        in_d, out_d = layers[l]["in"], layers[l]["out"]
        qmat = np.empty((out_d, in_d), dtype=np.int32)
        for o in range(out_d):
            for i in range(in_d):
                v = x & 4095
                y = sy[v]
                x = fq[y] * (x >> 12) + v - cd[y]
                if x < R0:
                    x = x * B + d[p]; p += 1
                qmat[o, i] = y + m_off
        assert x == R0, f"Layer {l} final rANS state {x} != {R0}"
        layers[l]["q"] = qmat
        layers[l]["w"] = qmat.astype(np.float32) * layers[l]["scale"][:, None]

    assert p == n, f"Unread symbols: {p} != {n}"
    return dict(
        bits=bits, flags=flags, nb=nb, ni=ni, wi=wi, df=df, npol=npol, vh=vh, ei=ei,
        layers=layers, v2=v2, vb=vb, ae=ae,
    )


def _quantize_freqs_4096(counts: np.ndarray) -> np.ndarray:
    """Scale nonnegative integer counts to sum exactly to 4096 with every nonzero count >= 1."""
    nz = counts > 0
    total = int(counts.sum())
    scaled = counts.astype(np.float64) * (4096.0 / total)
    fq = np.floor(scaled).astype(np.int64)
    fq[nz & (fq == 0)] = 1
    diff = 4096 - int(fq.sum())
    if diff > 0:
        frac = scaled - fq
        frac[~nz] = -1e9
        order = np.argsort(-frac)
        for idx in order[:diff]:
            fq[idx] += 1
    elif diff < 0:
        # Remove from largest counts with fq > 1
        while diff < 0:
            cand = np.where(fq > 1)[0]
            # Pick symbol with smallest fractional excess
            idx = cand[np.argmax(fq[cand] - scaled[cand])]
            fq[idx] -= 1
            diff += 1
    assert int(fq.sum()) == 4096 and np.all(fq[nz] >= 1)
    return fq.astype(np.int32)


def encode_v5(spec: dict) -> str:
    """Encode a decoded/quantized Net v5 dict into a valid ~-prefixed Base-63248 string."""
    bits = spec["bits"]
    nb = spec["nb"]
    d = [5, bits, spec["flags"], nb, spec["ni"], spec["wi"], spec["df"], spec["npol"], spec["vh"], spec["ei"]]

    # Pack floats (top `bits` bits, round-to-nearest) into 47-bit chunks of 3 Base-63248 symbols
    h_shift = 32 - bits
    bit_buf = 0
    bit_len = 0
    float_syms = []

    def push_f(val: float):
        nonlocal bit_buf, bit_len
        u32 = struct.unpack("<I", struct.pack("<f", float(val)))[0]
        if h_shift > 0:
            # Round to nearest representable top-`bits` float (avoiding Inf overflow)
            u32 = min(0x7F7FFFFF if (u32 & 0x80000000) == 0 else 0xFF7FFFFF,
                      u32 + (1 << (h_shift - 1))) if (u32 & 0x7FFFFFFF) < 0x7F7F0000 else u32
        r = u32 >> h_shift
        bit_buf = (bit_buf << bits) | r
        bit_len += bits
        while bit_len >= 47:
            bit_len -= 47
            chunk = (bit_buf >> bit_len) & ((1 << 47) - 1)
            bit_buf &= (1 << bit_len) - 1
            s2 = chunk % B; chunk //= B
            s1 = chunk % B; s0 = chunk // B
            float_syms.extend([s0, s1, s2])

    for layer in spec["layers"]:
        for v in layer["scale"]:
            push_f(v)
        for v in layer["bias"]:
            push_f(v)
    for v in spec["v2"]:
        push_f(v)
    push_f(spec["vb"])
    push_f(spec["ae"])

    if bit_len > 0:
        chunk = (bit_buf << (47 - bit_len)) & ((1 << 47) - 1)
        s2 = chunk % B; chunk //= B
        s1 = chunk % B; s0 = chunk // B
        float_syms.extend([s0, s1, s2])
    d.extend(float_syms)

    # rANS encode each layer's qmat in reverse order
    for layer in spec["layers"]:
        qmat = np.asarray(layer["q"], dtype=np.int32).ravel()
        m_off = int(qmat.min())
        K = int(qmat.max()) - m_off + 1
        shifted = qmat - m_off
        counts = np.bincount(shifted, minlength=K)
        fq = _quantize_freqs_4096(counts)
        cd = np.zeros(K, dtype=np.int32)
        c = 0
        for i in range(K):
            cd[i] = c
            c += int(fq[i])

        # Encode in reverse: maintain x >= R0, emit when x >= ((R0 >> 12) * B) * fq[y] -> actually exact threshold:
        # Decoder does: x_prev = fq[y] * (x_cur >> 12) + (x_cur & 4095) - cd[y]; if x_prev < R0: x_prev = x_prev * B + sym
        # So encoder needs: x_after = ((x // fq[y]) << 12) + (x % fq[y]) + cd[y]
        # Renormalize BEFORE step while x >= (R0 * B // 4096) * fq[y] -> wait:
        # Exact condition so decoder's `if (x_prev < R0)` triggers iff encoder emitted:
        # After decode step, x_prev == x (before encode step). So x_prev < R0 iff encoder emitted!
        # Wait: when encoder emits, it replaces x with x // B, so BEFORE encode step x_enc_in = x // B < R0?
        # Let's check exact range:
        # Decoder invariant: before step, x_cur in [R0, R0*B - 1].
        # After step, x_prev = fq[y]*(x_cur >> 12) + (x_cur & 4095) - cd[y].
        # If x_prev < R0, decoder reads 1 symbol so x_next = x_prev * B + sym in [R0, R0*B - 1]?
        # Wait: R0 = 61440 = 15 * 4096!
        # If x_enc_in >= ((R0 >> 12) * B) * fq[y]? NO! Let's check:
        # We need x_cur = ((x_in // fq[y]) << 12) + (x_in % fq[y]) + cd[y] < R0 * B.
        # Since R0 = 15 * 4096, R0 * B = (15 * B) << 12.
        # So x_cur < R0 * B  <=>  (x_in // fq[y]) < 15 * B  <=>  x_in < (15 * B) * fq[y]!
        # And if x_in >= (15 * B) * fq[y], dividing by B gives x_in' = x_in // B >= 15 * fq[y] >= 15 (Wait: could x_in' >= R0? YES if fq[y] >= 4096, impossible unless K=1!).
        # Wait: for decoder to KNOW to read a symbol, we ALSO need x_in' < R0 whenever we emit!
        # Since x_in < R0 * B, x_in // B < R0 ALWAYS!!
        # Therefore the EXACT renormalization condition is simply: while x >= (15 * B) * fq[y]: emit(x % B); x //= B!
        x = R0
        out_syms = []
        limit_base = (R0 >> 12) * B  # 15 * 63248 = 948720
        for y in shifted[::-1]:
            f = int(fq[y])
            lim = limit_base * f
            while x >= lim:
                out_syms.append(x % B)
                x //= B
            x = ((x // f) << 12) + (x % f) + int(cd[y])

        d.append(m_off + 16384)
        d.append(K)
        d.extend(int(v) for v in fq)
        d.append(x // B)
        d.append(x % B)
        d.extend(out_syms[::-1])

    return "~" + "".join(ALPHABET[v] for v in d)


class NetV5(nn.Module):
    def __init__(self, ni=224, wi=160, df=112, nb=2, npol=65, vh=48, ei=2):
        super().__init__()
        self.ni, self.wi, self.df, self.nb, self.npol, self.vh, self.ei = ni, wi, df, nb, npol, vh, ei
        self.l0 = nn.Linear(ni, wi)
        self.gates = nn.ModuleList([nn.Linear(wi, 2 * df) for _ in range(nb)])
        self.outs = nn.ModuleList([nn.Linear(df, wi) for _ in range(nb)])
        self.pol = nn.Linear(wi, npol)
        self.val1 = nn.Linear(wi, vh)
        self.v2 = nn.Parameter(torch.zeros(vh))
        self.vb = nn.Parameter(torch.zeros(1))
        self.ae = nn.Parameter(torch.zeros(1))

    def forward(self, x):
        h = F.hardswish(self.l0(x))
        for g, o in zip(self.gates, self.outs):
            t = g(h)
            u = F.hardswish(t[:, :self.df]) * t[:, self.df:]
            h = h + o(u)
        logits = self.pol(h)
        vt = F.leaky_relu(self.val1(h), negative_slope=0.1)
        s = self.vb + self.ae * x[:, self.ei] + (vt * self.v2).sum(dim=-1)
        val = torch.tanh(s)
        return logits, val, s

    def load_from_v5_dict(self, spec: dict, expand_30_to_65: bool = False, expand_to_98: bool = False):
        ls = spec["layers"]
        KEEP7_TO_ACT8 = [0, 1, 2, 3, 5, 6, 7]
        with torch.no_grad():
            self.l0.weight.copy_(torch.from_numpy(ls[0]["w"]))
            self.l0.bias.copy_(torch.from_numpy(ls[0]["bias"]))
            for b in range(self.nb):
                self.gates[b].weight.copy_(torch.from_numpy(ls[1 + 2 * b]["w"]))
                self.gates[b].bias.copy_(torch.from_numpy(ls[1 + 2 * b]["bias"]))
                self.outs[b].weight.copy_(torch.from_numpy(ls[2 + 2 * b]["w"]))
                self.outs[b].bias.copy_(torch.from_numpy(ls[2 + 2 * b]["bias"]))
            pw = torch.from_numpy(ls[-2]["w"])
            pb = torch.from_numpy(ls[-2]["bias"])
            if expand_to_98 and self.npol == 98 and pw.shape[0] in (30, 65):
                jw = torch.zeros(98, self.wi)
                jb = torch.zeros(98)
                if pw.shape[0] == 65:
                    jw[:49] = pw[:49]
                    jb[:49] = pb[:49]
                    o_off = 49
                else:
                    for a in range(7):
                        for b_act in range(7):
                            jw[a * 7 + b_act] = pw[a] + pw[7 + b_act]
                            jb[a * 7 + b_act] = pb[a] + pb[7 + b_act]
                    o_off = 14
                # Opponent 49-dim joint policy warm-started from outer sum of opp16[KEEP7_TO_ACT8]
                for a in range(7):
                    for b_act in range(7):
                        oa = KEEP7_TO_ACT8[a]
                        ob = KEEP7_TO_ACT8[b_act]
                        jw[49 + a * 7 + b_act] = pw[o_off + oa] + pw[o_off + 8 + ob]
                        jb[49 + a * 7 + b_act] = pb[o_off + oa] + pb[o_off + 8 + ob]
                self.pol.weight.copy_(jw)
                self.pol.bias.copy_(jb)
            elif expand_30_to_65 and pw.shape[0] == 30 and self.npol == 65:
                # Exact warm-start: joint own 49 = outer sum of pod0 (0..6) + pod1 (7..13), opp 16 = (14..29)
                jw = torch.zeros(65, self.wi)
                jb = torch.zeros(65)
                for a in range(7):
                    for b_act in range(7):
                        jw[a * 7 + b_act] = pw[a] + pw[7 + b_act]
                        jb[a * 7 + b_act] = pb[a] + pb[7 + b_act]
                jw[49:65] = pw[14:30]
                jb[49:65] = pb[14:30]
                self.pol.weight.copy_(jw)
                self.pol.bias.copy_(jb)
            else:
                self.pol.weight.copy_(pw)
                self.pol.bias.copy_(pb)
            self.val1.weight.copy_(torch.from_numpy(ls[-1]["w"]))
            self.val1.bias.copy_(torch.from_numpy(ls[-1]["bias"]))
            self.v2.copy_(torch.from_numpy(spec["v2"]))
            self.vb.fill_(float(spec["vb"]))
            self.ae.fill_(float(spec["ae"]))

    def to_quantized_v5_dict(self, bits=18, inner_qmax=31, pol_qmax=127) -> dict:
        mods = [self.l0]
        for b in range(self.nb):
            mods.append(self.gates[b])
            mods.append(self.outs[b])
        mods.append(self.pol)
        mods.append(self.val1)
        layers = []
        for idx, mod in enumerate(mods):
            w = mod.weight.detach().cpu().numpy().astype(np.float32)
            b = mod.bias.detach().cpu().numpy().astype(np.float32)
            # Inner residual blocks MUST use <= 31 (31=6-bit, 15=5-bit); pol may also use 31 for fast u8xs8!
            if 0 < idx <= 2 * self.nb:
                qmax = inner_qmax
            elif idx == 2 * self.nb + 1:
                qmax = pol_qmax
            else:
                qmax = 127
            max_abs = np.max(np.abs(w), axis=1)
            scale = np.where(max_abs > 1e-8, max_abs / qmax, 1.0 / qmax).astype(np.float32)
            q = np.clip(np.round(w / scale[:, None]), -qmax, qmax).astype(np.int32)
            layers.append({"in": w.shape[1], "out": w.shape[0], "scale": scale, "bias": b, "q": q, "w": q * scale[:, None]})
        return dict(
            bits=bits, flags=1, nb=self.nb, ni=self.ni, wi=self.wi, df=self.df,
            npol=self.npol, vh=self.vh, ei=self.ei, layers=layers,
            v2=self.v2.detach().cpu().numpy().astype(np.float32),
            vb=np.float32(self.vb.item()),
            ae=np.float32(self.ae.item()),
        )


if __name__ == "__main__":
    v103_path = Path(r"F:\novapod-v101-racing\versions\novapod_v103_f2b.cpp")
    txt = v103_path.read_text(encoding="utf-8")
    w_str = re.search(r'NN_WEIGHTS\[\]="([^"]+)"', txt).group(1)
    spec = decode_v5(w_str)
    print(f"Decoded V103 NN_WEIGHTS: len={len(w_str)}, layers={len(spec['layers'])}, vb={spec['vb']:.5f}, ae={spec['ae']:.5f}")
    re_str = encode_v5(spec)
    print(f"Re-encoded len={len(re_str)} (delta={len(re_str)-len(w_str)} chars)")
    spec2 = decode_v5(re_str)
    max_q_err = max(int(np.max(np.abs(a["q"] - b["q"]))) for a, b in zip(spec["layers"], spec2["layers"]))
    max_w_err = max(float(np.max(np.abs(a["w"] - b["w"]))) for a, b in zip(spec["layers"], spec2["layers"]))
    print(f"Round-trip exactness: max_q_err={max_q_err}, max_w_err={max_w_err:.2e}")
    # Test 30 -> 65 warm-start exactness!
    m30 = NetV5(npol=30); m30.load_from_v5_dict(spec, expand_30_to_65=False)
    m65 = NetV5(npol=65); m65.load_from_v5_dict(spec, expand_30_to_65=True)
    x = torch.randn(8, 224)
    l30, v30, _ = m30(x)
    l65, v65, _ = m65(x)
    p01 = l30[:, :7].unsqueeze(2) + l30[:, 7:14].unsqueeze(1)
    diff_j = (l65[:, :49] - p01.reshape(8, 49)).abs().max().item()
    diff_o = (l65[:, 49:] - l30[:, 14:]).abs().max().item()
    diff_v = (v65 - v30).abs().max().item()
    print(f"Warm-start 30->65 parity: joint={diff_j:.2e}, opp={diff_o:.2e}, val={diff_v:.2e}")
    q65_str = encode_v5(m65.to_quantized_v5_dict())
    print(f"Encoded warm-start 65-pol NetV5 len={len(q65_str)} UTF-16 chars")
