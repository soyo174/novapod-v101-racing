"""Pack pairs of int16 weights across eight outputs for exact AVX2/VNNI dot products."""
import argparse
from hashlib import sha256
from pathlib import Path
from build_candidate import TARGET, replace_once
from release_source import compact


def add_kernels(source, portable_only=False):
    # Preserve the original quantizer and all input, fp32 activation and scale
    # operations. Only the storage order and the integer dot products change.
    source = replace_once(source, "ay*dst=Wq+r*inP;", "")
    source = replace_once(source, "dst[j]=ay(ag(-4095,aA(4095,q)));",
                          "Wq[(r/8)*8*inP+(j/2)*16+(r%8)*2+(j%2)]=ay(ag(-4095,aA(4095,q)));")
    signature = "template<A ActMode,aj HasSkip>\naw Y aL zaS"
    kernel = """
template<int groups> ATTR static void FN(const I16* weights,const I16* input,int inP,__m256i* sums) {
    for(int block=0;block<groups;++block)sums[block]=_mm256_setzero_si256();
    for(int j=0;j<inP;j+=2){
        int packed;
        memcpy(&packed,input+j,4);
        __m256i pairValue=_mm256_set1_epi32(packed);
        for(int block=0;block<groups;++block){
            __m256i coeff=_mm256_loadu_si256(reinterpret_cast<const __m256i*>(weights+block*8*inP+8*j));
            sums[block]=DOT;
        }
    }
}
"""
    portable = kernel.replace("ATTR", "").replace("FN", "sumPairs").replace(
        "DOT", "_mm256_add_epi32(sums[block],_mm256_madd_epi16(pairValue,coeff))")
    fast = kernel.replace("ATTR", '__attribute__((target("avxvnni")))').replace("FN", "sumVnni").replace(
        "DOT", "_mm256_dpwssd_avx_epi32(sums[block],pairValue,coeff)")
    dispatch = """
template<int n> static void accumulateRows(const I16* weights,const I16* input,int inP,__m256i* sums) {
#if defined(__GNUC__) && __GNUC__>=12 && !defined(__clang__)
    if(__builtin_cpu_supports("avxvnni")){sumVnni<n>(weights,input,inP,sums);return;}
#endif
    sumPairs<n>(weights,input,inP,sums);
}
"""
    if portable_only:
        kernels = portable.replace("sumPairs", "accumulateRows")
    else:
        kernels = portable + "\n#if defined(__GNUC__) && __GNUC__>=12 && !defined(__clang__)\n" + fast + "\n#endif\n" + dispatch
    source = replace_once(source, signature, kernels + "\n" + signature)
    start = source.index("J(A aV=0;aV<outD;aV+=8){", source.index(signature))
    stop = source.index("aS z=bE(_mm256_cvtepi32_ps(acc8)", start)
    new_loop = """
for(int base=0;base<outD;){
    int groups=outD-base>=32?4:1;
    __m256i sums[4];
    if(groups==4)accumulateRows<4>(W+base*inP,xq,inP,sums);
    else accumulateRows<1>(W+base*inP,xq,inP,sums);
    for(int block=0;block<groups;++block){
        int row=base+8*block;
        __m256i acc8=sums[block];
"""
    source = source[:start] + new_loop + source[stop:]
    source = replace_once(source, "b9(y+aV,z);\n}\n}", "b9(y+aV,z);\n}\nbase+=8*groups;\n}\n}")
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("opponent", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--policy", choices=["original","reply","matrix"], default="original")
    parser.add_argument("--portable-only", action="store_true")
    args = parser.parse_args()
    raw = args.opponent.read_bytes()
    if args.opponent.resolve() == args.output.resolve() or sha256(raw).hexdigest() != TARGET:
        parser.error("Require the frozen opponent and a distinct output")
    if args.policy == "original":
        source = raw.decode().replace("\r\n","\n")
    elif args.policy == "reply":
        from response_search import assemble
        source = assemble(raw, headroom=True)
    else:
        from matrix_search import assemble
        source = assemble(raw)
    result = compact(add_kernels(source,args.portable_only), False)
    args.output.write_bytes(result.encode())
    print("UTF-16 units",len(result.encode("utf-16-le"))//2)


if __name__ == "__main__":
    main()
