#include <windows.h>
#include <immintrin.h>
#include <cstdio>
#include <chrono>
#include <cstring>
#include <cstdlib>
namespace workbench {
using real_clock=std::chrono::steady_clock;
inline int pred_quota,total_quota,pred_done;
inline long long wall_start,cycles_start,pred_us,post_start;
inline long long us(){return std::chrono::duration_cast<std::chrono::microseconds>(real_clock::now().time_since_epoch()).count();}
inline long long cycles(){unsigned long long n=0;QueryThreadCycleTime(GetCurrentThread(),&n);return n;}
inline void start(){
    static bool pinned=[](){
        DWORD_PTR allowed=0,system=0;
        if(GetProcessAffinityMask(GetCurrentProcess(),&allowed,&system) && allowed){
            DWORD_PTR bit=1;
            while((allowed>>1)!=0){allowed>>=1;bit<<=1;}
            SetThreadAffinityMask(GetCurrentThread(),bit);
        }
        return true;
    }();
    if(scanf("%d%d",&pred_quota,&total_quota)!=2)std::abort();
    wall_start=us();cycles_start=cycles();pred_done=0;pred_us=0;post_start=0;
}
struct Sample{
    unsigned long long& sum;unsigned long long start;
    Sample(unsigned long long& calls,unsigned long long& total,int stride):sum(total){
        start=(calls++%stride==0)?__rdtsc():0;
    }
    ~Sample(){if(start)sum+=__rdtsc()-start;}
};
inline unsigned long long calls[12]{},ticks[12]{};
}
