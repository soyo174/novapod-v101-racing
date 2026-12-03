"""Fork the same referee states on reversed third-gate value pairs and their controls."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from bench_time_budget import fixture, replay
from build_candidate import once
from build_reply_risk import BASE, BASE_HASH


def probe_source():
    data = BASE.read_bytes()
    if hashlib.sha256(data).hexdigest() != BASE_HASH:
        raise ValueError("Unexpected production source")
    s = data.decode()
    s = once(s, "int main()沒", """
namespace 匪 {
void emitMove(int n,const char* family,int action,int visits,float prior,float mean,int runner,const M* m){
    printf("%d %s %d %d %.6f %.6f %d",n-1,family,action,visits,prior,mean,runner);
    for(int k=0;k<2;++k)printf(" %.0f %.0f %d",m[k].卅,m[k].卆,m[k].匽);
    puts("");
}
}
int main()沒""")
    s, _ = s.split("M m 椡,e 椡;", 1)
    return s + """
static int anchor=atoi(getenv("GATE_TURN"));int t=n-1;
if(t>=anchor-5){
    M m[2],e[2];樀(n,m,e);if(勤()<灺)匉(分,m,e,儛);
    if(t>=anchor&&(t-anchor)%4==0&&t<=anchor+8){
        int o[4];alignas(64) F f[剁];卻(分,0,f,o);
        Y order[4];for(int k=0;k<4;++k)order[k]=剜?剈->o[k]:o[k];
        emitMove(n,"chosen",-1,0,0,0,order[0],m);
        if(剜)for(int i=0;i<剈->k[0];++i){
            const A& a=剈->c[0][i];M cmd[2];
            劓(分,order,0,a.a,cmd);
            emitMove(n,"root",a.a,a.N,a.P,a.N?a.W/a.N:0,order[0],cmd);
        }
        Y masks[2][2][8];勖(分,order,masks);
        for(int i=0;i<7;++i)for(int j=0;j<7;++j)if(masks[0][0][i]&&masks[0][1][j]){
            M cmd[2];int a=劬(7,i,j);劓(分,order,0,a,cmd);
            emitMove(n,"native",a,0,0,0,order[0],cmd);
        }
    }
}
for(auto& cmd:剉)if(scanf("%lf%lf%d",&cmd.卅,&cmd.卆,&cmd.匽)!=3)return 3;
}}
"""


def commands(fields):
    cmd = fields.copy()
    for i in (2, 5):
        cmd[i] = {"-1": "SHIELD", "-2": "BOOST"}.get(cmd[i], cmd[i])
    return tuple(cmd)


def action_panel(stdout):
    turns = {}
    for line in stdout.splitlines():
        ts, family, action, visits, prior, mean, runner, *cmd = line.split()
        t = int(ts)
        if len(cmd) != 6:
            raise ValueError(line)
        candidates = turns.setdefault(t, {})
        key = commands(cmd)
        item = candidates.setdefault(key, {"labels": []})
        item["labels"].append(family)
        if family == "root":
            item.update(visits=int(visits), prior=float(prior), mean=float(mean), action=int(action))
        if family == "chosen":
            item["runner"] = int(runner)
    for candidates in turns.values():
        selected, meta = next((key, value) for key,value in candidates.items() if "chosen" in value["labels"])
        runner = meta["runner"]
        for k in (0, 1):
            for key in list(candidates):
                alt = key[:3]+selected[3:] if k==0 else selected[:3]+key[3:]
                labels = candidates.setdefault(alt, {"labels": []})["labels"]
                tag = "runner_only" if k==runner else "guard_only"
                if alt!=selected and tag not in labels:
                    labels.append(tag)
    return turns


def inspect_game(exe, env, referee, path, anchor, directory):
    data, count = fixture(referee, path, anchor+9)
    run = subprocess.run([exe], input=data, text=True, capture_output=True, check=True,
                         timeout=30, env=dict(env,GATE_TURN=str(anchor)))
    turns = action_panel(run.stdout)
    if set(turns) != {x for x in (anchor,anchor+4,anchor+8) if x < count}:
        raise ValueError(f"Incomplete decisions for {path}")
    items, lines = {}, []
    for t, candidates in turns.items():
        for i,(cmd,meta) in enumerate(candidates.items()):
            key = str(i)
            items[t,key] = {**meta,"cmd":" ".join(cmd)}
            lines.append(f"{t} {key} " + " ".join(cmd))
    sidecar = directory/"commands.txt"
    sidecar.write_text("\n".join(lines)+"\n",encoding="ascii")
    def report(t,key,h,ours,theirs,winner,own_gates,opp_gates):
        row=items.setdefault((t,key),{"labels":["recorded"]})
        row.update(h=h,our_next=ours,opp_next=theirs,winner=winner,our_gates=own_gates,opp_gates=opp_gates)
    proof=replay(referee,path,gate_joint_candidates=sidecar,observe_gate_joint=report)
    if not proof["same_winner"] or not proof["same_duration"] or any("h" not in v for v in items.values()):
        raise ValueError(f"Referee mismatch for {path}")
    return {str(t):[v for (u,_),v in items.items() if u==t] for t in turns}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("index",type=Path)
    p.add_argument("values",type=Path)
    p.add_argument("cache",type=Path)
    p.add_argument("referee",type=Path)
    p.add_argument("compiler",type=Path)
    p.add_argument("output",type=Path)
    args = p.parse_args()
    rows = {r["game_id"]:r for r in json.loads(args.index.read_bytes())["matches"]}
    with args.values.open() as f:
        pairs=[r for r in csv.DictReader(f) if r["gate"]=="3"]
    paths={}
    ids={int(r[k]) for r in pairs for k in ("win_game","loss_game")}
    for path in args.cache.rglob("*.json"):
        if path.stem.isdigit() and int(path.stem) in ids:
            raw=json.loads(path.read_bytes())
            if (raw.get("log") or raw).get("game_id")==int(path.stem):
                paths[int(path.stem)]=path
    env=os.environ.copy()
    for key in ("MPR_BUDGET","MPR_BUDGET1","MPR_WEIGHTS_FILE"):
        env.pop(key,None)
    env["PATH"]=str(args.compiler.parent)+os.pathsep+env["PATH"]
    with tempfile.TemporaryDirectory() as tmp, args.output.open("x",encoding="utf8") as out:
        tmp=Path(tmp)
        cpp=tmp/"probe.cpp"; exe=cpp.with_suffix(".exe")
        cpp.write_bytes(probe_source().encode())
        subprocess.run([args.compiler,"-std=c++17","-O3","-march=native","-fno-diagnostics-show-caret",
                        cpp,"-o",exe],check=True,env=env)
        for pair in pairs:
            for column in ("win_game","loss_game"):
                gid=int(pair[column]); r=rows[gid]
                anchor=min(r["gate_turns_us"][2],r["gate_turns_them"][2])
                results=inspect_game(exe,env,args.referee,paths[gid],anchor,tmp)
                out.write(json.dumps(dict(game=gid,original_outcome=r["outcome"],opponent=r["opponent"],
                                          reversed=float(pair["win_value"])<=float(pair["loss_value"]),
                                          seed=r["seed"],anchor=anchor,turns=results),separators=(",",":"))+"\n")
                out.flush()


if __name__=="__main__":
    main()
