"""Portable fixed-input 4-case (8-subcase) verification of bp4_j49 shield coverage in V105.1.
Also checks UTF-16 < 100,000, byte-exact weight preservation, build_candidate.py determinism, and C++17 O3+AVX2 compile."""
import argparse
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OLD_CPP = ROOT / "experiments" / "novapod_v105_joint_rescue_candidate.cpp"
NEW_CPP = ROOT / "versions" / "novapod_v105_1.cpp"
BUILDER = ROOT / "research" / "v105_challenge" / "build_candidate.py"

HARNESS = r'''
#include <cstdio>
#include <cmath>
#include <cassert>

static const char* act_name(int a) {
    switch(a) {
        case 0: return "-18@200";
        case 1: return "0@200";
        case 2: return "+18@200";
        case 3: return "-18@0";
        case 5: return "+18@0";
        case 6: return "SHIELD";
        case 7: return "BOOST";
        default: return "?";
    }
}

static void run_case(const char* title, const float l[49], const unsigned char m0[7], const unsigned char m1[7], float temp, bool check_post, const int exp_a[4]) {
    G g{};
    Y o[4] = {0, 1, 2, 3};
    Y m[2][8] = {};
    for (int i = 0; i < 7; ++i) { m[0][i] = m0[i]; m[1][i] = m1[i]; }
    A out[4] = {};
    bp4_j49(g, o, 0, l, m, temp, out);
    printf("  [%s] codes=[%d, %d, %d, %d]\n", title, out[0].a, out[1].a, out[2].a, out[3].a);
    float sc[4] = {};
    int map8to7[8] = {0, 1, 2, 3, -1, 4, 5, 6};
    for (int k = 0; k < 4; ++k) {
        int a0 = out[k].a >> 3, a1 = out[k].a & 7;
        int i0 = map8to7[a0], i1 = map8to7[a1];
        sc[k] = l[7 * i0 + i1];
        printf("    slot %d: code=%2d -> (%d:%s, %d:%s)  logit=%+.3f  P=%.6f\n",
               k, out[k].a, a0, act_name(a0), a1, act_name(a1), sc[k], out[k].P);
    }
    if (check_post) {
        for (int k = 0; k < 4; ++k) {
            int a0 = out[k].a >> 3, a1 = out[k].a & 7;
            int i0 = map8to7[a0], i1 = map8to7[a1];
            assert(i0 >= 0 && i1 >= 0 && m0[i0] && m1[i1]);
            for (int j = k + 1; j < 4; ++j) assert(out[k].a != out[j].a);
        }
        if (m0[5]) { bool ok = false; for (int k = 0; k < 4; ++k) if ((out[k].a >> 3) == 6) ok = true; assert(ok); }
        if (m1[5]) { bool ok = false; for (int k = 0; k < 4; ++k) if ((out[k].a & 7) == 6) ok = true; assert(ok); }
        float e[4], sum = 0.f;
        for (int k = 0; k < 4; ++k) { e[k] = expf((sc[k] - sc[0]) * temp); sum += e[k]; }
        for (int k = 0; k < 4; ++k) assert(fabsf(out[k].P - e[k] / sum) < 1e-4f);
        for (int k = 0; k < 4; ++k) assert(out[k].a == exp_a[k]);
    }
}

static void init_logits(float l[49], float base = -10.f) {
    for (int i = 0; i < 49; ++i) l[i] = base - 0.01f * i;
}

int main() {
    const unsigned char ALL7[7] = {1,1,1,1,1,1,1}, NOSHD[7] = {1,1,1,1,1,0,1};
    const bool CHK = TEST_IS_AFTER;
    { float l[49]; init_logits(l); l[0]=10; l[1]=9; l[2]=8; l[3]=7; l[5*7+1]=5; l[1*7+5]=4; int e[4]={0,1,49,14};
      run_case("Case1A: both missing, 49(5.0)>14(4.0)", l, ALL7, ALL7, 1.f, CHK, e); }
    { float l[49]; init_logits(l); l[0]=10; l[1]=9; l[2]=8; l[3]=7; l[5*7+1]=4.5f; l[1*7+5]=5.5f; int e[4]={0,1,14,49};
      run_case("Case1B: both missing, 14(5.5)>49(4.5)", l, ALL7, ALL7, 1.f, CHK, e); }
    { float l[49]; init_logits(l); l[0]=10; l[1]=9; l[2]=8; l[5*7+1]=7; l[1*7+5]=4; int e[4]={0,1,49,14};
      run_case("Case2A: slot4=pod0 sole shield(49), need 14", l, ALL7, ALL7, 1.f, CHK, e); }
    { float l[49]; init_logits(l); l[0]=10; l[1]=9; l[2]=8; l[1*7+5]=7; l[5*7+1]=4; int e[4]={0,1,14,49};
      run_case("Case2B: slot4=pod1 sole shield(14), need 49", l, ALL7, ALL7, 1.f, CHK, e); }
    { float l[49]; init_logits(l); l[0]=10; l[5*7+5]=9; l[1]=8; l[2]=7; l[5*7+1]=6; l[1*7+5]=5; int e[4]={0,54,1,2};
      run_case("Case3A: double-shield(54) already in top-4", l, ALL7, ALL7, 1.f, CHK, e); }
    { float l[49]; init_logits(l); l[0]=10; l[1]=9; l[2]=8; l[3]=7; l[5*7+5]=6; l[5*7+1]=5; l[1*7+5]=5.5f; int e[4]={0,1,2,54};
      run_case("Case3B: both missing, pod0 best is 54", l, ALL7, ALL7, 1.f, CHK, e); }
    { float l[49]; init_logits(l); l[0]=10; l[1]=9; l[2]=8; l[3]=7; l[5*7+1]=5; l[1*7+5]=6; int e[4]={0,1,2,49};
      run_case("Case4A: only pod0 allowed, missing -> 49", l, ALL7, NOSHD, 1.f, CHK, e); }
    { float l[49]; init_logits(l); l[0]=10; l[1]=9; l[1*7+5]=8; l[2]=7; l[5*7+1]=6; int e[4]={0,1,14,2};
      run_case("Case4B: only pod1 allowed, already covered", l, NOSHD, ALL7, 1.f, CHK, e); }
    printf("ALL_TESTS_PASSED (checked=%d)\n", CHK ? 1 : 0);
    return 0;
}
'''


def detect_cxx(explicit):
    if explicit:
        return shlex.split(explicit)
    env = os.environ.get("CXX")
    if env:
        return shlex.split(env)
    for name in ("g++", "clang++"):
        p = shutil.which(name)
        if p:
            return [p]
    z = shutil.which("zig")
    if z:
        return [z, "c++"]
    raise SystemExit("No C++17 compiler found on PATH. Pass --compiler 'g++' or 'zig c++' or set CXX.")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--compiler", default=None, help="Compiler command (e.g. 'g++' or 'zig c++')")
    args = ap.parse_args()
    cxx = detect_cxx(args.compiler)

    old_txt = OLD_CPP.read_text(encoding="utf-8")
    new_txt = NEW_CPP.read_text(encoding="utf-8")
    u16 = len(new_txt.encode("utf-16-le")) // 2
    sha = hashlib.sha256(new_txt.encode("utf-8")).hexdigest()
    assert u16 < 100000
    print(f"[SIZE]    UTF-16 = {u16:,} / 100,000 (margin {100000 - u16})")

    w_re = re.compile(r'static const char NN_WEIGHTS\[\]="([^"]+)";')
    assert w_re.search(old_txt).group(1) == w_re.search(new_txt).group(1)
    print(f"[WEIGHTS] Byte-for-byte identical ({len(w_re.search(new_txt).group(1)):,} chars)")

    flags = cxx + ["-std=c++17", "-O3", "-mavx2", "-mfma", "-mbmi2", "-mpopcnt", "-mlzcnt", "-DNDEBUG", "-w"]
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        rebuilt = td / "rebuilt.cpp"
        subprocess.run([sys.executable, str(BUILDER), "--bp4-shield", str(rebuilt)], check=True, capture_output=True)
        assert rebuilt.read_bytes() == NEW_CPP.read_bytes()
        print(f"[REBUILD] Deterministic SHA-256 = {sha}")

        exe = td / ("cand.exe" if os.name == "nt" else "cand")
        asm = td / "cand.s"
        subprocess.run(flags + [str(NEW_CPP), "-o", str(exe)], check=True)
        subprocess.run(flags + ["-S", str(NEW_CPP), "-o", str(asm)], check=True)
        asm_t = asm.read_text(encoding="utf-8", errors="replace")
        print(f"[BUILD]   C++17 OK | asm vpmaddubsw={asm_t.count('vpmaddubsw')}, vfmadd={asm_t.count('vfmadd')}, ymm={asm_t.count('ymm')}")

        for lbl, pth, is_after in [("BEFORE (V105.1 joint)", OLD_CPP, 0), ("AFTER  (V105.1 final)", NEW_CPP, 1)]:
            mod = pth.read_text(encoding="utf-8").replace("int main(", "static int _bot_main(", 1)
            tcpp, texe = td / f"u{is_after}.cpp", td / (f"u{is_after}.exe" if os.name == "nt" else f"u{is_after}")
            tcpp.write_text(mod + "\nusing namespace 匪;\n" + HARNESS, encoding="utf-8")
            subprocess.run(flags + [f"-DTEST_IS_AFTER={is_after}", str(tcpp), "-o", str(texe)], check=True)
            res = subprocess.run([str(texe)], capture_output=True, text=True, check=True)
            print(f"\n=== {lbl} ===\n{res.stdout.strip()}")


if __name__ == "__main__":
    main()
