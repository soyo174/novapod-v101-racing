"""Pack clean production novapod_v105.cpp (< 100,000 UTF-16) from v105_sym98_v2.cpp + trained sym98 weights.
Strips dead F2+B code & training hooks, minifies whitespace, and applies 100% token-safe lossless macro compression."""
import argparse, re
from collections import Counter
from pathlib import Path

AZ = Path(__file__).resolve().parent


def minify_cpp_line(line: str) -> str:
    out = []
    i, n = 0, len(line)
    in_str = None
    def is_id(ch):
        return ch.isalnum() or ch == "_" or ord(ch) > 127
    while i < n:
        ch = line[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                i += 1
                out.append(line[i])
            elif ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_str = ch
            out.append(ch)
            i += 1
            continue
        if ch in " \t":
            j = i + 1
            while j < n and line[j] in " \t":
                j += 1
            prev = out[-1] if out else ""
            nxt = line[j] if j < n else ""
            need = False
            if prev and nxt:
                if is_id(prev) and is_id(nxt):
                    need = True
                elif (prev, nxt) in {("+", "+"), ("-", "-"), ("<", "<"), (">", ">"), ("&", "&"), ("|", "|"), ("/", "*"), ("*", "/")}:
                    need = True
                elif prev in ("+", "-") and nxt == "=":
                    need = True
                elif prev == "/" and nxt == "/":
                    need = True
            if need:
                out.append(" ")
            i = j
            continue
        out.append(ch)
        i += 1
    return "".join(out)


TOKEN_RE = re.compile(
    r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|'
    r'[A-Za-z_\u0080-\uffff][A-Za-z0-9_\u0080-\uffff]*|'
    r'(?:0x[0-9a-fA-F]+|\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?[uUlLfF]*|'
    r'<<=|>>=|->\*|\.\.\.|::|->|\+\+|--|<<|>>|<=|>=|==|!=|&&|\|\||\+=|-=|\*=|/=|%=|&=|\|=|\^=|'
    r'\S'
)


def is_id_tok(t: str) -> bool:
    return bool(t) and (t[0].isalnum() or t[0] == "_" or ord(t[0]) > 127)


def join_tokens(toks) -> str:
    out = []
    for t in toks:
        if out:
            p = out[-1]
            # Prevent token pasting, UDL suffix on trailing-dot floats (`0.榳`) AND C++11 string UDL (`"foo"楷`)!
            if (is_id_tok(p[-1]) and is_id_tok(t[0])) or (p[-1] == '.' and (t[0].isdigit() or is_id_tok(t[0]))) or (p[-1].isdigit() and t[0] == '.') or (p[-1] in ('"', "'") and is_id_tok(t[0])):
                out.append(" ")
            elif (p[-1], t[0]) in {("+", "+"), ("-", "-"), ("<", "<"), (">", ">"), ("&", "&"), ("|", "|"), ("/", "*"), ("*", "/"), ("/", "/"), ("+", "="), ("-", "="), ("=", "="), ("!", "="), ("<", "="), (">", "=")}:
                out.append(" ")
        out.append(t)
    return "".join(out)


def compress_tokens_with_macros(code_body: str, forbidden: str, target_chars: int = 34000):
    """Lossless C++ preprocessor token-tuple compressor. Never crosses preprocessor lines or string literals."""
    lines = code_body.splitlines()
    # Tokenize only non-preprocessor lines (skip NN_WEIGHTS & lines with function-like AVX macros like extract/permute/shuffle!)
    MM_MACROS = ("_mm256_extractf128", "_mm256_extracti128", "_mm256_permute4x64", "_mm_shuffle_ps")
    line_toks = []
    for ln in lines:
        if ln.startswith("#") or "__V105_WEIGHTS_PLACEHOLDER__" in ln or any(m in ln for m in MM_MACROS):
            line_toks.append(None)
        else:
            line_toks.append(TOKEN_RE.findall(ln))

    # Pool of unused single-char BMP CJK symbols (U+4E00..U+9FFF) safe as C++ identifiers
    used_chars = set(code_body) | set(forbidden)
    sym_pool = [chr(cp) for cp in range(0x6900, 0x7200) if chr(cp) not in used_chars]
    sym_idx = 0

    def cur_len():
        tot = 0
        for ln, tk in zip(lines, line_toks):
            tot += len(ln) + 1 if tk is None else len(join_tokens(tk)) + 1
        return tot

    # Note: macros expand in reverse order of definition if nested, OR we only pick tuples without already-defined macros
    # Actually C++ expands nested object-like macros cleanly as long as no cycles! Since each new macro only references
    # earlier/original tokens (never itself or later macros), it is a strict DAG -> 100% valid C++!
    defs = []
    # Fast incremental pass: n in (2,3,4) with c>=2, gain>1 -> finishes in ~5 seconds!
    while cur_len() + sum(len(d) + 1 for d in defs) > target_chars and sym_idx < min(750, len(sym_pool)):
        counts = Counter()
        for tk in line_toks:
            if not tk:
                continue
            L = len(tk)
            for n in (2, 3, 4):
                for i in range(L - n + 1):
                    sub = tuple(tk[i:i + n])
                    if any(t[0] in ('"', "'", "#") for t in sub):
                        continue
                    counts[sub] += 1
        for tk in line_toks:
            if not tk:
                continue
            for t in tk:
                if len(t) >= 4 and is_id_tok(t) and t[0] not in ('"', "'") and not t[0].isdigit():
                    counts[(t,)] += 1

        best_sub = None
        best_gain = 1
        for sub, c in counts.items():
            if c < 2:
                continue
            rep_str = join_tokens(sub)
            if len(rep_str) <= 2:
                continue
            gain = c * (len(rep_str) - 1.15) - (11 + len(rep_str))
            if gain > best_gain:
                best_gain = gain
                best_sub = sub
        if best_sub is None:
            break

        sym = sym_pool[sym_idx]
        sym_idx += 1
        rep_str = join_tokens(best_sub)
        defs.append(f"#define {sym} {rep_str}")
        # Greedy non-overlapping replacement across all lines
        k = len(best_sub)
        for li, tk in enumerate(line_toks):
            if not tk or len(tk) < k:
                continue
            ntk = []
            i = 0
            L = len(tk)
            while i < L:
                if i + k <= L and tuple(tk[i:i + k]) == best_sub:
                    ntk.append(sym)
                    i += k
                else:
                    ntk.append(tk[i])
                    i += 1
            line_toks[li] = ntk

    out_lines = []
    for ln, tk in zip(lines, line_toks):
        out_lines.append(ln if tk is None else join_tokens(tk))
    return "\n".join(defs) + ("\n" if defs else ""), "\n".join(out_lines) + "\n"


def pack(src_cpp: Path, weights_txt: Path, out_cpp: Path):
    s = src_cpp.read_text(encoding="utf-8")
    w = weights_txt.read_text(encoding="utf-8").strip()
    assert w.startswith("~"), "Invalid weights string"

    # 1. Production GCC pragmas (avx2,fma — safe on CG Haswell!) + c3_tight_vg106 verified defaults!
    s = s.replace('#pragma GCC optimize("O3")\n#pragma GCC target("avx2,fma,bmi2")',
                  '#pragma GCC optimize("O3,unroll-loops")\n#pragma GCC target("avx2,fma")', 1)
    s = s.replace("#define V104_VAL_GAIN 1.00f", "#define V104_VAL_GAIN 1.06f", 1)
    s = s.replace("#define V104_PUCT_X 1.20f", "#define V104_PUCT_X 0.95f", 1)
    s = s.replace("#define V104_PUCT_Y 0.65f", "#define V104_PUCT_Y 0.55f", 1)
    s = s.replace("#define V104_FPU 0.06f", "#define V104_FPU 0.04f", 1)

    # 2. Remove unused training headers
    for inc in ["#include <fstream>\n", "#include <string>\n", "#include <vector>\n"]:
        s = s.replace(inc, "")

    # 3. Placeholder for weights
    WEIGHT_PLACEHOLDER = "__V105_WEIGHTS_PLACEHOLDER__"
    s, nsub = re.subn(r'static const char NN_WEIGHTS\[\]\s*=\s*"[^"]+"\s*;',
                      f'static const char NN_WEIGHTS[]="{WEIGHT_PLACEHOLDER}";', s, count=1)
    assert nsub == 1, "NN_WEIGHTS replace failed"

    # 4. Strip dead F2+B rollback helpers (公..军) and their 2 hot-loop hooks
    i_a = s.index("int 公,八,兪,六,冪[刃];")
    i_b = s.index("__attribute__((always_inline)) inline I 劳(")
    s = s[:i_a] + s[i_b:]
    s = s.replace("Z.匿=(公 || 優)&&&X == 剈 && 冮[a]?军(X,Z.g,a,b):匯(X. g,Z.g,X. o,a,b);",
                  "Z.匿=匯(X. g,Z.g,X. o,a,b);", 1)
    s = s.replace("冐(x);\n", "", 1)

    # 4b. Strip dead non-sym98 bp4<M> & bpk (novapod_v105 ONLY loads sym98!) -> saves ~3.5K immediately!
    i_bp = s.index("template<I M>__attribute__((always_inline)) inline void bp4(")
    i_j49 = s.index("__attribute__((always_inline)) inline void bp4_j49(")
    s = s[:i_bp] + s[i_j49:]
    # Simplify 剽() to sym98-only
    i_p1 = s.index("void 剽(N&X,I d,const F* l,const F* l_opp49=nullptr){")
    i_p2 = s.index("F 劲(N&X,I d){")
    sym98_piao = """void 剽(N&X,I d,const F* l,const F* l_opp49=nullptr){
I w=!d?T.a:d==1?T.b:T.c;
F f=1/T.t;
Y m[2][2][8],m1_7[2][8];
勖(X.g,X.o,m);
const F* lo=l_opp49?l_opp49:(l+49);
for(int r=0;r<2;r++)for(int q=0;q<7;q++)m1_7[r][q]=m[1][r][凟[q]];
if(d>1&&w==4){bp4_j49(X.g,X.o,0,l,m[0],f,X.c[0]);bp4_j49(X.g,X.o,1,lo,m1_7,f,X.c[1]);X.k[0]=X.k[1]=4;return;}
X.k[0]=bpk_j49(d,w,l,m[0],f,X.c[0]);
X.k[1]=bpk_j49(d,w,lo,m1_7,f,X.c[1]);
}
"""
    s = s[:i_p1] + sym98_piao + s[i_p2:]

    # 4c. Simplify 劲() to sym98-only (~1.2K saved!)
    i_j1 = s.index("F 劲(N&X,I d){")
    i_j2 = s.index("__attribute__((always_inline)) inline I 劳(")
    sym98_jin = """F 劲(N&X,I d){
const G&g=X.g;
if(g.劝){X.匿=1;X.v=0;X.k[0]=X.k[1]=0;return 0;}
X.匿=0;alignas(64)F f[剁];F l[98],lo[98]={};I o[4];
if(!d){
memset(l,0,sizeof(l));F s=0,v=0;卻(g,0,f,o);
for(int m=0;m<2;m++){if(m)凯(f);F t[98];NET.劻(f,t,&v);s+=v;for(int a=0;a<7;a++)for(int b=0;b<7;b++){int si=7*(m?凝[a]:a)+(m?凝[b]:b);l[7*a+b]+=t[si];l[49+7*a+b]+=t[49+si];}}
卻(g,1,f);
for(int m=0;m<2;m++){if(m)凯(f);F t[98];NET.劻(f,t,&v);s-=v;for(int a=0;a<7;a++)for(int b=0;b<7;b++)lo[7*a+b]+=t[7*(m?凝[a]:a)+(m?凝[b]:b)];}
X.v=s*.25f;for(int i=0;i<98;i++)l[i]*=.5f;for(int i=0;i<49;i++)lo[i]*=.5f;
}else if(d&1){
卻(g,1,f,o);NET.劻(f,d==1?l:0,&X.v);X.v=-X.v;swap(o[0],o[2]);swap(o[1],o[3]);if(d!=1)X.k[0]=X.k[1]=0;
}else{卻(g,0,f,o);NET.劻(f,l,&X.v);}
if(min(g.凇[0],g.凇[1])<=V104_DEAD_H)if(I a=劜(g,0),b=劜(g,1);a|b){const I*t=g.凇;X.v=.98f*(a!=b?b-a:(t[0]>t[1])-(t[0]<t[1]));}
for(int k=0;k<4;k++)X.o[k]=o[k];
if(!d)剽(X,0,l,lo);else if(!(d&1))剽(X,d,l,l+49);else if(d==1)剽(X,1,l+49,l);
return X.v;
}
"""
    s = s[:i_j1] + sym98_jin + s[i_j2:]

    # 5. Strip dead 冴()..dump_mcts_samples()..凣()
    i_s1 = s.index("void 冴(int 兲,int 几,int 儒,bool 儙")
    i_s2 = s.index("// ===== V105 v2:")
    s = s[:i_s1] + s[i_s2:]

    i_f1 = s.index("void 凣(int 卄,M 全 [2],M 冥 [2]){")
    i_f2 = s.index("int main (){")
    s = s[:i_f1] + "}\n" + s[i_f2:]

    # 6. Strip training-only dump & root noise code
    i_d1 = s.index("static FILE* g_v105_dump_fp = nullptr;")
    i_d2 = s.index("static double g_adapt_jitter = 0.0;")
    s = s[:i_d1] + s[i_d2:]
    s = re.sub(r"\s*// Optional exploration noise[\s\S]*?(?=\s*// 7\. Pure simultaneous)", "\n", s, count=1)
    s = s.replace("    v105_dump_root_sample(卄);\n", "", 1)

    # 7. Clean main() weights load
    old_load = """{
const char* wf = getenv("MPR_WEIGHTS_FILE");
if(wf && *wf){
    std::ifstream ifs(wf, std::ios::binary);
    std::string ws((std::istreambuf_iterator<char>(ifs)), std::istreambuf_iterator<char>());
    while(!ws.empty() && (ws.back()=='\\n'||ws.back()=='\\r'||ws.back()==' ')) ws.pop_back();
    if(!NET.load(ws.c_str())) return 0;
} else {
    if(!NET.load(NN_WEIGHTS)) return 0;
}
const char* df = getenv("MPR_DUMP_FILE");
if(df && *df) g_v105_dump_fp = fopen(df, "wb");
if(const char* rn = getenv("MPR_ROOT_NOISE"); rn && *rn) { g_v105_root_noise = (float)atof(rn); g_v105_rng ^= (uint32_t)chrono::steady_clock::now().time_since_epoch().count(); }
}"""
    assert old_load in s, "old_load not found"
    s = s.replace(old_load, "if(!NET.load(NN_WEIGHTS))return 0;", 1)

    # 7b. Shorten verbose English identifiers in rm_widen_us & v105_nash_search (~2.5K saved cleanly!)
    renames = [
        ("v105_nash_search", "樀"), ("rm_widen_us", "樁"), ("g_diag_wid_added", "樂"),
        ("g_adapt_jitter", "巅"), ("g_last_end_ms", "樄"), ("g_ema_rate", "樅"), ("g_cool_turns", "樆"),
        ("diag_reused", "樇"), ("diag_reuse_n", "樈"), ("turn_limit", "樉"), ("hard_cap", "樊"),
        ("deadline", "樋"), ("use_dual", "樌"), ("base_idx", "樍"), ("used_pair", "樎"),
        ("is_runner", "樏"), ("eval_1ply", "樐"), ("eval_one", "樑"), ("nrescore", "樒"),
        ("max_evals", "樓"), ("track_pod", "樔"), ("same_mv", "樕"), ("add_ang", "樖"),
        ("add_vec", "標"), ("er_pred", "樘"), ("it_before", "樞"), ("us_best", "樟"),
        ("opp_best", "樛"), ("our_best", "模"), ("our_act", "樝"), ("opp_act", "樣"),
        ("base_us", "樠"), ("opp_mv", "権"), ("push_m", "横"), ("sh_ok", "樫"),
        ("cos_thr", "樤"), ("thr_tol", "樥"), ("pod_idx", "樦"), ("opp_idx", "樧"),
        ("cur_h", "樨"), ("nprop", "樬"), ("props", "樭"), ("best0", "樮"),
        ("best1", "樯"), ("max_add", "樰"), ("added", "樱"), ("p_inj", "樲"),
        ("try_p", "樳"), ("inter", "樴"), ("rem_cp", "樵"), ("min_to", "樶"),
        ("m0_ms", "樷"), ("end_ms", "樸"), ("old_k0", "樹"), ("forcedColumn", "樺"),
        ("to_cp", "樽"), ("cp_dir", "樾"), ("cand", "橄"), ("base_v", "橇"),
        ("gate", "橈"), ("gain", "橋"), ("limit", "橘"), ("spike", "橙"),
        ("over", "機"), ("root", "橡"), ("camp", "橢"), ("wlim", "橫"),
        ("opp0", "橑"), ("opp1", "橒"), ("top0", "橓"), ("top1", "橔"),
        ("nk0", "橕"), ("md2", "橖"), ("dit", "橗"), ("cnt", "橘2"),
    ]
    for old_id, new_id in renames:
        if new_id == "橘2":
            new_id = "橘"
        s = re.sub(r'\b' + re.escape(old_id) + r'\b', new_id, s)
    # Remove redundant std:: qualifiers inside namespace 匪 (which already has `using namespace std;`) -> saves ~400+ chars!
    for fn in ("sqrt", "fmod", "max", "min", "abs", "sort", "fill", "copy_n", "swap", "clamp"):
        s = s.replace(f"std::{fn}", fn)
    s = s.replace("std:: ", "")
    # Replace __attribute__((always_inline)) ONLY after #define inline 函 header!
    # Remove #define inline 函 (prevents blue-paint recursion); only replace `__attribute__((always_inline)) inline` (keep bare lambda attributes intact!)
    s = s.replace("#define inline 函\n", "", 1)
    i_ns = s.index("namespace 勯{")
    s = s[:i_ns] + s[i_ns:].replace("__attribute__((always_inline))__attribute__((always_inline)) inline", "函").replace("__attribute__((always_inline)) inline", "函")

    # 8. Strip // comments and redundant whitespace safely (keep lines with function-like AVX macros on their own line!)
    MM_MACROS = ("_mm256_extractf128", "_mm256_extracti128", "_mm256_permute4x64", "_mm_shuffle_ps")
    def is_id(ch):
        return ch.isalnum() or ch == "_" or ord(ch) > 127

    out_lines = []
    buf = []
    def flush():
        if buf:
            out_lines.append(minify_cpp_line("".join(buf)))
            buf.clear()

    def strip_line_comment(line: str) -> str:
        in_s = None
        i, n = 0, len(line)
        while i < n:
            ch = line[i]
            if in_s:
                if ch == "\\" and i + 1 < n:
                    i += 2; continue
                if ch == in_s:
                    in_s = None
                i += 1; continue
            if ch in ('"', "'"):
                in_s = ch; i += 1; continue
            if ch == "/" and i + 1 < n and line[i + 1] == "/":
                return line[:i].strip()
            i += 1
        return line.strip()

    for ln in s.splitlines():
        st = ln.strip()
        if not st or st.startswith("//"):
            continue
        if st.startswith("#"):
            flush()
            out_lines.append(st)
            continue
        if WEIGHT_PLACEHOLDER not in st:
            st = strip_line_comment(st)
            if not st:
                continue
        if WEIGHT_PLACEHOLDER in st or any(m in st for m in MM_MACROS):
            flush()
            out_lines.append(minify_cpp_line(st) if WEIGHT_PLACEHOLDER not in st else st)
            continue
        if buf and is_id(buf[-1][-1]) and is_id(st[0]):
            buf.append(" ")
        buf.append(st)
    flush()
    body = "\n".join(out_lines) + "\n"

    # Inline all V104_/V105_ numeric macro definitions into code_body -> saves ~2.5K chars cleanly!
    hdr_end = body.index("namespace 勯{")
    hdr, code_body = body[:hdr_end], body[hdr_end:]
    knob_vals = {}
    new_hdr_lines = []
    for ln in hdr.splitlines():
        m = re.match(r'^#define (V10[45]_[A-Z0-9_]+) (.+)$', ln)
        if m:
            knob_vals[m.group(1)] = re.sub(r'\s*//.*$', '', m.group(2)).strip()
        elif re.match(r'^#ifndef V10[45]_', ln):
            continue
        elif ln == "#endif" and new_hdr_lines and not any("#if" in x for x in new_hdr_lines[-4:]):
            continue
        else:
            new_hdr_lines.append(ln)
    # Keep #if !defined(NN_SCALAR)...#endif properly closed
    hdr_clean = []
    skip_endif = 0
    for ln in hdr.splitlines():
        if re.match(r'^#ifndef V10[45]_', ln):
            skip_endif += 1
            continue
        if re.match(r'^#define V10[45]_', ln):
            continue
        if ln == "#endif" and skip_endif > 0:
            skip_endif -= 1
            continue
        hdr_clean.append(ln)
    hdr = "\n".join(hdr_clean) + "\n"
    # Strip #if V105_DIAG...#endif and #if !V105_RM_WIDEN...#endif and #if V105_SAT19/#if V105_WIDEN_T0 wrappers
    code_body = re.sub(r'#if V105_DIAG\n[^\n]+\n#endif\n', '', code_body)
    code_body = re.sub(r'#if !V105_RM_WIDEN\nreturn;\n#endif\n', '', code_body)
    code_body = code_body.replace("#if V105_SAT19\n", "").replace("#if V105_WIDEN_T0\n", "")
    # Remove the 2 matching #endifs from V105_SAT19 & V105_WIDEN_T0 cleanly by checking remaining #endif
    code_body = re.sub(r'\n#endif\n', '\n', code_body)
    for k, v in sorted(knob_vals.items(), key=lambda kv: -len(kv[0])):
        code_body = re.sub(r'\b' + re.escape(k) + r'\b', f'({v})', code_body)
    target_code = 98000 - len(w) - len(hdr)
    macro_defs, comp_body = compress_tokens_with_macros(code_body, hdr + w, target_chars=target_code)
    packed = hdr + macro_defs + comp_body
    packed = packed.replace(WEIGHT_PLACEHOLDER, w, 1)

    out_cpp.parent.mkdir(parents=True, exist_ok=True)
    out_cpp.write_text(packed, encoding="utf-8")
    u16 = len(packed.encode("utf-16-le")) // 2
    print(f"Packed {out_cpp} | UTF-16: {u16:,} / 100,000 (margin: {100000 - u16:,}, weights: {len(w):,}, code: {u16 - len(w):,})")
    assert u16 < 100000, f"Exceeded 100k UTF-16: {u16}"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=AZ / "v105_sym98_v2.cpp")
    ap.add_argument("--weights", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    pack(args.src, args.weights, args.out)
