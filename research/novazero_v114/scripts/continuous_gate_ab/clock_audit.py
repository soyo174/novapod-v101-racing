"""Measure a single timed decision after an identical, deterministic replay prefix."""
from hashlib import sha256
from pathlib import Path
from statistics import median
import gzip
import json
import math
import os
import random
import re
import subprocess
import sys

from v69_runtime import GCC, ENV, HERE, ROOT, WORK, archived_game, dump, state_history

CANDIDATE = HERE.parents[1]/"src/novapod_gen7b_mpc8_aligned.cpp"

OUT = WORK / "audit_41943531"
DIGEST = "97cb836aba356a656acad7d588308f946bfaa24631f131a0c78c10e1b20839df"
# Midpoints of the historical V105.1 calibration, rounded. Hardware assignments on
# current ranked games are unavailable. These are sensitivity tests on one i5-12400F.
TIERS = {"desktop": 1., "fast_proxy": .55, "slow_proxy": .25}
SCENARIOS = {"game_ids":[938966408,938966409,938968004,938968005,938968765,938968766],
             "agent_id":6984389,"whole_replays":[938968765,938968766]}
REPLAY_DIR = ROOT/"bin/mpc-full-research/opening_capacity/checkpoint_audit_41941841"
api = None
if (REPLAY_DIR/"watch_submission.py").is_file():
    sys.path.insert(0, str(REPLAY_DIR))
    import watch_submission as api  # Optional legacy online collector.


def load_game(gid):
    path = OUT / f"{gid}.json.gz"
    if path.is_file():
        with gzip.open(path,"rt",encoding="utf8") as f:
            return json.load(f)
    raw = OUT / f"{gid}.json"
    if raw.exists():
        g = json.loads(raw.read_bytes())
    else:
        try:
            return archived_game(gid)
        except KeyError:
            if api is None:
                raise FileNotFoundError(f"Game {gid} is not in the offline archive") from None
            g = api.get(f"/games/{gid}?format=json")
    OUT.mkdir(parents=True,exist_ok=True)
    with gzip.open(path,"wt",encoding="utf8") as f:
        json.dump(g,f,separators=(",",":"),ensure_ascii=False)
    return g


def fixture(gid):
    g = load_game(gid)
    seat, = [a["index"] for a in g["agents"] if a.get("me")]
    xy = list(map(int,next(s[4:] for s in g["game_options"].splitlines() if s.startswith("map=")).split()))
    sides = [[x["stdout"].splitlines()[:2] for x in g["frames"] if x.get("agent")==k and "stdout" in x] for k in (0,1)]
    moves = [[" ".join(m.split()[:3]) for pair in frame for m in pair] for frame in zip(*sides,strict=True)]
    tape = dict(Seat=seat,Map=list(zip(xy[::2],xy[1::2],strict=True)),Moves=moves)
    _, stream = state_history(tape)
    end, = [line.split() for line in stream if line.startswith(b"###End ")]
    scores = g["scores"]
    winner = -1 if scores[0]==scores[1] else max(range(2),key=scores.__getitem__)
    assert int(end[1])==winner, (gid,end)
    mark = f"###Output {seat} ".encode()
    frames = [stream[i-4:i] for i,line in enumerate(stream) if line.startswith(mark)]
    assert len(frames)==len(moves), (gid,len(frames),len(moves))
    head = [b"3",str(len(tape["Map"])).encode(), *(f"{x} {y}".encode() for x,y in tape["Map"])]
    feed = []
    for frame, cmd in zip(frames, moves, strict=True):
        friendly = cmd[2*seat:2*seat+2]
        labels = [" ".join(s.replace("SHIELD","-1").replace("BOOST","-2") for s in friendly).encode()]
        feed.append(b"\n".join([*frame,*labels]))
    return dict(seat=seat, feed=feed, head=head, frames=frames, moves=moves,
                agent=next(a["agent_id"] for a in g["agents"] if a.get("me")),
                opponent=next(a["name"] for a in g["agents"] if not a.get("me")))


def expand(source=None):
    raw = (source or CANDIDATE).read_bytes()
    if source is None or source == CANDIDATE:
        assert sha256(raw).hexdigest()==DIGEST
    src = raw.decode()
    # Preserve the order of includes and GCC pragmas, including the __OPTIMIZE__
    # handling before immintrin.h. STL was originally included before the pragma.
    header,body=src.split("#include<immintrin.h>",1)
    header+="#include<immintrin.h>\n"
    p=subprocess.run([GCC,"-w","-E","-P","-std=gnu++17","-x","c++","-"],
        input=body.encode(),capture_output=True,env=ENV,check=True)
    body=re.sub(r"\\U([0-9a-fA-F]{8})|\\u([0-9a-fA-F]{4})",lambda m:chr(int(m[1] or m[2],16)),p.stdout.decode())
    return header+body


def one(src,a,b):
    assert src.count(a)==1,a
    return src.replace(a,b)


def instrument(src):
    src=one(src,"U ン(){", """
static int targetTurn, turnNo, deterministicTicks, plansCount, qreRuns, qreRows, qreCols, qreTimedOut, qreLate, reuse;
static double share=1, syncMS, rootMS, treeAMS, mpcMS, treeBMS, qreMS;
static int startVisits, firstIts, didPropose;
static int nodesBefore,depthTotal,depthCount,depthMax,rolls,rollSteps,finalists,rootBefore;
static int stoppedEdges,stoppedNodes,attempts,duplicatePlans;
U ン(){""")
    src=one(src,"D ь(U t=ヲ ){return(ン()-t)*1e-6 ;}", """
D wall(U t=ヲ){return (ン()-t)*1e-6;}
D ь(U t=ヲ){return !targetTurn||turnNo==targetTurn?wall(t)/share:0.20*++deterministicTicks;}""")
    src=one(src,"int main(){using namespace ヰ;", """
int main(int argc,char**argv){using namespace ヰ;
if(argc!=3)return 8; targetTurn=atoi(argv[1]);share=atof(argv[2]);if(share<=0)return 9;""")
    src=one(src,"for( I n=1;;n++){for(int p=0;", """
for( I n=1;;n++){turnNo=n;deterministicTicks=plansCount=qreRuns=qreRows=qreCols=qreTimedOut=qreLate=reuse=didPropose=0;for(int p=0;""")
    src=one(src,"խ(n);I a=0", "խ(n);syncMS=wall();I a=0")
    src=one(src,"c>0)両(c);else", "c>0){reuse=1;両(c);}else")
    src=one(src,"D о=ь(),Ջ=b-", "rootMS=wall();startVisits=й->n;nodesBefore=յ;rootBefore=й->k[0];depthTotal=depthCount=depthMax=rolls=rollSteps=finalists=stoppedEdges=stoppedNodes=attempts=duplicatePlans=0;D о=ь(),Ջ=b-")
    src=one(src,"丮:if( ь()<Ջ-2.)", "丮:firstIts=i;treeAMS=wall();if( ь()<Ջ-2.)")
    src=one(src,"丯.丫(*й,Щ,Ջ);}while", "丯.丫(*й,Щ,Ջ);}mpcMS=wall();while")
    src=one(src,"ծ:a=у [0][Կ(o,b-2.)].a;", "ծ:treeBMS=wall();a=у [0][Կ(o,b-2.)].a;qreMS=wall();")
    src=one(src,"ժ.Յ=.65f*(く/2)", "++plansCount;ժ.Յ=.65f*(く/2)")
    src=one(src,"int Ⴄ=თ.ы[0];","didPropose=1;int Ⴄ=თ.ы[0];")
    src=one(src,"}for( I t=d-1;t >=0;t--){N&X=й[a [t]];const N&C=","}++depthCount;depthTotal+=d;depthMax=std::max(depthMax,d);for( I t=d-1;t >=0;t--){N&X=й[a [t]];const N&C=")
    src=one(src,"G Ղ=ぶ;F ぷ=1;","++rolls;G Ղ=ぶ;F ぷ=1;")
    src=one(src,"if( Ⴚ(Ղ,Ⴜ,ぎ.data(),ъ.お(0,並", "++rollSteps;if( Ⴚ(Ղ,Ⴜ,ぎ.data(),ъ.お(0,並")
    src=one(src,"F Յ=.65f*く/ぴ","++finalists;F Յ=.65f*く/ぴ")
    src=one(src,"if( ն+k>ძ)return 0;","if( ն+k>ძ){++stoppedEdges;return 0;}")
    src=one(src,"if( յ>=Ⴙ)return 0;","if( յ>=Ⴙ){++stoppedNodes;return 0;}")
    src=one(src,"void セ(Լ ժ){uint32_t", "void セ(Լ ժ){++attempts;uint32_t")
    src=one(src,"if(!ス.insert(ゼ).second)return;","if(!ス.insert(ゼ).second){++duplicatePlans;return;}")
    src=one(src,"if( ь()>=Ջ||Z.Σ<0", "if((qreLate=(ь()>=Ջ))||Z.Σ<0")
    src=one(src,"if( r<2||!c)return b;D 丣=", "if( r<2||!c)return b;qreRows=r;qreCols=c;D 丣=")
    src=one(src,"if(!(q&15)&&ь()>=Ջ)break; D w=0;", "if(!(q&15)&&ь()>=Ջ){qreTimedOut=1;break;}++qreRuns;D w=0;")
    src=one(src,"fflush(stdout);}}", """
fflush(stdout);
if(!targetTurn||n==targetTurn) {
  const D end=wall();
  fprintf(stderr,"P %d %d %d %d %d %d %d %d %d %d %d %d %d %d %.5f %.5f %.5f %.5f %.5f %.5f %.5f %d %d %d\\n",
      n,i,firstIts,plansCount,qreRuns,qreRows,qreCols,qreTimedOut,qreLate,reuse,startVisits,didPropose,յ,ն,
      syncMS,rootMS-syncMS,treeAMS-rootMS,mpcMS-treeAMS,treeBMS-mpcMS,qreMS-treeBMS,end-qreMS,
      х.Ε[0],х.Ε[1],a);
  fprintf(stderr,"S %d %d %d %d %d %d %d %d %d %d %d %d %lld %lld %d %d %d %d\\n", nodesBefore,յ-nodesBefore,depthCount,depthTotal,
     depthMax,rolls,rollSteps,finalists,rootBefore,(int)й->k[0],(int)й->k[1],й->n,
     (long long)std::chrono::steady_clock::period::num,(long long)std::chrono::steady_clock::period::den,
     stoppedEdges,stoppedNodes,attempts,duplicatePlans);
  if(targetTurn)return 0;
}
// The next public observation resulted from the recorded commands. Feed those
// back into the shield/boost and heading tracker. Admit a warm trajectory only
// if the selected prefix actually had the same drive commands.
for(int k=0;k<2;k++){
  int x,y,power;if(scanf("%d%d%d",&x,&y,&power)!=3)return 10;
  int h=power==-1?Թ:(power==-2?Տ:power);
  const P&p=х.Β[k];auto heading=[&](double x,double y){
    double dx=x-p.x,dy=y-p.y;if(dx==0&&dy==0)return p.γ;
    double θ=Ι(dy,dx);return p.a<0?θ:p.γ+Κ(Δ(p.γ,θ),-Ժ,Ժ);
  };
  M &pm=ჭ[k];
  if(h!=pm.Ξ||fabs(Δ(heading(nearbyint(pm.ռ),nearbyint(pm.ս)),heading(x,y)))>1e-9)played7=-1;
  pm.ռ=x;pm.ս=y;pm.Ξ=h;
}
}}""")
    return src


def build():
    OUT.mkdir(parents=True,exist_ok=True)
    src=instrument(expand())
    f=OUT/"timed_decision.cpp";f.write_text(src,encoding="utf8",newline="\n")
    for label,flags in [("source_flags",[]),("compiler_o3",["-O3","-mavx2","-mfma","-mbmi2"])]:
        result=subprocess.run([GCC,"-std=gnu++17","-w","-DNDEBUG","-static-libgcc","-static-libstdc++",
            *flags,f,"-o",OUT/(label+".exe")],capture_output=True,env=ENV)
        if result.returncode:raise RuntimeError(result.stderr.decode("utf8","replace")[-1700:])


FIELDS=("turn iterations first_iterations mpc_plans qre_passes qre_rows qre_columns qre_stop_time "
        "qre_late reuse start_visits proposed nodes edges sync_ms prepare_ms tree_a_ms mpc_ms "
        "tree_b_ms qre_ms output_ms clock_self clock_enemy chosen").split()


def measure(fixture,target,tier,compiler):
    OUT.mkdir(exist_ok=True,parents=True)
    count=target or len(fixture["feed"])
    data=b"\n".join([*fixture["head"],*fixture["feed"][:count]])+b"\n"
    p=subprocess.run([OUT/(compiler+".exe"),str(target),str(TIERS[tier])],input=data,
        capture_output=True,check=True,cwd=OUT,timeout=125,env=ENV)
    lines=p.stdout.splitlines()
    metrics=[ln.split()[1:] for ln in p.stderr.splitlines() if ln.startswith(b"P ")]
    other=[list(map(int,ln.split()[1:])) for ln in p.stderr.splitlines() if ln.startswith(b"S ")]
    assert len(lines)==2*count and len(metrics)==(1 if target else count)
    results=[]
    for data,sm in zip(metrics,other,strict=True):
        v=dict(zip(FIELDS,[float(x) if "." in x.decode() else int(x) for x in data],strict=True))
        v.update(zip(("nodes_carried nodes_new traversals depth_sum depth_max mpc_rollouts mpc_steps mpc_reranked "
                      "root_arms_before root_arms_after root_arms_enemy root_visits_after clock_num clock_den edge_stops node_stops mpc_attempts mpc_duplicates").split(),sm,strict=True))
        assert v["traversals"]==v["iterations"]==v["root_visits_after"]-v["start_visits"]
        assert v["nodes_new"]<=v["iterations"] and (v["clock_num"],v["clock_den"])==(1,1000000000)
        assert v["mpc_plans"]<=v["mpc_attempts"]-v["mpc_duplicates"]
        v["avg_depth"]=v["depth_sum"]/max(1,v["traversals"])
        n=v["turn"]
        if target:
            assert n==target
            v["prefix"]=sha256(b"\n".join(lines[:-2])).hexdigest()
        v["command"]=[x.decode() for x in lines[2*n-2:2*n]]
        v["emulated_output_ms"]=sum(v[k] for k in FIELDS if k.endswith("_ms")) / TIERS[tier]
        results.append(v)
    return results[0] if target else results


def normalize(line,pod):
    x,y,thrust=line.split()
    px,py,_,_,a,_=map(int,pod.split())
    heading=math.degrees(math.atan2(int(y)-py,int(x)-px))
    if a>=0:
        delta=(heading-a+180)%360-180
        heading=a+min(18,max(-18,delta))
    return (heading,thrust)


def equivalent(a,b,pods):
    for first,second,pod in zip(a,b,pods[:2],strict=True):
        x,p=normalize(first,pod);y,q=normalize(second,pod)
        if p!=q or abs((x-y+180)%360-180)>.5:return False
    return True


def describe(rs):
    keys=["iterations","first_iterations","nodes_carried","start_visits","nodes_new","avg_depth","depth_max",
          "mpc_plans","mpc_attempts","mpc_duplicates","mpc_rollouts","mpc_steps","mpc_reranked","qre_passes","qre_rows","qre_columns","emulated_output_ms"]
    return dict(n=len(rs),median={k:median(r[k] for r in rs) for k in keys},
        edge_pool_stops=sum(r["edge_stops"]>0 for r in rs),node_pool_stops=sum(r["node_stops"]>0 for r in rs),
        iteration_p10_p90=[sorted(r["iterations"] for r in rs)[math.ceil(f*len(rs))-1] for f in [.1,.9]],
        qre_entered=sum(r["qre_rows"]>0 for r in rs),qre_timed_out=sum(r["qre_stop_time"] for r in rs),
        qre_entry_late=sum(r["qre_late"] for r in rs),mpc_proposed=sum(r["proposed"] for r in rs),
        beyond_official_deadline=sum(r["emulated_output_ms"]>(1000 if r["turn"]==1 else 75) for r in rs),
        p95_emulated_output_ms=sorted(r["emulated_output_ms"] for r in rs)[math.ceil(.95*len(rs))-1])


def run():
    OUT.mkdir(exist_ok=True,parents=True)
    cfg=SCENARIOS
    fixtures={gid:fixture(gid) for gid in cfg["game_ids"]}
    tasks=[]
    for gid,f in fixtures.items():
        end=len(f["frames"])
        targets=sorted({1,6,20,max(2,end//2),end-18,end-11,end-5})
        for n in targets:
            for tier in TIERS:
                tasks.append((gid,n,tier,"source_flags",0))
                tasks.append((gid,n,tier,"source_flags",1))
            tasks.append((gid,n,"desktop","compiler_o3",0))
    random.Random(41943531).shuffle(tasks)
    rows=[]
    for index,(gid,n,tier,compiler,repeat) in enumerate(tasks):
        f=fixtures[gid];v=measure(f,n,tier,compiler)
        v.update(game=gid,tier=tier,compiler=compiler,repeat=repeat)
        seat=f["seat"]
        ref=f["moves"][n-1][2*seat:2*seat+2]
        v["official_equivalent"]=equivalent(v["command"],ref,f["frames"][n-1])
        rows.append(v)
        if (index+1)%40==0:print("profile",index+1,"/",len(tasks),flush=True)
    dump(OUT/"decisions.json",rows)
    reg=[r for r in rows if r["turn"]!=1]
    by_case={}
    for r in rows:by_case.setdefault((r["game"],r["turn"]),{})[(r["tier"],r["compiler"],r["repeat"])]=r
    for key,items in by_case.items():
        pool=[r for (tier,cc,rep),r in items.items() if cc=="source_flags"]
        assert len({(r["prefix"],r["reuse"],r["start_visits"],r["clock_self"],r["clock_enemy"]) for r in pool})==1,key
    stats={}
    for tier,compiler in [*((t,"source_flags") for t in TIERS),("desktop","compiler_o3")]:
        group=[r for r in reg if r["tier"]==tier and r["compiler"]==compiler]
        stats[tier+"_"+compiler]={"regular":describe(group),"opening":describe([r for r in rows if r["turn"]==1 and r["tier"]==tier and r["compiler"]==compiler])}
    compare={}
    for first,second,r2 in [("slow_proxy","fast_proxy",0),("slow_proxy","desktop",0),("fast_proxy","desktop",0),
                             *((t,t,1) for t in TIERS)]:
        matches=0; total=0
        for (gid,n),items in by_case.items():
            if n==1:continue
            for rep in ([0] if first==second else [0,1]):
                a=items[(first,"source_flags",rep)];b=items[(second,"source_flags",r2 if first==second else rep)]
                total+=1; matches+=equivalent(a["command"],b["command"],fixtures[gid]["frames"][n-1])
        compare[first+"_"+second]=dict(same=matches,total=total,different=total-matches)
    exact_ids=[g for g,f in fixtures.items() if f["agent"]==cfg["agent_id"]]
    official={t: dict(matches=sum(r["official_equivalent"] for r in reg if r["tier"]==t and r["compiler"]=="source_flags" and r["game"] in exact_ids),
                      n=sum(1 for r in reg if r["tier"]==t and r["compiler"]=="source_flags" and r["game"] in exact_ids)) for t in TIERS}
    report=dict(submission=41943531,source_sha256=DIGEST,calibration="Historical V105.1 local-budget ratios, not measurements of current server hardware.",
        machine="Intel i5-12400F, Windows x86-64, GCC",gcc=subprocess.check_output([GCC,"-dumpfullversion"],text=True).strip(),
        tiers=TIERS,fixtures={gid:dict(seat=f["seat"],opponent=f["opponent"],agent=f["agent"]) for gid,f in fixtures.items()},
        regular_positions=len({(r["game"],r["turn"]) for r in reg}),total_measurements=len(rows),stats=stats,
        both_pods_equivalent_threshold="same drive mode/power and effective rotation within 0.5 degrees per pod using rounded observable orientation",
        comparisons=compare,same_submission_observed_actions=official,
        notes="Deterministic, lower-work prefix, recorded previous commands fed to hidden-state tracker. Repeated local-speed comparisons are paired on identical prefix outputs, carried visits and timers. End-to-end output and stage latency use wall time. Ratios emulate search throughput, not process startup, network delays, cache behavior or host scheduler stalls.")
    dump(HERE.parents[1]/"results/gen7b18_aligned_clock_profile.json",report)
    print({t:v["regular"]["median"]["iterations"] for t,v in stats.items()},compare,flush=True)


def sustained():
    cfg=SCENARIOS
    games=cfg["whole_replays"]
    jobs=[(gid,tier) for gid in games for tier in TIERS]
    random.Random(41943532).shuffle(jobs)
    by_tier={tier:[] for tier in TIERS}
    for gid,tier in jobs:
        f=fixture(gid)
        assert f["agent"]==cfg["agent_id"] and f["opponent"]=="Yizhi1026"
        rows=measure(f,0,tier,"source_flags")
        for r in rows:r.update(game=gid,tier=tier)
        by_tier[tier].extend(rows)
        print("whole replay",gid,tier,len(rows),flush=True)
    dump(OUT/"whole_replay_decisions.json",by_tier)
    report=dict(games=games,fixtures=cfg["game_ids"],submission=41943531,
        conditions="All stages run with real clocks scaled at a constant per-game ratio. The same official observations and last emitted commands are restored on every turn. Each tier retains its own tree and warm history.",
        stats={t:{"regular":describe([r for r in rs if r["turn"]>1]),"opening":describe([r for r in rs if r["turn"]==1])} for t,rs in by_tier.items()})
    dump(HERE.parents[1]/"results/gen7b18_aligned_clock_whole_replays.json",report)


def edge_capacity():
    # Single-variable diagnostic, restricted to the first turn and stored outside
    # the ladder sources. Compare both limits interleaved on the same six inputs.
    probe=(OUT/"timed_decision.cpp").read_text(encoding="utf8")
    expanded=one(probe,"ძ=Ⴙ*24","ძ=Ⴙ*40")
    source=OUT/"edge40.cpp"
    source.write_text(expanded,encoding="utf8",newline="\n")
    subprocess.run([GCC,"-std=gnu++17","-w","-DNDEBUG","-static-libgcc","-static-libstdc++",source,"-o",OUT/"edge40.exe"],
                   env=ENV,check=True)
    fixtures={gid:fixture(gid) for gid in SCENARIOS["game_ids"]}
    jobs=[(gid,tier,cc) for gid in fixtures for tier in TIERS for cc in ("source_flags","edge40")]
    random.Random(4353101).shuffle(jobs)
    rows=[]
    for gid,tier,cc in jobs:
        r=measure(fixtures[gid],1,tier,cc)
        rows.append(dict(game=gid,tier=tier,capacity_per_pool_node=24 if cc=="source_flags" else 40,
                         iterations=r["iterations"],nodes=r["nodes"],edges=r["edges"],edge_stops=r["edge_stops"],
                         node_stops=r["node_stops"],emulated_ms=r["emulated_output_ms"]))
    result={}
    for tier in TIERS:
        result[tier]={}
        for cap in [24,40]:
            g=[r for r in rows if r["tier"]==tier and r["capacity_per_pool_node"]==cap]
            result[tier][cap]=dict(n=len(g),iterations=median(r["iterations"] for r in g),
                                   ms=median(r["emulated_ms"] for r in g),
                                   edge_stops=sum(r["edge_stops"]>0 for r in g),node_stops=sum(r["node_stops"]>0 for r in g))
    report=dict(submission=41943531,pool_nodes=131072,extra_bytes_for_both_edge_arrays=2*(40-24)*131072*4,
                stats=result,rows=rows)
    dump(HERE.parents[1]/"results/gen7b18_aligned_clock_edge_capacity.json",report)
    print(result,flush=True)


if __name__=="__main__":
    if "--build" in sys.argv:build()
    elif "--whole" in sys.argv:sustained()
    elif "--edges" in sys.argv:edge_capacity()
    else:run()
