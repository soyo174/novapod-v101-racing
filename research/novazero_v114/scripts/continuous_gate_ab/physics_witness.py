"""Reproduce the westward thrust and simultaneous collision findings locally."""
import itertools
import json
import math
import re
import subprocess
import sys

import clock_audit as ca
import physics_budget as pb
from v69_runtime import dump, HERE, GO as GO_TOOL, digest, referee_sources
from v69_panel import courses, checked_compile, DEST, REVISED, PACED


def run(exe, stdin):
    p=subprocess.run([exe],input=stdin.encode(),capture_output=True,env=ca.ENV,check=True)
    return [list(map(int,l.split())) for l in p.stdout.splitlines()]


def quoted_game():
    gid=938922672
    game=ca.load_game(gid)
    coords=list(map(int,next(x[4:] for x in game["game_options"].splitlines() if x.startswith("map=")).split()))
    sides=[[x["stdout"].splitlines()[:2] for x in game["frames"] if x.get("agent")==s and "stdout" in x] for s in (0,1)]
    moves=[[" ".join(l.split()[:3]) for side in f for l in side] for f in zip(*sides,strict=True)]
    _,stream=ca.state_history(dict(Moves=moves,Map=list(zip(coords[::2],coords[1::2],strict=True)),Seat=0))
    frames=[stream[i-4:i] for i,l in enumerate(stream) if l.startswith(b"###Output 0 ")]
    before=list(map(int,frames[234][1].split()))
    after=list(map(int,frames[235][1].split()))
    target=list(map(int,moves[234][1].split()))
    assert before==[14285,4375,20,-152,180,3] and target==[4285,4375,200] and after[2]==-153
    assert len(moves)==500 and ca.load_game(gid)["scores"]==[1.,2.] and any(l.startswith(b"###End 1 ") for l in stream)
    return dict(game=gid,pod_global_index=1,one_based_turn=235,seed=404090067,turns=len(moves),
                before=before,recorded_command=target,next_observation_from_replay=after)


def kernel_probe(name,src,mask):
    # Extract the exact acceleration expression from stp in each TU. The
    # collision test calls the real release's Game::advance directly.
    frag=re.search(r"if\( r\)(p\.Ω\+=[^;}]*,p\.β\+=[^;}]*;)\}B 丛",src)[1]
    code=src[:src.index("int main(){using namespace ヰ;")]+r"""
int main(){using namespace ヰ;using Ⴈ::cos;using Ⴈ::sin;int op;while(std::cin>>op){
 if(!op){double degrees;P p{};int r;std::cin>>degrees>>p.Ω>>p.β>>r;
  double n=degrees*Ⴊ; ACCEL
  printf("%d %d\n",(int)std::trunc(p.Ω*.85),(int)std::trunc(p.β*.85));continue;}
 int seat;std::cin>>seat; MASK
 G g{};g.n=2;g.Η=6;g.Ը[0]=15000;g.գ[0]=8000;g.Ը[1]=14000;g.գ[1]=7000;
 for(int id=0;id<4;id++){P&p=g.Β[id^(seat*2)];int shield;
  std::cin>>p.x>>p.y>>p.Ω>>p.β>>shield;p.Γ=1;p.ν=shield;}
 g.る();for(int id=0;id<4;id++){const P&p=g.Β[id^(seat*2)];
  printf("%d %d %d %d ",(int)p.x,(int)p.y,(int)p.Ω,(int)p.β);}puts("");
}}
""".replace("ACCEL",frag).replace("MASK",mask)
    pb.compile_probe(name,code)


GO = r"""package main
import ("fmt";"bufio";"os")
func main(){r:=bufio.NewReader(os.Stdin); for {var mode int;if _,e:=fmt.Fscan(r,&mode);e!=nil{return}
 if mode==2 {var seed int64;fmt.Fscan(r,&seed);for _,v:=range generateMap(seed,false){fmt.Printf("%.0f %.0f ",v.x,v.y)};fmt.Println();continue}
 g:=startRace(gameMap{point{15000,8000},point{14000,7000}})
 for id:=0;id<4;id++{p:=&g[id];var shield int;fmt.Fscan(r,&p.p.x,&p.p.y,&p.s.x,&p.s.y,&shield);if shield>0{p.shieldtimer=4}}
 g.nextTurn();for _,p:=range g{fmt.Printf("%.0f %.0f %.0f %.0f ",p.p.x,p.p.y,p.s.x,p.s.y)};fmt.Println()
}}
"""


def check():
    home=DEST/"probes"
    home.mkdir(exist_ok=True,parents=True)
    referee_sources(home)
    (home/"oracle.go").write_text(GO,encoding="utf8")
    checked_compile([GO_TOOL,"build","-trimpath","-o","oracle.exe","rules.go","bridge.go","oracle.go"],home)
    kernel_probe("physics_old",ca.expand(),"")
    kernel_probe("physics_new",ca.expand(DEST/"before_pack.cpp"),"seat7=seat*2;")
    # Reassign three physical bodies to different official pod IDs. Each case
    # has two simultaneous contacts at distance 800. Test shield mass too.
    cases=[]
    for order in itertools.permutations(range(3)):
        for y_axis,shield in itertools.product((False,True),(0,1)):
            pods=[(3000,4000,0,0,shield),(3800,4000,-200,0,0),(2200,4000,180,0,0),(11000,7000,0,0,0)]
            pods=[pods[i] for i in (*order,3)]
            if y_axis: pods=[(y,x,vy,vx,k) for x,y,vx,vy,k in pods]
            cases.append(" ".join(" ".join(map(str,p)) for p in pods))
    oracle=run(home/"oracle.exe","\n".join("1 "+p for p in cases))
    maps=courses()
    generated=run(home/"oracle.exe","\n".join("2 "+str(seed) for seed in maps))
    detected={}
    ladder=json.loads((HERE.parents[1]/"results/gen7b18_aligned_clock_ladder.json").read_bytes())
    for row in ladder["submissions"]["41943531"]["direct_games"]:
        f=ca.fixture(row["game"])
        a,b=[list(map(int,l.split())) for l in f["frames"][0][:2]]
        dist=(a[0]-b[0])**2+(a[1]-b[1])**2
        assert (dist>4000000)==bool(f["seat"])
        detected[row["game"]]=dict(seat=f["seat"],squared_grid_gap=dist)
    game=quoted_game()
    thrust="0 180 20 -152 200\n"
    compass=[(angle,vx,vy,r) for angle in (0,90,180,270) for vx,vy in ((20,20),(20,-152),(-60,-60)) for r in (100,200,650)]
    inputs="\n".join("0 "+" ".join(map(str,r)) for r in compass)
    # The platform libm doubles are also checked on the exact recorded command
    # above; allow no velocity difference in these directed compass fixtures.
    expected=[[math.trunc((vx+math.cos(a*math.pi/180)*r)*.85),
               math.trunc((vy+math.sin(a*math.pi/180)*r)*.85)] for a,vx,vy,r in compass]
    summary={}
    for label in ("old","new"):
        exe=home/("physics_"+label+".exe")
        got=run(exe,inputs)
        result=summary[label]=dict(quoted_next_velocity=run(exe,thrust)[0],
            compass_cases=len(compass),compass_mismatches=sum(x!=y for x,y in zip(got,expected,strict=True)),collision_cases_per_seat=len(cases))
        for seat in (0,1):
            actual=run(exe,"\n".join(f"1 {seat} "+p for p in cases))
            result["collision_mismatches_seat"+str(seat)]=sum(a!=b for a,b in zip(actual,oracle,strict=True))
    assert summary["old"]["quoted_next_velocity"][0]==-152 and summary["new"]["quoted_next_velocity"]==game["next_observation_from_replay"][2:4]
    assert summary["old"]["collision_mismatches_seat1"]>0
    assert all(summary["new"][k]==0 for k in ("compass_mismatches","collision_mismatches_seat0","collision_mismatches_seat1"))
    report=dict(recorded_game=game,per_version=summary,initial_seats=detected,
        seed_generated_matches=sum(maps[seed]==got for seed,got in zip(maps,generated,strict=True)),
        exact_archived_maps=len(maps),method="Absolute Go referee as an independent collision oracle, release acceleration expressions, and reconstruction from the quoted game's two recorded command streams. Both research candidates share these physics changes.")
    dump(HERE.parents[1]/"results/gen7b18_v69_physics_witness.json",report)
    print(summary,flush=True)


def cache_equivalence():
    home=DEST/"probes"
    revised=ca.expand(DEST/"before_pack.cpp")
    old=ca.expand()
    signature="__attribute__((noinline))F ズ("
    def rollout(s):
        a=s.index(signature)
        return s[a:s.index("void 丨()",a)]
    saved,full=rollout(revised),rollout(old)
    functions=(saved.replace(signature,"__attribute__((noinline))F memoRoll(")+
        full.replace(signature,"__attribute__((noinline))F fullRoll(")+r"""
F ズ(const G&root,const Լ&our,const Լ&opp){
 int i=&root==&х&&our.ы[0]<64?int(&opp-か)*64+our.ы[0]:-1;
 if(i>=0&&valid7[i])++hitChecks;
 if(&root!=&х)++secondaryChecks;
 F a=memoRoll(root,our,opp),b=fullRoll(root,our,opp);
 if(std::memcmp(&a,&b,sizeof a))std::abort();
 ++scoreChecks;return a;
}
""")
    checked=ca.one(revised,saved,functions)
    checked=ca.one(checked,"static int played7=-1;","static int scoreChecks,hitChecks,secondaryChecks;static int played7=-1;")
    checked=ca.one(checked,"int main(){using namespace ヰ;",
        'int main(){using namespace ヰ;std::atexit([](){fprintf(stderr,"CHECK %d %d %d\\n",scoreChecks,hitChecks,secondaryChecks);});')
    checked=ca.one(checked,"D ь(U t=ヲ ){return(ン()-t)*1e-6 ;}",
        "D ь(U t=ヲ){return(ン()-t)*4e-6;}")
    pb.compile_probe("cache_compare",checked)
    scores=hits=secondary=0
    fixtures=[ca.fixture(g) for g in ca.SCENARIOS["game_ids"]]
    for f in fixtures:
        data=b"\n".join([*f["head"],*(l for frame in f["frames"][:12] for l in frame)])+b"\n"
        res=subprocess.run([home/"cache_compare.exe"],input=data,capture_output=True,env=ca.ENV,check=True)
        assert len(res.stdout.splitlines())==24
        a,b,c=map(int,re.search(rb"CHECK (\d+) (\d+) (\d+)",res.stderr).groups())
        scores+=a;hits+=b;secondary+=c
    assert hits>500 and scores>1000
    raw={}
    for label,src in [("revised",REVISED),("paced",PACED)]:
        exe=home/(label+"_standalone.exe")
        checked_compile([ca.GCC,"-std=gnu++17","-w","-DNDEBUG","-static-libgcc","-static-libstdc++",src,"-o",exe],home)
        f=fixtures[0]
        data=b"\n".join([*f["head"],*(l for frame in f["frames"][:2] for l in frame)])+b"\n"
        live=subprocess.run([exe],input=data,capture_output=True,env=ca.ENV,check=True,timeout=6)
        assert len(live.stdout.splitlines())==4
        assert all(re.fullmatch(rb"-?\d+ -?\d+ (?:-?\d+|SHIELD|BOOST)",l) for l in live.stdout.splitlines())
        raw[label]={"sha256":digest(src),"utf16":len(src.read_bytes().decode("utf8").encode("utf-16-le"))//2,
                    "standalone_turns":2}
    dump(HERE.parents[1]/"results/gen7b18_v69_cache_equivalence.json",dict(replays=len(fixtures),turns_per_replay=12,
        scores_compared_bitwise=scores,cache_hits_compared=hits,alternative_hypothesis_rollouts=secondary,mismatches=0,
        standalone_packed_builds=raw))
    print("identical rollout scores",scores,"including cache hits",hits,flush=True)


if __name__=="__main__":
    cache_equivalence() if "--cache" in sys.argv else check()
