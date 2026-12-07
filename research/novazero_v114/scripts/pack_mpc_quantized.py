"""Build a standalone MPC/V114 candidate with the archived V114.1 quantized network."""

import argparse
from hashlib import sha256
from pathlib import Path
import re
import struct
from tempfile import TemporaryDirectory

import pack_v114


ROOT = Path(__file__).resolve().parents[3]
SOURCE = Path(__file__).resolve().parents[1] / "src"
ARCHIVE = ROOT / "versions/novapod_v114_1_fix_submit.cpp"
WEIGHT_SHA = "426c16b2f87736a5d2e53dadf8f363c7dca3a204fb6d2b09cb1474c6839e9c2c"
WEIGHT_LITERAL = re.compile(r'"([^"\r\n]{10000,})"')
DOUBLE_LITERAL = re.compile(r"(?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+")
RANGES = (161, 172, 174, 1563, 1565, 8202, 8208, 8231, 8239, 8287, 8304, 55295,
          57344, 64975, 65008, 65278, 65280, 65519)
ALPHABET = "".join(chr(i) for first, last in zip(RANGES[::2], RANGES[1::2]) for i in range(first, last + 1))
BASE = len(ALPHABET)
DIGIT = {c: i for i, c in enumerate(ALPHABET)}
GROUPS = (160, 160, 224, 224, 160, 160, 224, 224, 160, 160,
          224, 224, 160, 160, 98, 98, 48, 48, 48, 1, 1)
COEFFICIENTS = (224*160, 160*224, 112*160, 160*224, 112*160,
                160*224, 112*160, 160*98, 160*48)


def chunks(digits):
    word = 0
    for i in range(0, len(digits), 3):
        word = (word << 47) | ((digits[i] * BASE + digits[i + 1]) * BASE + digits[i + 2])
    return word, len(digits) // 3 * 47


def pack_model(original):
    digits = [DIGIT[c] for c in original[1:]]
    header = digits[:10]
    if original[0] != "~" or header != [5, 16, 1, 3, 224, 160, 112, 98, 48, 2]:
        raise ValueError("Unexpected quantized network topology")
    start_rans = 10 + 3 * ((16 * sum(GROUPS) + 46) // 47)
    word, remaining = chunks(digits[10:start_rans])
    metadata, output, exact = [], [], []
    writer, pending = 0, 0

    def push(value, bits):
        nonlocal writer, pending
        if not 0 <= value < (1 << bits):
            raise ValueError("Value exceeds its packed representation")
        writer = (writer << bits) | value
        pending += bits

    for count in GROUPS:
        values = [(word >> (remaining - 16 * (i + 1))) & 65535 for i in range(count)]
        remaining -= 16 * count
        exponent = [(v >> 7) & 255 for v in values]
        first = min(exponent)
        width = (max(exponent) - first).bit_length()
        signed = int(any(v & 32768 for v in values))
        metadata.append(first | (width << 8) | (signed << 12))
        bits = 7 + width + signed
        for v, e in zip(values, exponent, strict=True):
            packed = (v & 127) | ((e - first) << 7) | ((v >> 15) << (7 + width))
            push(packed, bits)
            exact.append(v)

    streams = []
    p = start_rans
    for n in COEFFICIENTS:
        offset, count = digits[p:p + 2]
        frequencies = digits[p + 2:p + 2 + count]
        p += 2 + count
        push(offset - 16384 + 128, 8)
        push(count - 1, 8)
        cumulative, symbols = [], []
        for i, f in enumerate(frequencies):
            push(f, 8) if f < 128 else push(1024 + f, 11)
            cumulative.append(len(symbols))
            symbols.extend([i] * f)
        start = p
        state = digits[p] * BASE + digits[p + 1]
        p += 2
        for _ in range(n):
            index = state & 4095
            symbol = symbols[index]
            state = frequencies[symbol] * (state >> 12) + index - cumulative[symbol]
            if state < 61440:
                state = state * BASE + digits[p]
                p += 1
        if state != 61440:
            raise ValueError("Unexpected coefficient stream terminal state")
        streams.extend(digits[start:p])
    if p != len(digits):
        raise ValueError("Unused coefficient digits")
    writer <<= (-pending % 47)
    pending = (pending + 46) // 47 * 47
    for left in range(pending - 47, -1, -47):
        part = (writer >> left) & ((1 << 47) - 1)
        high, last = divmod(part, BASE)
        top, middle = divmod(high, BASE)
        output.extend((top, middle, last))

    word, remaining = chunks(output)
    decoded = []
    for meta, count in zip(metadata, GROUPS, strict=True):
        first, width, signed = meta & 255, (meta >> 8) & 15, meta >> 12
        bits = 7 + width + signed
        for _ in range(count):
            remaining -= bits
            v = (word >> remaining) & ((1 << bits) - 1)
            decoded.append((v & 127) | ((first + ((v >> 7) & ((1 << width) - 1))) << 7) | ((v >> (7 + width)) << 15))
    if exact != decoded:
        raise ValueError("The lossless float encoding did not round-trip")
    # The compressed frequency tables precede the original coefficient streams.
    return "~" + "".join(ALPHABET[x] for x in header + metadata + output + streams)


def specialize(code):
    # vB, pn and lw remain the tiled kernels from the V114 inference path.
    first = re.search(r"\bvoid\s+qs\s*\(", code).start()
    first = code.rfind("__attribute__", 0, first)
    last = re.search(r"\bF\s+vd\s*\(", code).start()
    last = code.rfind("__attribute__", 0, last)
    inputs = """
template<bool high> F reduce(__m256 v){
    auto merge=[](__m128 a,__m128 b){return high?_mm_max_ps(a,b):_mm_min_ps(a,b);};
    auto l=merge(_mm256_castps256_ps128(v),_mm256_extractf128_ps(v,1));
    l=merge(l,_mm_movehl_ps(l,l));
    return _mm_cvtss_f32(merge(l,_mm_shuffle_ps(l,l,1)));
}
void qs(const F*x,I n,Q0&q){
    auto m=_mm256_setzero_ps();
    for(I i=0;i<n;i+=8)m=_mm256_max_ps(m,_mm256_andnot_ps(_mm256_set1_ps(-0.f),_mm256_loadu_ps(x+i)));
    F e=reduce<1>(m);
    q.x=e/32767.f;
    auto iv=_mm256_set1_ps(e?32767.f/e:0);
    for(I i=0;i<n;i+=16){
        auto cv=[&](I j){return _mm256_cvtps_epi32(_mm256_mul_ps(_mm256_loadu_ps(x+i+j),iv));};
        _mm256_store_si256((__m256i*)(q.s+i),_mm256_permute4x64_epi64(_mm256_packs_epi32(cv(0),cv(8)),0xD8));
    }
}
template<int mode> void qu(F*u,const F*x,I n,Q0&q){
    auto a=_mm256_set1_ps(1e30f),b=_mm256_set1_ps(-1e30f);
    for(I i=0;i<n;i+=8){
        auto v=_mm256_load_ps(x+i);
        if constexpr(mode){
            auto t=_mm256_min_ps(_mm256_max_ps(_mm256_add_ps(v,_mm256_set1_ps(3)),_mm256_setzero_ps()),_mm256_set1_ps(6));
            v=_mm256_mul_ps(_mm256_mul_ps(v,t),_mm256_set1_ps(1.f/6));
            if constexpr(mode==2)v=_mm256_mul_ps(v,_mm256_loadu_ps(x+n+i));
            _mm256_store_ps(u+i,v);
        }
        a=_mm256_min_ps(a,v);b=_mm256_max_ps(b,v);
    }
    F l=reduce<0>(a),s=reduce<1>(b)-l;
    q.m=l;q.x=s/255.f;
    auto iv=_mm256_set1_ps(s>0?255.f/s:0),lo=_mm256_set1_ps(l);
    for(I i=0;i<n;i+=16){
        auto cv=[&](I j){return _mm256_cvtps_epi32(_mm256_mul_ps(_mm256_sub_ps(_mm256_load_ps(u+i+j),lo),iv));};
        auto z=_mm256_permute4x64_epi64(_mm256_packus_epi32(cv(0),cv(8)),0xD8);
        _mm_store_si128((__m128i*)(q.u+i),_mm_packus_epi16(_mm256_castsi256_si128(z),_mm256_extracti128_si256(z,1)));
    }
}
"""
    code = code[:first] + inputs + code[last:]
    first = re.search(r"template\s*<\s*bool\s+A\s*>[^{}]*\blv\s*\(", code).start()
    last = re.search(r"\bbool\s+load\s*\(", code[first:]).start() + first
    model = """
struct Net{
L0 L[9];F *v2,vb,ae,*ap[3];
void forward(const F*x,F*lo,F*va=0)const{
    F *h=ap[0],*u=ap[1],*t=ap[2];Q0 q;
    qs(x,224,q);lw<0,0>(L[0],q.s,q.x,0,h);qu<1>(h,h,160,q);
    for(I i=1;i<7;i+=2){
        if(i>1)qu<0>(h,h,160,q);
        lw<0,1>(L[i],q.u,q.x,q.m,t);qu<2>(u,t,112,q);lw<1,1>(L[i+1],q.u,q.x,q.m,h);
    }
    qs(h,160,q);
    if(lo){lw<0,0>(L[7],q.s,q.x,0,t);memcpy(lo,t,98*sizeof(F));}
    if(va){lw<0,0>(L[8],q.s,q.x,0,t);*va=tanhf(vb+ae*x[2]+vd(t,v2,48));}
}
"""
    return (code[:first] + model + code[last:]).replace("I i,n,o,p,m", "I i,n,o,p", 1)


def replace_loader(code, model):
    code, found = re.subn(r"\bconst\s+char\s+NN_WEIGHTS\[\]", "const char16_t NN_WEIGHTS[]", code, count=1)
    if found != 1:
        raise ValueError("The V114 model declaration changed")
    first = re.search(r"bool\s+load\s*\(", code).start()
    last = re.search(r"W\s+sy\s*\[4096\]", code[first:]).start() + first
    loader = f"""
bool load(const char16_t*s){{
    if(*s++!='~')return 0;
    constexpr U B=63248,R0=61440;
    static const W R[]={{{','.join(map(str, RANGES))}}};
    static I T[65536];
    for(I r=0,k=0;r<18;r+=2)for(I c=R[r];c<=R[r+1];c++)T[c]=k++;
    U*d=(U*)malloc({4 * len(model)});I n=0,p=31,b=0,h=10,m;
    bool ok=1;
    for(;*s;s++)d[n++]=T[*s];
    Q u=0;
    auto read=[&](I w){{
        U r=0;
        while(w){{
            if(!b)u=((Q)d[p]*B+d[p+1])*B+d[p+2],p+=3,b=47;
            I t=min(w,b);b-=t;w-=t;r=(r<<t)|((u>>b)&((1u<<t)-1));
        }}
        return r;
    }};
    auto g=[&](){{
        I e=(m>>8)&15;U r=read(7+e+(m>>12));
        U f=((r&127)|(((m&255)+((r>>7)&((1u<<e)-1)))<<7)|((r>>(7+e))<<15))<<16;
        F x;memcpy(&x,&f,4);return x;
    }};
    for(I l=0;l<9;l++){{
        L0&z=L[l];z.i=z.n=!l?224:l<7&&!(l&1)?112:160;
        z.o=l==7?98:l==8?48:l&1?224:160;z.p=(z.o+7)&~7;
        F*q=(F*)al(12*z.p);z.k=q;z.b=q+z.p;z.r=q+2*z.p;
        m=d[h++];for(I j=0;j<z.o;j++)z.k[j]=g();
        m=d[h++];for(I j=0;j<z.o;j++)z.b[j]=g();
    }}
    v2=(F*)al(4*48);m=d[h++];for(I j=0;j<48;j++)v2[j]=g();
    m=d[h++];vb=g();m=d[h++];ae=g();
    F*a=(F*)al(12*224);for(I k=0;k<3;k++)ap[k]=a+k*224;
    I offsets[9],sizes[9];W counts[9][256];
    for(I l=0;l<9;l++){{
        offsets[l]=I(read(8))-128;sizes[l]=1+read(8);
        for(I y=0;y<sizes[l];y++)counts[l][y]=read(1)?read(10):read(7);
    }}
"""
    tail = code[last:]
    tail = re.sub(r"l<\(nl\)", "l<9", tail, count=1)
    tail = re.sub(r"l<=2\*nb&&max\(abs\( m\) ,abs\(m\+K- 1\) \)<=31", "l<=6", tail, count=1)
    tail, found = re.subn(r"I m=\(I\) d\[p\+\+\] -16384,K= d\[p\+\+\]", "I m=offsets[l],K=sizes[l]", tail, count=1)
    if found != 1:
        raise ValueError("Unexpected coefficient decoder header")
    tail = tail.replace("W f= d[p++]", "W f=counts[l][i]", 1)
    tail = tail.replace("z.m=!u8;", "", 1)
    return code[:first] + loader + tail


def source_text():
    original = WEIGHT_LITERAL.search(ARCHIVE.read_text(encoding="utf-8"))[1]
    if sha256(original.encode()).hexdigest() != WEIGHT_SHA:
        raise ValueError("The V114.1 quantized payload changed")
    model = pack_model(original)
    code = (SOURCE / "novapod_v114_raw.cpp").read_text(encoding="utf-8-sig")
    code = WEIGHT_LITERAL.sub(lambda _: f'"{model}"', code, count=1)
    code = replace_loader(specialize(code), model)
    code, budget_found = re.subn(r"D\s+bud\s*\(\s*I\s+n\s*\)\s*\{[^}]+\}", "D bud(I n){return n==1?800.:60.;}", code, count=1)
    if budget_found != 1:
        raise ValueError("The V114 turn budget declaration changed")
    code = re.sub(r"auto\s+g\s*=\s*\[\s*\]\s*\([^)]+\)\s*\{[^}]+\}\s*;\s*EB\s*=\s*g\s*\([^;]+;\s*EB1\s*=\s*g\s*\([^;]+;", "", code, count=1)
    code = code.replace("D EB= -1 ,EB1= -1 ;", "", 1)
    anchor = "w1:if(ms()<dl-2.){\n"
    if code.count(anchor) != 1:
        raise ValueError("The V114 root proposal hook changed")
    code = code.replace(anchor, anchor + "  static mpc_release::Planner hint;hint.propose(*PL,Щ,dl);\n")
    code = re.sub(r"^#include <(?:algorithm|chrono|cmath|math.h|cstdint|cstdio|cstdlib|cstring|new)>\n", "", code, flags=re.M)
    hint = (SOURCE / "mpc_quantized_hint.inc").read_text(encoding="utf-8")
    hint = re.sub(r"//[^\n]*", "", hint)
    main = re.search(r"\bint\s+main\s*\(\s*\)\s*\{", code).start()
    return "#include <bits/stdc++.h>\n" + code[:main] + "\n" + hint + "\n" + code[main:], model


def shorten_double_literals(code):
    def shortest(match):
        original = match[0]
        if not DOUBLE_LITERAL.fullmatch(original):
            return original
        value = float(original)
        exact = struct.pack("d", value)
        best = original
        for precision in range(1, 18):
            token = format(value, f".{precision}g")
            if "." not in token and "e" not in token:
                token += "."
            if token.startswith("0.") and len(token) > 2:
                token = token[1:]
            token = re.sub(r"e([+-]?)(\d+)$", lambda m: "e" + ("-" if m[1] == "-" else "") + str(int(m[2])), token)
            if len(token) < len(best) and struct.pack("d", float(token)) == exact:
                best = token
        return best
    return pack_v114.TOK_RE.sub(shortest, code)


def build(output, raw_output=None, measure=False):
    source, model = source_text()
    if raw_output:
        raw_output.write_text(source.replace(f'"{model}"', f'u"{model}"', 1), encoding="utf-8", newline="\n")
    pack_v114.RESERVED.update(("array", "vector", "char16_t", "unordered_set", "reserve", "insert", "begin", "end",
                            "push_back", "pop_back", "size", "clear", "empty", "iota", "find_if", "stable_sort",
                            "copy_n", "data", "second"))
    with TemporaryDirectory(prefix="novapod-mpc-quantized-") as scratch:
        raw, packed = (Path(scratch) / name for name in ("raw.cpp", "packed.cpp"))
        raw.write_text(source, encoding="utf-8", newline="\n")
        pack_v114.minify_cpp(raw, packed, max_macros=900, prod_mode=False)
        code = packed.read_text(encoding="utf-8")
    code = code.replace('#pragma GCC optimize("O3")', '#pragma GCC optimize("O3,no-math-errno")', 1)
    code = code.replace(f'"{model}"', f'u"{model}"', 1)
    code = shorten_double_literals(code)
    # Preserve the opening budget literal as saved by CodinGame.
    opening_budget = "?8e2:60.;}"
    if code.count(opening_budget) != 1:
        raise ValueError("The packed turn budget changed")
    code = code.replace(opening_budget, "?800.:60.;}", 1)
    output.write_text(code, encoding="utf-8", newline="\n")
    units = pack_v114.utf16_len(code)
    print(f"{units} UTF-16 units, re-encoded weight length {len(model)}, SHA-256 {sha256(output.read_bytes()).hexdigest()}")
    if units > 100_000 and not measure:
        raise ValueError(f"The package exceeds the CodinGame limit by {units - 100_000} UTF-16 units")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--measure", action="store_true", help="Retain an oversize experimental package")
    args = parser.parse_args()
    build(args.output, args.raw, args.measure)
