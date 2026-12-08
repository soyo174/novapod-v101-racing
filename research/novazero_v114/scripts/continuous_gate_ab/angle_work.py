"""Isolate angle normalization cost with identical work and recorded race inputs."""
import random
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from statistics import median

import clock_audit as ca
import physics_budget as pb
from v69_runtime import dump, HERE, digest
from v69_panel import DEST, ANGLE, checked_compile


def build_probes():
    old=ca.expand(DEST/"before_pack.cpp")
    new=ca.expand(DEST/"angle_before_pack.cpp")
    orig="D ь(U t=ヲ){return !targetTurn||turnNo==targetTurn?wall(t)/share:0.20*++deterministicTicks;}"
    fixed="D ь(U t=ヲ){return (turnNo==1?.025:.019)*++deterministicTicks;}"
    a=pb.instrument(old,True)
    b=pb.instrument(new,True)
    # Sample random headings plus exact and neighboring multiples of pi,
    # subnormals and signed zeros. Compare returned IEEE double bit patterns.
    prefix=new[:new.index("int main(){using namespace ヰ;")]
    previous=re.search(r"double Δ\(double ㄨ,double ㄩ\)\{[^}]+\}",old)[0].replace("double Δ(","double reference(")
    angle_test=prefix+"\nnamespace Ⴈ{"+previous+"}\n"+r"""
int main(){using namespace Ⴈ;long long n=0,m=0;auto check=[&](double x,double y){
 double a=reference(x,y),b=Δ(x,y);n++;if(memcmp(&a,&b,8))m++;};
 std::mt19937_64 rand(41943531);
 std::uniform_real_distribution<double> half(-Ⴉ,Ⴉ),wide(-20*Ⴉ,20*Ⴉ);
 for(int i=0;i<1000000;i++){double x=wide(rand);check(x,x+half(rand));check(x,wide(rand));}
 for(int i=-8;i<=8;i++)for(int j=-8;j<=8;j++)for(int k=-1;k<=1;k++)
 for(int l=-1;l<=1;l++){auto u=[](double x,int d){return d?std::nextafter(x,d<0?-INFINITY:INFINITY):x;};
 check(u(i*Ⴉ,k),u(j*Ⴉ,l));}
 for(double a:{0.,-0.,1e-310,-1e-310})for(double b:{0.,-0.,1e-310,-1e-310})check(a,b);
 printf("%lld %lld\n",n,m);return m!=0;}
"""
    home=DEST/"probes"
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures=[pool.submit(pb.compile_probe,name,code) for name,code in [
            ("angle_bits",angle_test),("fixed_revised",ca.one(a,orig,fixed)),("fixed_angle",ca.one(b,orig,fixed))]]
        for f in futures:f.result()
    pb.compile_probe("angle_timed",b)
    checked_compile([ca.GCC,"-std=gnu++17","-w","-DNDEBUG","-static-libgcc","-static-libstdc++",
                     ANGLE,"-o",home/"angle_standalone.exe"],home)


def benchmark():
    home=DEST/"probes"
    exact=subprocess.run([home/"angle_bits.exe"],capture_output=True,check=True)
    cases,mismatches=map(int,exact.stdout.split())
    fixtures={gid:ca.fixture(gid) for gid in ca.SCENARIOS["game_ids"]}
    for gid,f in fixtures.items():
        fixtures[gid]=dict(f,feed=f["feed"][:18])
    # AB/BA cross-over on all six inputs, including the opening. Interval
    # durations are read from the release's monotonic clock inside each decision.
    jobs=[(gid,rep) for gid in fixtures for rep in range(2)]
    random.Random(6902).shuffle(jobs)
    rows=[];checks=0
    for gid,rep in jobs:
        order=["revised","angle"] if (list(fixtures).index(gid)+rep)%2==0 else ["angle","revised"]
        groups={label:ca.measure(fixtures[gid],0,"desktop",str(home/("fixed_"+label))) for label in order}
        for a,b in zip(groups["revised"],groups["angle"],strict=True):
            invariant=lambda v:{k:w for k,w in v.items() if not k.endswith("_ms")}
            assert invariant(a)==invariant(b), (gid,a["turn"],{k:(v,b[k]) for k,v in invariant(a).items() if v!=b[k]})
            checks+=1
        rows.append(dict(game=gid,repeat=rep,order=order,iterations=sum(r["iterations"] for r in groups["revised"]),
            plans=sum(r["mpc_plans"] for r in groups["revised"]),
            ordinary_ms={lab:sum(r["emulated_output_ms"] for r in g[1:]) for lab,g in groups.items()},
            opening_ms={lab:g[0]["emulated_output_ms"] for lab,g in groups.items()}))
    ordered=sorted((r["ordinary_ms"]["angle"]/r["ordinary_ms"]["revised"]-1)*100 for r in rows)
    live={}
    for tier in ("slow_proxy","fast_proxy"):
        tasks=[(gid,lab) for gid in ca.SCENARIOS["whole_replays"] for lab in ("revised","angle")]
        random.Random(796+len(tier)).shuffle(tasks)
        result={k:[] for k in ("revised","angle")}
        for gid,lab in tasks:
            f=ca.fixture(gid)
            result[lab]+=ca.measure(f,0,tier,str(home/(lab+"_timed")))[1:]
        live[tier]={lab:dict(count=len(g),iterations=median(x["iterations"] for x in g),
            mpc_plans=median(x["mpc_plans"] for x in g),qre=median(x["qre_passes"] for x in g),
            latency_p95=sorted(x["emulated_output_ms"] for x in g)[(95*len(g)+99)//100-1],
            late=sum(x["emulated_output_ms"]>75 for x in g)) for lab,g in result.items()}
    report=dict(compared_double_values=cases,mismatches=mismatches,fixed_decisions_compared=checks,
        packed_sha256=digest(ANGLE),packed_utf16=len(ANGLE.read_bytes().decode("utf8").encode("utf-16-le"))//2,
        total_fixed_iterations=sum(r["iterations"] for r in rows),total_fixed_plans=sum(r["plans"] for r in rows),
        ordinary_paired_elapsed_change_percent=median(ordered),faster_blocks=sum(x<0 for x in ordered),
        blocks=len(rows),paired_work=rows,wall_clock=live,
        method="Balanced AB/BA order, 18 consecutive observations on each of six official replay inputs, twice. A synthetic clock gives both bots exactly the same work. Wall time is then a separate measurement. Full real-time replay on the two Yizhi1026 seat orders uses the same native 8% MPC budget for both variants.")
    dump(HERE.parents[1]/"results/gen7b18_v69_exact_angle_work.json",report)
    print("identical decisions",checks,"elapsed change %",median(ordered),"wall",live,flush=True)


if __name__=="__main__":
    build_probes() if "--build" in sys.argv else benchmark()
