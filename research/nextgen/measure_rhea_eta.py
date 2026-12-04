"""Equal-work paired replay of frozen RHEA and its checkpoint ETA scoring variant."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from build_rhea import build, once
from measure_rhea import FLAGS, ROOT, GAMES, fixture, instrument, original_replay
from bench_time_budget import replay

# First available pair for each of the same opponents on a different map from both prior panels.
CONFIRM=(934006458,934006459,934017439,934017440,934011087,934011088,934004157,934004158)

def run(args):
    cc=args.compiler.resolve()
    ref=args.referee.resolve()
    env={**os.environ,"PATH":str(cc.parent)+os.pathsep+os.environ["PATH"]}
    sources={"original":build(),"eta":build(True)}
    report={"sha256":{k:sha256(v.encode()).hexdigest() for k,v in sources.items()},"runs":{}}
    if report["sha256"]["original"]!="0ac15d72c82be8813801d017285841d987001d3ae3f224e87eb3ab76a083d08f":
        raise ValueError("Original RHEA changed")
    with TemporaryDirectory() as td:
        tmp=Path(td)
        for name,code in sources.items():
            code=once(instrument(code,True),"while(勤()<limit-.25)","while(trials<atoi(getenv(\"RHEA_TRIALS\")))")
            cpp=tmp/(name+".cpp")
            cpp.write_bytes(code.encode())
            subprocess.run([cc,*FLAGS,cpp,"-o",cpp.with_suffix(".exe")],env=env,check=True)
        for trials in (256,1024):
            panels={}
            for label,ids in (("previous",GAMES),("confirmation",CONFIRM)):
                games={};total=Counter()
                for gid in ids:
                    path=original_replay(ROOT/"bin/v105_research",gid)
                    feed,n=fixture(ref,path,64)
                    action_file=tmp/"actions.txt"
                    inputs=[]; decisions={}
                    for name in sources:
                        proc=subprocess.run([tmp/(name+".exe")],input=feed.encode(),env={**env,"RHEA_TRIALS":str(trials)},
                                            check=True,capture_output=True,timeout=120)
                        lines=proc.stdout.decode("ascii").splitlines()
                        work=[int(s.split()[1]) for s in proc.stderr.splitlines()]
                        if len(lines)!=2*n or work!=[trials]*n:raise ValueError("Incomplete fixed-work run")
                        decisions[name]=[" ".join(lines[2*t:2*t+2]) for t in range(n)]
                        inputs.extend(f"{t} {name} {decisions[name][t]}" for t in range(1,n))
                    action_file.write_text("\n".join(inputs)+"\n","ascii")
                    outcomes={}
                    def visit(t,name,h,ours,theirs,*rest):
                        outcomes[t,name]=(ours,theirs,h)
                    status=replay(ref,path,gate_joint_candidates=action_file,observe_gate_joint=visit)
                    if not(status["same_duration"] and status["same_winner"]):raise ValueError("Referee mismatch")
                    stats=Counter()
                    for t in range(1,n):
                        old,opp,h=outcomes[t,"original"]
                        new,newopp,_=outcomes[t,"eta"]
                        actual=outcomes[t,"actual"][0]
                        stats["turns"]+=1
                        stats["different_commands"]+=decisions["original"][t]!=decisions["eta"][t]
                        stats["earlier" if new<old else "later" if new>old else "same"]+=1
                        stats["saved_capped_turns"]+=old-new
                        stats["both_unreached"]+=new>h and old>h
                        stats["original_capped_turns"]+=old
                        stats["eta_capped_turns"]+=new
                        stats["original_vs_recorded_saved"]+=actual-old
                        stats["eta_vs_recorded_saved"]+=actual-new
                        diff=(newopp-new)-(opp-old)
                        stats["margin_better" if diff>0 else "margin_worse" if diff<0 else "margin_equal"]+=1
                    games[gid]=dict(stats);total.update(stats)
                panels[label]=dict(games=games,total=dict(total))
                print(trials,label,dict(total),flush=True)
            report["runs"][trials]=panels
    args.output.write_text(json.dumps(report,indent=2)+"\n","utf8",newline="\n")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("compiler","referee","output"):p.add_argument(name,type=Path)
    run(p.parse_args())
