// First-turn diagnostic for an unranked C++ test game.
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cpuid.h>
#include <immintrin.h>

#ifdef __OPTIMIZE__
constexpr int defaultOptimized=1;
#else
constexpr int defaultOptimized=0;
#endif
#ifdef __AVX2__
constexpr int defaultAVX2=1;
#else
constexpr int defaultAVX2=0;
#endif

using Kernel=void (*)(unsigned*,const unsigned*,int,unsigned);
#define LOOP_BODY for(int i=0;i<n;++i) a[i]=(a[i]+b[i]*17u)^key
__attribute__((noipa)) void normal(unsigned* a,const unsigned* b,int n,unsigned key){LOOP_BODY;}
#pragma GCC push_options
#pragma GCC optimize("O3")
__attribute__((noipa)) void optimized(unsigned* a,const unsigned* b,int n,unsigned key){LOOP_BODY;}
#pragma GCC target("avx2,fma")
__attribute__((noipa)) int vectorTest(int seed) {
    alignas(32) int16_t a[16],b[16];
    alignas(32) int out[8];
    for(int i=0;i<16;++i){a[i]=i+1+(seed&7);b[i]=2+i%3;}
    auto x=_mm256_load_si256(reinterpret_cast<const __m256i*>(a));
    auto y=_mm256_load_si256(reinterpret_cast<const __m256i*>(b));
    __m256i packed;
    asm volatile("vpmaddwd %2,%1,%0":"=x"(packed):"x"(x),"x"(y));
    _mm256_store_si256(reinterpret_cast<__m256i*>(out),packed);
    int checks=0;
    for(int i=0;i<8;++i) checks+=out[i]==a[2*i]*b[2*i]+a[2*i+1]*b[2*i+1];
    auto xf=_mm256_cvtepi32_ps(packed),yf=_mm256_set1_ps(3);
    auto sum=_mm256_set1_ps(.5f);
    asm volatile("vfmadd231ps %2,%1,%0":"+x"(sum):"x"(xf),"x"(yf));
    alignas(32) float f[8];
    _mm256_store_ps(f,sum);
    for(int i=0;i<8;++i) checks+=f[i]==3.f*out[i]+.5f;
    return checks;
}
#pragma GCC pop_options

long long measure(Kernel f,unsigned seed,unsigned& check) {
    alignas(64) unsigned a[1024],b[1024];
    for(int i=0;i<1024;++i) a[i]=seed+i,b[i]=17u*i+1;
    auto start=std::chrono::steady_clock::now();
    for(int k=0;k<900;++k) f(a,b,1023,seed+k);
    long long us=std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now()-start).count();
    check=a[seed%1023];
    return us;
}

void diagnose(int seed){
    unsigned a,b,c,d,lo=0,hi=0;
    __cpuid_count(1,0,a,b,c,d);
    bool avx=c&bit_AVX, osxsave=c&bit_OSXSAVE, fma=c&bit_FMA;
    if(osxsave) asm volatile("xgetbv":"=a"(lo),"=d"(hi):"c"(0));
    __cpuid_count(7,0,a,b,c,d);
    bool avx2=b&bit_AVX2;
    int checks=avx&&avx2&&fma&&(lo&6)==6 ? vectorTest(seed) : 0;
    std::fprintf(stderr,"CPU GCC=%s optimized_default=%d avx2_default=%d avx=%d avx2=%d fma=%d osxsave=%d ymm_os=%d vector_lanes_ok=%d/16\n",
                 __VERSION__,defaultOptimized,defaultAVX2,avx,avx2,fma,osxsave,(lo&6)==6,checks);
    unsigned s1,s2;
    long long times[2][5];
    for(int r=0;r<5;++r) for(int k=0;k<2;++k) {
        int j=(r+k)%2;
        times[j][r]=measure(j?optimized:normal,seed+r,j?s2:s1);
        if(k==1 && s1!=s2) std::fprintf(stderr,"kernel output mismatch\n");
    }
    for(auto& t:times) std::sort(t,t+5);
    std::fprintf(stderr,"KERNEL default_us=%lld pragma_O3_us=%lld\n",times[0][2],times[1][2]);
}

int main(){
    int laps,n,cp[16][2];
    if(std::scanf("%d%d",&laps,&n)!=2 || n<2 || n>16) return 0;
    for(int i=0;i<n;++i) if(std::scanf("%d%d",&cp[i][0],&cp[i][1])!=2) return 0;
    for(int t=0;;++t){
        int state[4][6];
        for(auto& p:state) for(auto& v:p) if(std::scanf("%d",&v)!=1) return 0;
        if(t==0) diagnose(cp[0][0]);
        for(int i=0;i<2;++i) {
            int next=state[i][5];
            std::printf("%d %d 200\n",cp[next][0],cp[next][1]);
        }
        std::fflush(stdout);
    }
}
