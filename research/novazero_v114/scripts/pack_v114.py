import os
import re, subprocess, sys, time
from pathlib import Path
from collections import Counter, defaultdict

NZ = Path(os.environ.get("NOVAZERO_WORK", Path(__file__).resolve().parents[1]))
ZIG = Path(os.environ.get("ZIG_EXE", "zig"))

def utf16_len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2

def build_sym_pool(used_chars: set):
    ranges = [
        (0x0410, 0x044F), # Cyrillic
        (0x0531, 0x0556), # Armenian Upper
        (0x0561, 0x0586), # Armenian Lower
        (0x10A0, 0x10C5), # Georgian
        (0x10D0, 0x10F0), # Georgian
        (0x3041, 0x3094), # Hiragana
        (0x30A1, 0x30FA), # Katakana
        (0x3105, 0x3129), # Bopomofo
        (0x0391, 0x03A1), # Greek Upper
        (0x03A3, 0x03A9),
        (0x03B1, 0x03C9), # Greek Lower
        (0x4E00, 0x5A00), # CJK Unified Ideographs (3072 chars!)
    ]
    pool = []
    for a, b in ranges:
        for cp in range(a, b + 1):
            ch = chr(cp)
            if ch not in used_chars:
                pool.append(ch)
    return pool

TOK_RE = re.compile(
    r'"(?:\\.|[^"\\])*"'
    r"|'(?:\\.|[^'\\])*'"
    r'|0[xX][0-9a-fA-F]+[uUlL]*'
    r'|\d+\.\d*(?:[eE][+-]?\d+)?[fFlL]*'
    r'|\.\d+(?:[eE][+-]?\d+)?[fFlL]*'
    r'|\d+(?:[eE][+-]?\d+)?[fFlL]*[uUlL]*'
    r'|[^\W\d]\w*'
    r'|>>=|<<=|->\*|->|::|\+\+|--|<=|>=|==|!=|&&|\|\||<<|>>|\+=|-=|\*=|/=|%=|&=|\|=|\^='
    r'|\S',
    re.UNICODE
)

def is_word(tok: str) -> bool:
    c = tok[0]
    return c.isalnum() or c == '_' or ord(c) > 127

def is_num(tok: str) -> bool:
    return tok[0].isdigit() or (len(tok) > 1 and tok[0] == '.' and tok[1].isdigit())

def need_space(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if is_word(a[-1]) and is_word(b[0]):
        return True
    if len(a) >= 2 and a[-1] == '.' and a[0].isdigit() and (is_word(b[0]) or b[0] == '.'):
        return True
    if a == '.' and (b[0] == '.' or b[0].isdigit()):
        return True
    if is_num(a) and b[0] == '.':
        return True
    pair = a[-1] + b[0]
    if pair in ('++', '--', '<<', '>>', '<=', '>=', '==', '!=', '&&', '||',
                '+=', '-=', '*=', '/=', '%=', '&=', '|=', '^=', '::', '->', '/*', '//', '##'):
        return True
    if a.endswith('-') and b.startswith('-'): return True
    if a.endswith('+') and b.startswith('+'): return True
    if a[-1] == '"' and is_word(b[0]): return True
    if is_word(a[-1]) and b[0] == '"': return True
    return False

def join_tokens(toks) -> str:
    out = []
    prev = ""
    for t in toks:
        if prev and need_space(prev, t):
            out.append(" ")
        out.append(t)
        prev = t
    return "".join(out)

# Complete reserved C++ / stdlib / intrinsic / compiler identifier set (NEVER rename!)
RESERVED = {
    # C++ keywords
    "alignas", "alignof", "and", "and_eq", "asm", "auto", "bitand", "bitor", "bool",
    "break", "case", "catch", "char", "class", "compl", "const", "constexpr",
    "const_cast", "continue", "decltype", "default", "delete", "do", "double",
    "dynamic_cast", "else", "enum", "explicit", "export", "extern", "false", "float",
    "for", "friend", "goto", "if", "inline", "int", "long", "mutable", "namespace",
    "new", "noexcept", "not", "not_eq", "nullptr", "operator", "or", "or_eq",
    "private", "protected", "public", "register", "reinterpret_cast", "return",
    "short", "signed", "sizeof", "static", "static_assert", "static_cast", "struct",
    "switch", "template", "this", "thread_local", "throw", "true", "try", "typedef",
    "typeid", "typename", "union", "unsigned", "using", "virtual", "void", "volatile",
    "wchar_t", "while", "xor", "xor_eq",
    # Attributes / types / stdlib / intrinsics / entry point
    "main", "std", "size_t", "int8_t", "int16_t", "int32_t", "int64_t",
    "uint8_t", "uint16_t", "uint32_t", "uint64_t", "align_val_t",
    "__attribute__", "always_inline", "noinline", "__m256", "__m256i", "__m128", "__m128i",
    "memset", "memcpy", "malloc", "free", "strlen", "printf", "fprintf", "scanf",
    "puts", "fflush", "stdout", "stderr", "getenv", "atof", "abs", "fabs", "fabsf",
    "sqrt", "sqrtf", "floor", "floorf", "ceil", "ceilf", "sin", "cos", "acos", "asin", "atan2", "atan2f",
    "fmod", "fmodf", "tanhf", "expf", "fmaf", "isfinite", "max", "min", "sort", "swap",
    "copysign", "trunc", "truncf", "pow", "hypot", "round", "roundf", "llrint", "lround", "exp", "log", "tanh",
    "fmaxf", "fminf", "cosf", "sinf",
    "chrono", "steady_clock", "high_resolution_clock", "now", "time_since_epoch", "count",
    "duration_cast", "nanoseconds",
}

def is_reserved(t: str) -> bool:
    if t in RESERVED:
        return True
    if t.startswith("_mm") or t.startswith("__"):
        return True
    return False

TRUE_FMACRO_PREFIX = (
    "_mm256_permute", "_mm256_shuffle", "_mm256_extract", "_mm256_insert",
    "_mm256_alignr", "_mm256_blend", "_mm256_round",
    "_mm_shuffle", "_mm_extract", "_mm_insert", "_mm_round",
)

def compute_fmacro_mask(toks, fmacro_names: set):
    """Mark every token index that lies inside the argument list `(...)` of TRUE function-like macros ONLY."""
    n = len(toks)
    inside = [False] * n
    i = 0
    while i < n:
        if toks[i] in fmacro_names or toks[i].startswith(TRUE_FMACRO_PREFIX):
            if i + 1 < n and toks[i+1] == '(':
                depth = 0
                j = i + 1
                while j < n:
                    inside[j] = True
                    if toks[j] == '(':
                        depth += 1
                    elif toks[j] == ')':
                        depth -= 1
                        if depth == 0:
                            break
                    j += 1
                inside[i] = True
        i += 1
    return inside

def pat_has_balanced_parens_around_comma(pat) -> bool:
    """Allow ANY paren pattern (including `){`, `);}`, `if(`, `){if(`) outside fmask; only forbid top-level comma!"""
    depth = 0
    for t in pat:
        if t == '(':
            depth += 1
        elif t == ')':
            depth = max(0, depth - 1)
        elif t == ',' and depth == 0:
            return False
    return True

def minify_cpp(src_path: Path, out_path: Path, max_macros: int = 900, prod_mode: bool = True, weights_override: Path = None):
    t0 = time.time()
    raw = src_path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    headers = []
    body_lines = []
    for L in lines:
        if L.startswith("#pragma") or L.startswith("#include"):
            headers.append(L)
        else:
            body_lines.append(L)
    body = "\n".join(body_lines)

    # Extract NN_WEIGHTS literal verbatim
    m_w = re.search(r'"([^"]{10000,})"', body)
    assert m_w, "NN_WEIGHTS literal not found!"
    if weights_override is not None:
        w_raw = weights_override.read_text(encoding="utf-8").strip()
        w_lit = '"' + w_raw + '"'
        w_utf16 = utf16_len(w_raw)
    else:
        w_lit = m_w.group(0)
        w_utf16 = utf16_len(m_w.group(1))
    W_SENTINEL = '"__W_SENTINEL__"'
    body = body[:m_w.start()] + W_SENTINEL + body[m_w.end():]

    # Dead-code cleanup (0 behavioral change)
    body = re.sub(r'if\s*\(\s*\(\s*!\s*0\s*\)\s*\)\s*fprintf\s*\(\s*stderr[^;]+;\s*', '', body)
    body = re.sub(
        r'\{\s*D\s+z\s*=\s*ms\s*\(\s*\)\s*;\s*TE\s*=\s*ns\s*\(\s*\)\s*;.*?CL0\s*=\s*s\s*\?\s*3\s*:\s*mx\s*\([^;]+;\s*\}',
        '', body, flags=re.S
    )
    body = re.sub(r'if\s*\(\s*n\s*>\s*1\s*&&\s*TE\s*\)\s*EG\s*=[^;]+;', '', body)
    body = re.sub(r'I\s+q\s*\[\s*2\s*\]\s*=\s*\{\s*-\s*1\s*,\s*-\s*1\s*\}\s*,\s*t\s*=\s*CU\s*\.\s*Ε\s*\[\s*0\s*\]\s*;', '', body)
    body = re.sub(
        r'for\s*\(\s*int\s+k\s*=\s*0\s*;\s*k\s*<\s*\(\s*2\s*\)\s*;\s*k\s*\+\+\s*\)\s*if\s*\(\s*I\s+x\s*=\s*q\s*\[\s*k\s*\]\s*;\s*x\s*>=\s*0\s*\)\s*\{.*?\.15f\s*\)\s*;\s*\}\s*\}',
        '', body, flags=re.S
    )
    body = re.sub(r'else\s*\{\s*da\s*\(\s*CU\s*,\s*PL\s*->\s*o\s*,\s*0\s*,\s*a\s*,\s*m\s*\)\s*;\s*UN\s*=\s*KU\s*=\s*0\s*;\s*\}', '', body)
    body = re.sub(r'if\s*\(\s*!\s*r\s*\)\s*\{', '{', body)
    body = re.sub(r'I\s+l\s*=\s*n\s*==\s*1\s*\?\s*0\s*:\s*0\s*;', '', body)
    body = re.sub(r'I\s+l1\s*=\s*l\s*\?[^;]+;', '', body)
    body = re.sub(r'\(\s*l\s*\?\s*i\s*<\s*l1\s*:\s*ms\s*\(\s*\)\s*<\s*т\s*\)', '(ms()<т)', body)
    body = re.sub(r'\(\s*l\s*\?\s*i\s*<\s*l\s*:\s*ms\s*\(\s*\)\s*<\s*b\s*\)', '(ms()<b)', body)
    body = re.sub(r'if\s*\(\s*!\s*l\s*\)\s*\{', '{', body)
    body = re.sub(r'(__attribute__\s*\(\(\s*always_inline\s*\)\)\s*){2,}', '__attribute__((always_inline)) ', body)
    body = re.sub(r'!\s*0\s*&&', '', body)
    # Remove unused _chk() validation in nn::Net (hardcoded verified weights!)
    body = re.sub(r'__attribute__\s*\(\(\s*always_inline\s*\)\)\s*inline\s+bool\s+_chk\s*\([^)]+\)\s*const\s*\{[^}]+\}', '', body)
    body = re.sub(r'if\s*\(\s*!\s*_chk\s*\(\s*F0\s*\)\s*\)\s*\{\s*free\s*\(\s*d\s*\)\s*;\s*return\s+0\s*;\s*\}', '', body)
    body = re.sub(r'if\s*\(\s*!\s*ok\s*\|\|\s*n\s*<\s*10\s*\|\|\s*d\s*\[\s*0\s*\]\s*!=\s*5\s*\)\s*\{\s*free\s*\(\s*d\s*\)\s*;\s*return\s+0\s*;\s*\}', '', body)
    # Remove 100% dead `if constexpr(!U8) if(o+1==L.o){...}` branch in lw()
    body = re.sub(r'if\s+constexpr\s*\(\s*!\s*U8\s*\)\s*if\s*\(\s*o\s*\+\s*1\s*==\s*L\s*\.\s*o\s*\)\s*\{.*?return\s*;\s*\}', '', body, flags=re.S)
    # Replace boolean literals `true`/`false` -> `1`/`0` (identical in C++!)
    body = re.sub(r'\btrue\b', '1', body)
    body = re.sub(r'\bfalse\b', '0', body)
    # Remove unused `V5_FLIP8` and dead `RL` in `norl`
    body = re.sub(r'constexpr\s+int\s+V5_FLIP8\s*\[\s*8\s*\]\s*=\s*\{[^}]+\}\s*;', '', body)
    if '.012f' not in body:
        body = re.sub(r'memcpy\s*\(\s*RL\s*,\s*l\s*,\s*49\s*\*\s*sizeof\s*\(\s*F\s*\)\s*\)\s*;', '', body)
        body = re.sub(r'F\s+r\s*=\s*RL\s*\[\s*7\s*\*\s*X\s*\[\s*0\s*\]\s*\[\s*a\s*\]\s*\+\s*X\s*\[\s*1\s*\]\s*\[\s*b\s*\]\s*\]\s*;', '', body)
        body = re.sub(r'F\s+RL\s*\[\s*49\s*\]\s*;', '', body)
    # Specialize bk<7> directly (remove template<I M> and all M==7?...:... branches!)
    body = re.sub(r'template\s*<\s*I\s+M\s*>\s*__attribute__\s*\(\(\s*noinline\s*\)\)\s*Y\s+bk\s*\(', 'Y bk(', body)
    body = re.sub(r'\bbk\s*<\s*7\s*>', 'bk', body)
    body = re.sub(r'M\s*==\s*7\s*\?\s*li\s*\[\s*j\s*\]\s*:\s*l\s*\[\s*i\s*\]\s*\+\s*l\s*\[\s*M\s*\+\s*j\s*\]', 'li[j]', body)
    body = re.sub(r'M\s*==\s*7\s*\?\s*V5_KEEP7\s*\[\s*j\s*\]\s*:\s*j', 'V5_KEEP7[j]', body)
    body = re.sub(r'ec\s*\(\s*M\s*,\s*i\s*,\s*j\s*\)', '((V5_KEEP7[i]<<3)|V5_KEEP7[j])', body)
    body = re.sub(r'constexpr\s+I\s+E\s*=\s*M\s*-\s*2\s*,\s*B\s*=\s*M\s*-\s*1', 'constexpr I E=5,B=6', body)
    body = re.sub(r'<\s*\(\s*M\s*\)', '<(7)', body)
    body = re.sub(r'l\s*\+\s*M\s*\*\s*i', 'l+7*i', body)
    # Remove unused ec() helper
    body = re.sub(r'__attribute__\s*\(\(\s*always_inline\s*\)\)\s*inline\s+I\s+ec\s*\([^)]+\)\s*\{[^}]+\}', '', body)
    # In prod mode, hardcode 950ms / 62ms directly without getenv/atof/EB/EB1
    if prod_mode:
        body = re.sub(r'D\s+bud\s*\(\s*I\s+n\s*\)\s*\{[^}]+\}', 'D bud(I n){return n==1?950.:62.;}', body)
        body = re.sub(r'auto\s+g\s*=\s*\[\s*\]\s*\([^)]+\)\s*\{[^}]+\}\s*;\s*EB\s*=\s*g\s*\([^;]+;\s*EB1\s*=\s*g\s*\([^;]+;', '', body)
        body = re.sub(r'D\s+EB\s*=\s*-\s*1\s*,\s*EB1\s*=\s*-\s*1\s*;', '', body)
    # Remove unused `bool ok = 1;` error checks in nn::Net::load()
    body = re.sub(r'if\s*\(\s*!\s*s\s*\|\|\s*\*\s*s\s*!=\s*\'~\'\s*\)\s*return\s+0\s*;', '', body)
    body = re.sub(r'if\s*\(\s*v\s*<\s*0\s*\)\s*\{\s*ok\s*=\s*0\s*;\s*break\s*;\s*\}', '', body)
    body = re.sub(r'if\s*\(\s*x\s*!=\s*R0\s*\)\s*ok\s*=\s*0\s*;', '', body)
    body = re.sub(r'return\s+ok\s*&&\s*p\s*==\s*n\s*;', 'return 1;', body)
    body = re.sub(r'bool\s+ok\s*=\s*1\s*;', '', body)
    # Remove redundant `static constexpr` -> `constexpr`
    body = re.sub(r'\bstatic\s+constexpr\b', 'constexpr', body)
    # Shorten exact double literals `0.0`->`0.`, `1.0`->`1.`, `2.0`->`2.`, `18.0`->`18.`, `360000.0`->`36e4`
    body = re.sub(r'\b(\d+)\.0\b', r'\1.', body)
    body = body.replace('360000.', '36e4')
    # Remove dead `mpr` `ETA_OBS_IDX_V5`? Keep only if used (check `ei` comes from weights!)
    body = re.sub(r',\s*ETA_OBS_IDX_V5\s*=\s*2', '', body)
    # Remove redundant `using namespace std;` duplicates? Keep in nn and sb.
    # Strip dead timing globals in sb
    body = re.sub(r'D\s+EG\s*=[^;]+;', '', body)
    body = re.sub(r'F\s+LV\s*=[^;]+;', '', body)
    body = re.sub(r'I\s+SC\s*=[^;]+;', '', body)
    body = re.sub(r'I\s+CL0\s*=[^;]+;', '', body)
    body = re.sub(r'D\s+ER\s*=[^;]+;', '', body)
    body = re.sub(r'U\s+TE\s*=[^;]+;', '', body)
    body = re.sub(r'LV\s*=\s*v\s*;', '', body)
    body = re.sub(r'D\s+Я\s*=\s*0\s*,\s*з\s*=\s*0\s*;', '', body)
    body = re.sub(r'b\s*=\s*Я\s*=\s*bud\s*\(\s*n\s*\)', 'b=bud(n)', body)
    body = re.sub(r'Я\s*=\s*b\s*;', '', body)
    body = re.sub(r'd0\s*:\s*з\s*=\s*mx\s*\([^;]+;', 'd0:', body)
    # Remove `if(!NET.load(NN_WEIGHTS))return 0;` -> `NET.load(NN_WEIGHTS);`
    body = re.sub(r'if\s*\(\s*!\s*NET\s*\.\s*load\s*\(\s*NN_WEIGHTS\s*\)\s*\)\s*return\s+0\s*;', 'NET.load(NN_WEIGHTS);', body)
    # Remove unused `r`, `u`, `v` in main() (leave `i` alone outside main!)
    body = re.sub(r'I\s+a\s*=\s*0\s*,\s*i\s*=\s*0\s*,\s*r\s*=\s*0\s*,\s*u\s*=\s*0\s*,\s*o\s*=\s*0\s*,\s*wm\s*=\s*0\s*;', 'I a=0,i=0,o=0,wm=0;', body)
    body = re.sub(r'F\s+v\s*=\s*0\s*;', '', body)
    body = re.sub(r'u\s*=\s*kp\s*\(\s*c\s*\)\s*;', 'kp(c);', body)
    body = re.sub(r'v\s*=\s*PL\s*->\s*v\s*;', '', body)

    headers = [h for h in headers if h.strip() != "#include <math.h>"]
    headers = [h.replace('#pragma GCC optimize("O3,no-math-errno")', '#pragma GCC optimize("O3")') for h in headers]

    used = set(body)
    pool = build_sym_pool(used)
    pool_idx = 0
    LOOP_SYM = pool[pool_idx]; pool_idx += 1

    toks = TOK_RE.findall(body)
    print(f"After dead-code cleanup: {len(toks)} tokens, {utf16_len(join_tokens(toks)):,} UTF-16")

    # Pass 0: Rewrite simple 0..N for-loops using LOOP_SYM(v, ub)
    def rewrite_for_loops(toks, lsym):
        out = []
        i = 0; n = len(toks); cnt = 0
        while i < n:
            if (i + 10 < n and toks[i] == 'for' and toks[i+1] == '('
                and toks[i+2] in ('int', 'I') and is_word(toks[i+3])
                and toks[i+4] == '=' and toks[i+5] == '0' and toks[i+6] == ';'
                and toks[i+7] == toks[i+3] and toks[i+8] == '<'):
                v = toks[i+3]
                j = i + 9; depth = 0
                while j < n and not (toks[j] == ';' and depth == 0):
                    if toks[j] == '(': depth += 1
                    elif toks[j] == ')': depth -= 1
                    j += 1
                if j + 3 < n and toks[j] == ';' and toks[j+1] == v and toks[j+2] == '++' and toks[j+3] == ')':
                    ub = toks[i+9:j]
                    if len(ub) >= 2 and ub[0] == '(' and ub[-1] == ')':
                        d = 0; ok = True
                        for idx_u, ut in enumerate(ub):
                            if ut == '(': d += 1
                            elif ut == ')': d -= 1
                            if d == 0 and idx_u < len(ub) - 1: ok = False; break
                        if ok: ub = ub[1:-1]
                    if ',' not in ub:
                        out.extend([lsym, '(', v, ','] + ub + [')'])
                        i = j + 4; cnt += 1; continue
            out.append(toks[i]); i += 1
        return out, cnt

    toks, n_loops = rewrite_for_loops(toks, LOOP_SYM)
    print(f"Rewrote {n_loops} for-loops -> {utf16_len(join_tokens(toks)):,} UTF-16")

    # Pass 1: AUTOMATIC native 1-char renaming of EVERY non-reserved user identifier of length >= 2!
    # Check count >= 1 (even count == 1 saves L - 1 chars for ZERO #define cost!!)
    id_counts = Counter()
    for t in toks:
        if len(t) >= 2 and (t[0].isalpha() or t[0] == '_' or ord(t[0]) > 127) and not is_num(t) and not is_reserved(t):
            id_counts[t] += 1

    rmap = {}
    for name, cnt in id_counts.most_common():
        if pool_idx >= len(pool):
            break
        sym = pool[pool_idx]; pool_idx += 1
        rmap[name] = sym
    toks = [rmap.get(t, t) for t in toks]
    print(f"After AUTO 1-char rename ({len(rmap)} user ids): {utf16_len(join_tokens(toks)):,} UTF-16")

    # Pass 2: Preprocessor-Safe Fast Greedy Multi-Token #define Compression!
    # Rule: NEVER create a macro that splits an argument list of LOOP_SYM or _mm* (i.e. inside fmacro_mask, only allow single tokens or balanced spans without top-level comma!).
    fmacro_names = {LOOP_SYM}
    macros = [(f"{LOOP_SYM}(i,n)", "for(int i=0;i<(n);i++)")]

    for step in range(max_macros):
        if pool_idx >= len(pool):
            break
        n = len(toks)
        fmask = compute_fmacro_mask(toks, fmacro_names)

        # Index the actual matches once so candidate scoring need not scan the body again.
        matches = defaultdict(list)
        masked = [0]
        for value in fmask:
            masked.append(masked[-1] + value)
        sentinel = toks.index(W_SENTINEL)
        for i in range(n):
            t0_ = toks[i]
            if t0_ != W_SENTINEL and t0_ not in fmacro_names and not t0_.startswith(TRUE_FMACRO_PREFIX):
                L0_ = utf16_len(t0_)
                if L0_ >= 3 or (L0_ == 2 and is_word(t0_)):
                    matches[(t0_,)].append(i)

        # Multi-token patterns (outside fmacro_mask, PLUS complete LOOP_SYM(v,ub) calls!)
        for k in range(2, 10):
            for i in range(n - k + 1):
                end = i + k
                if i <= sentinel < end:
                    continue
                if masked[i] != masked[end] and not (
                    toks[i] == LOOP_SYM and toks[end - 1] == ')' and
                    (i == 0 or not fmask[i - 1]) and (end == n or not fmask[end])
                ):
                    continue
                pat = tuple(toks[i:i+k])
                matches[pat].append(i)

        best_gain = 0
        best_pat = None
        best_rep_str = None

        top_cands = []
        for pat, positions in matches.items():
            approx_cnt = len(positions)
            if approx_cnt < 2:
                continue
            if len(pat) > 1 and not pat_has_balanced_parens_around_comma(pat):
                continue
            s_pat = join_tokens(pat)
            L = utf16_len(s_pat)
            if L <= 1:
                continue
            # For L==2, ONLY keep patterns whose BOTH edges are non-word chars (e.g. `){`, `;}`, `);`, `],`),
            # because word-bounded L==2 patterns require extra spaces -> net gain <= 0 and clog top_cands!
            if L == 2 and (is_word(s_pat[0]) or is_word(s_pat[-1])):
                continue
            ub = approx_cnt * (L - 1) - (11 + L)
            if ub > best_gain:
                top_cands.append((ub, pat, s_pat, L))
        top_cands.sort(key=lambda x: x[0], reverse=True)

        def span_ok(i, k):
            if k == 1:
                return True
            if not any(fmask[i:i+k]):
                return True
            return (toks[i] == LOOP_SYM and toks[i+k-1] == ')'
                    and (i == 0 or not fmask[i-1]) and (i + k == n or not fmask[i+k]))

        for ub, pat, s_pat, L in top_cands[:120]:
            if ub <= best_gain:
                break
            k = len(pat)
            end = 0; cnt = 0; extra_sp = 0
            for i in matches[pat]:
                if i < end:
                    continue
                old_l = 1 if (i > 0 and need_space(toks[i-1], toks[i])) else 0
                old_r = 1 if (i + k < n and need_space(toks[i+k-1], toks[i+k])) else 0
                new_l = 1 if (i > 0 and need_space(toks[i-1], 'X')) else 0
                new_r = 1 if (i + k < n and need_space('X', toks[i+k])) else 0
                extra_sp += (new_l - old_l) + (new_r - old_r)
                cnt += 1
                end = i + k
            if cnt < 2:
                continue
            gain = cnt * (L - 1) - extra_sp - (11 + L)
            if gain > best_gain:
                best_gain = gain
                best_pat = pat
                best_rep_str = s_pat

        if best_pat is None:
            print(f"Stopped at {step} object macros in {time.time()-t0:.1f}s.")
            break

        sym = pool[pool_idx]; pool_idx += 1
        macros.append((sym, best_rep_str))
        k = len(best_pat)
        new_toks = []
        i = 0
        while i < n:
            if i <= n - k and span_ok(i, k) and tuple(toks[i:i+k]) == best_pat:
                new_toks.append(sym)
                i += k
            else:
                new_toks.append(toks[i])
                i += 1
        toks = new_toks
        if (step + 1) % 100 == 0:
            code_u16 = sum(utf16_len(f"#define {m} {v}\n") for m, v in macros) + utf16_len(join_tokens(toks))
            print(f"  step {step+1}: tokens={len(toks)}, code_only={code_u16:,} UTF-16 (last gain={best_gain}, {ascii(best_rep_str)})", flush=True)

    hdr_str = "\n".join(headers) + "\n"
    def_str = "".join(f"#define {m} {v}\n" for m, v in macros)
    body_str = join_tokens(toks)
    idx_w = body_str.find(W_SENTINEL)
    assert idx_w >= 0
    final_body = body_str[:idx_w] + "\n" + w_lit + "\n" + body_str[idx_w + len(W_SENTINEL):]
    final_src = hdr_str + def_str + final_body + "\n"

    tot_u16 = utf16_len(final_src)
    code_u16 = tot_u16 - w_utf16
    out_path.write_text(final_src, encoding="utf-8")
    print(f"\n=== PACK RESULT: {out_path.name} ({time.time()-t0:.1f}s) ===", flush=True)
    print(f"  Macros:    {len(macros)}")
    print(f"  Headers:   {utf16_len(hdr_str):,}")
    print(f"  Defines:   {utf16_len(def_str):,}")
    print(f"  Body:      {utf16_len(body_str) - len(W_SENTINEL):,}")
    print(f"  Code only: {code_u16:,} UTF-16")
    print(f"  Weights:   {w_utf16:,} UTF-16")
    print(f"  TOTAL:     {tot_u16:,} / 100,000 UTF-16 ({100000 - tot_u16:+,} margin)", flush=True)
    return tot_u16

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=NZ / "ab_v113a2_norl.cpp")
    ap.add_argument("--out", type=Path, default=NZ / "novapod_v113a2_71k_packed.cpp")
    ap.add_argument("--weights", type=Path, default=None)
    ap.add_argument("--keep-env", action="store_true")
    args = ap.parse_args()
    tot = minify_cpp(args.src, args.out, max_macros=900, prod_mode=not args.keep_env, weights_override=args.weights)
    exe = args.out.with_suffix(".exe")
    cmd = [
        str(ZIG), "c++", "-O3", "-std=c++17", "-march=native",
        "-mavx2", "-mfma", "-mbmi2", "-mpopcnt", "-mlzcnt",
        "-fno-math-errno", "-fno-exceptions", "-fno-rtti",
        str(args.out), "-o", str(exe),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print("COMPILE FAILED:\n", r.stderr[:4000])
        sys.exit(1)
    print(f"PACKED COMPILE PASS -> {exe.name} ({exe.stat().st_size:,} B)", flush=True)
