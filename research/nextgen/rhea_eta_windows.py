"""Replan through short windows on archived maps; replay the opponent's recorded commands."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from measure_rhea_eta import CONFIRM, FLAGS, ROOT, build, once, original_replay
from reactive_gate_forks import start, send, read

WINDOW=24

def window(referee, exe, env, log, anchor, *, length=WINDOW, count_all_pods=False):
    seat=next(a["index"] for a in log["agents"] if a.get("me"))
    tape=[[f["stdout"].splitlines()[:2] for f in log["frames"] if f.get("agent")==s and "stdout" in f] for s in range(2)]
    coords=next(k[4:].split() for k in log["game_options"].splitlines() if k.startswith("map="))
    with ExitStack() as stack:
        ref=start(stack,referee,env);bot=start(stack,exe,env)
        send(ref,"###Validate\n"+str(len(coords)//2)+"\n"+"".join(f"{x} {y}\n" for x,y in zip(coords[::2],coords[1::2])))
        for s in range(2):
            assert read(ref)==f"###Input {s}"
            setup=[read(ref),read(ref)]
            setup.extend(read(ref) for _ in range(int(setup[1])))
            if s==seat:send(bot,"\n".join(setup)+"\n")
        previous=None;passed=[0]*4;initial=None;first=[length+1]*2
        aggregate=sum if count_all_pods else max
        def observe(delta):
            now=[aggregate(passed[0:2]),aggregate(passed[2:4])]
            for s in range(2):
                if now[s]>initial[s]:first[s]=min(first[s],delta)
            return dict(own=first[seat],opponent=first[1-seat],own_gates=now[seat]-initial[seat],
                        opponent_gates=now[1-seat]-initial[1-seat])
        for turn in range(anchor+length+1):
            for s in range(2):
                header=read(ref)
                if header.startswith("###End"):
                    if initial is None or len(header.split())!=15:raise ValueError(header)
                    passed=list(map(int,header.split()[11:]))
                    return observe(turn-anchor)
                assert header==f"###Input {s}"
                states=[read(ref) for _ in range(4)]
                assert read(ref)==f"###Output {s} 2"
                if s==0:
                    nxt=[int(row.split()[-1]) for row in states]
                    if previous is not None:
                        passed=[n+(a!=b) for n,a,b in zip(passed,previous,nxt)]
                    previous=nxt
                    if turn==anchor:initial=[aggregate(passed[:2]),aggregate(passed[2:])]
                    if turn>anchor:
                        result=observe(turn-anchor)
                        if turn==anchor+length:return result
                recorded=[" ".join(row.split()[:3]) for row in tape[s][turn]]
                moves=recorded
                if s==seat:
                    send(bot,"\n".join(states)+"\n")
                    selected=[read(bot),read(bot)]
                    if turn>=anchor:
                        moves=selected
                        send(bot,"0\n")
                    else:
                        send(bot,"1\n"+"\n".join(row.replace("BOOST","-2").replace("SHIELD","-1") for row in recorded)+"\n")
                send(ref,"\n".join(moves)+"\n")

def run(args):
    cc=args.compiler.resolve()
    env={**os.environ,"PATH":str(cc.parent)+os.pathsep+os.environ["PATH"]}
    data=[]
    with TemporaryDirectory() as td:
        tmp=Path(td)
        for name in ("original","eta"):
            code=once(build(name=="eta"),"while(勤()<limit-.25)","while(trials<256)")
            code=once(code,"fflush(stdout);}}",'''fflush(stdout);int forced;if(scanf("%d",&forced)!=1)return 3;
                if(forced)for(auto& cmd:剉)if(scanf("%lf%lf%d",&cmd.卅,&cmd.卆,&cmd.匽)!=3)return 3;}}''')
            cpp=tmp/(name+".cpp");cpp.write_bytes(code.encode())
            subprocess.run([cc,*FLAGS,cpp,"-o",cpp.with_suffix(".exe")],check=True,env=env)
        for gid in CONFIRM:
            raw=json.loads(original_replay(ROOT/"bin/v105_research",gid).read_bytes());log=raw.get("log",raw)
            for anchor in (24,48):
                item=dict(game=gid,anchor=anchor)
                for name in ("original","eta"):
                    item[name]=window(args.referee.resolve(),tmp/(name+".exe"),env,log,anchor)
                data.append(item)
    diffs=[r["original"]["own"]-r["eta"]["own"] for r in data]
    totals=dict(earlier=sum(d>0 for d in diffs),later=sum(d<0 for d in diffs),same=diffs.count(0),saved=sum(diffs))
    args.output.write_text(json.dumps(dict(trials=256,horizon=WINDOW,windows=data,totals=totals),indent=2)+"\n","utf8",newline="\n")
    print(totals)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ("compiler","referee","output"):parser.add_argument(k,type=Path)
    run(parser.parse_args())
