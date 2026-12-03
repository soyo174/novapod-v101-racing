"""Check tape-selected joint moves with two reactive players and the independent referee."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import tempfile

from build_reply_risk import BASE


def dominates(x,b):
    if x["winner"] != b["winner"]:
        return x["winner"] == 0 or (b["winner"] == 1 and x["winner"] != 1)
    gains = [x["our_gates"]-b["our_gates"], b["opp_gates"]-x["opp_gates"],
             b["our_next"]-x["our_next"], x["opp_next"]-b["opp_next"]]
    return min(gains)>=0 and (max(gains[:2])>0 or max(gains[2:])>=2)


def select(forks):
    for g in forks:
        if not g["reversed"]:
            continue
        for turn, actions in sorted(g["turns"].items(), key=lambda pair:int(pair[0])):
            chosen = next(a for a in actions if "chosen" in a["labels"])
            better = [a for a in actions if "root" in a["labels"] and dominates(a,chosen)]
            if better:
                witness = max(better,key=lambda a:(a["winner"]==0, a["our_gates"]-a["opp_gates"],
                              a["opp_next"]-a["our_next"],a["visits"]))
                yield g, int(turn), chosen, witness
                break


def botsource(iterations):
    head,_ = BASE.read_text(encoding="utf8").split("M m 椡,e 椡;",1)
    return head + """
int forced;if(scanf("%d",&forced)!=1)return 3;
if(forced){
    for(auto& cmd:剉)if(scanf("%lf%lf%d",&cmd.卅,&cmd.卆,&cmd.匽)!=3)return 3;
}else{
    剜=1;到=0;*剈={};剈->g=分;剈->n=1;剈->勌=-1;劲(*剈,0);
    for(int j=0;j<ITERATIONS;++j)if(!勐())break;
    灺=1e9;int opponent=0;int ours=劕(opponent);M m[2];
    劓(分,剈->o,0,剈->c[0][ours].a,m);
    for(int k=0;k<2;++k){
        剉[k]=m[k];printf("%.0f %.0f ",m[k].卅,m[k].卆);
        if(m[k].匽==剘)puts("SHIELD");else if(m[k].匽==剔)puts("BOOST");else printf("%d\\n",m[k].匽);
    }
    fflush(stdout);
}
}}
""".replace("ITERATIONS",str(iterations))


def start(stack, path, env):
    p = subprocess.Popen([str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         env=env, stderr=subprocess.DEVNULL)
    def close():
        if p.poll() is None:
            p.kill()
        p.wait();p.stdin.close();p.stdout.close()
    stack.callback(close)
    return p


def send(p, s):
    p.stdin.write(s.encode("ascii"));p.stdin.flush()


def read(p):
    line=p.stdout.readline()
    if not line: raise RuntimeError(f"{p.args} closed its output early")
    return line.decode("ascii").strip()


def fork(referee, bot, env, game, t, action):
    seat=next(a["index"] for a in game["agents"] if a.get("me"))
    tape=[[f["stdout"].splitlines()[:2] for f in game["frames"]
           if f.get("agent")==s and "stdout" in f] for s in (0,1)]
    coords=next(x[4:].split() for x in game["game_options"].splitlines() if x.startswith("map="))
    pair=action.split()
    moves=[" ".join(pair[:3])," ".join(pair[3:])]
    with ExitStack() as stack:
        ref=start(stack,referee,env)
        players=[start(stack,bot,env) for _ in (0,1)]
        maptext=str(len(coords)//2)+"\n"+"".join(f"{a} {b}\n" for a,b in zip(coords[::2],coords[1::2]))
        send(ref,"###Validate\n"+maptext)
        for s in (0,1):
            assert read(ref)==f"###Input {s}"
            setup=[read(ref),read(ref)]
            setup += [read(ref) for _ in range(int(setup[1]))]
            send(players[s],"\n".join(setup)+"\n")
        passed=[0]*4; next_cp=None; initial=None; first=[None,None]; result={}
        for turn in range(t+33):
            for s in (0,1):
                header=read(ref)
                if header.startswith("###End"):
                    h=header.split()
                    if turn<=t: raise ValueError("Game ended before the fork")
                    if len(h)==15: passed=list(map(int,h[11:]))
                    end=int(h[1])
                    wins=0 if end==seat else 1 if end==1-seat else 2
                    for window in (16,32):
                        if str(window) not in result:
                            totals=[max(passed[2*j:2*j+2])-initial[j] for j in (0,1)]
                            result[str(window)]=[totals[seat],totals[1-seat],wins]
                    return result
                assert header==f"###Input {s}"
                states=[read(ref) for _ in range(4)]
                assert read(ref)==f"###Output {s} 2"
                if s==0:
                    targets=[int(line.split()[-1]) for line in states]
                    if next_cp is not None:
                        passed=[p+int(a!=b) for p,a,b in zip(passed,targets,next_cp)]
                    next_cp=targets
                    totals=[max(passed[2*j:2*j+2]) for j in (0,1)]
                    if turn==t: initial=totals.copy()
                    if turn>t:
                        for j in (0,1):
                            if totals[j]>initial[j] and first[j] is None: first[j]=turn-t
                        if turn-t in (16,32):
                            result[str(turn-t)]=[totals[seat]-initial[seat],totals[1-seat]-initial[1-seat],-1]
                        if turn==t+32: return result
                message="\n".join(states)+"\n"
                if turn<=t:
                    raw=moves if turn==t and s==seat else tape[s][turn]
                    pair=[" ".join(line.split()[:3]) for line in raw]
                    nums=[line.replace("SHIELD","-1").replace("BOOST","-2") for line in pair]
                    send(players[s],message+"1\n"+"\n".join(nums)+"\n")
                else:
                    send(players[s],message+"0\n")
                    pair=[read(players[s]),read(players[s])]
                send(ref,"\n".join(pair)+"\n")
    raise ValueError("Incomplete continuation")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("forks","cache","referee","compiler","output"):
        p.add_argument(name,type=Path)
    p.add_argument("--iterations",type=int,default=768)
    args=p.parse_args()
    if args.iterations<1:p.error("iterations must be positive")
    with args.forks.open() as f: cases=list(select(json.loads(line) for line in f))
    ids={g["game"] for g,*_ in cases}; logs={}
    for f in args.cache.rglob("*.json"):
        if f.stem.isdigit() and int(f.stem) in ids:
            d=json.loads(f.read_bytes());g=d.get("log",d)
            if g and g["game_id"]==int(f.stem):logs[g["game_id"]]=g
    env=os.environ.copy()
    env["PATH"]=str(args.compiler.parent)+os.pathsep+env["PATH"]
    with tempfile.TemporaryDirectory() as tmp,args.output.open("x",encoding="utf8") as out:
        cpp=Path(tmp)/"fixed.cpp";exe=cpp.with_suffix(".exe")
        cpp.write_bytes(botsource(args.iterations).encode())
        subprocess.run([args.compiler,"-std=c++17","-O3","-march=native","-fno-diagnostics-show-caret",
                        cpp,"-o",exe],check=True,env=env)
        for game,turn,chosen,alt in cases:
            outcomes = {label:fork(args.referee,exe,env,logs[game["game"]],turn,a["cmd"])
                        for label,a in (("selected",chosen),("witness",alt))}
            record=dict(game=game["game"],seed=game["seed"],opponent=game["opponent"],
                        original_outcome=game["original_outcome"],turn=turn,iterations=args.iterations,
                        chosen=chosen,alternative=alt,outcomes=outcomes)
            out.write(json.dumps(record,separators=(",",":"))+"\n");out.flush()


if __name__=="__main__":
    main()
