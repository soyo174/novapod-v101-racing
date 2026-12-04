"""Compare frozen V110 search volumes and value scoring against AllanB's tape."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from build_v110_pace import build, once
from measure_rhea_eta import FLAGS, fixture
from rhea_eta_windows import WINDOW, window

GROUPS = {"12000": (12000,False), "24000": (24000,False), "pace": (24000,True)}
OPENING = 126000


def verify_visits(exe, env, ref, path, cap):
    record,turns = fixture(ref,path,32)
    tape = record.splitlines()
    packets = tape[:3]
    for i in range(3,len(tape),6):
        packets.extend(tape[i:i+4]+["1"]+tape[i+4:i+6])
    response = subprocess.run([exe],input=("\n".join(packets)+"\n").encode(),
                              env=env,capture_output=True,check=True,timeout=100)
    rows = []
    for raw in response.stderr.splitlines():
        if not raw.startswith(b"work "):
            continue
        _,t,count,ms = raw.split()
        rows.append([int(t),int(count),float(ms)])
    if len(rows)!=turns or len(response.stdout.splitlines())!=2*turns:
        raise ValueError("Incomplete turn trace")
    if rows[0][1]>OPENING or any(count>cap for _,count,_ in rows[1:]):
        raise ValueError(f"Exceeded fixed visit cap in {exe}")
    return rows


def run(args):
    cc, ref = args.compiler.resolve(), args.referee.resolve()
    env = {**os.environ,"PATH":str(cc.parent)+os.pathsep+os.environ["PATH"]}
    anchor_set = json.loads(args.anchors.read_bytes())
    anchors = [r for r in anchor_set["rows"] if r["anchor"] is not None]
    recorded = args.replays.resolve()
    hashes, traces = {}, {}
    with TemporaryDirectory() as td:
        programs = {}
        for name,(visits,pace) in GROUPS.items():
            hashes[name] = sha256(build(visits,OPENING,pace).encode()).hexdigest()
            code = build(visits,OPENING,pace,trace=True)
            code = once(code,"fflush(stdout);",'''fflush(stdout);
                int forced;if(scanf("%d",&forced)!=1)return 3;
                if(forced)for(auto& cmd:剉)if(scanf("%lf%lf%d",&cmd.卅,&cmd.卆,&cmd.匽)!=3)return 3;
                ''')
            cpp = Path(td)/(name+".cpp")
            cpp.write_bytes(code.encode())
            exe = programs[name] = cpp.with_suffix(".exe")
            subprocess.run([cc,*FLAGS,cpp,"-o",exe],env=env,check=True)
            traces[name] = verify_visits(exe,env,ref,recorded/"935221899.json",visits)
            print(name,"verified visit counts",traces[name][0][1],
                  min(r[1] for r in traces[name][1:]),max(r[1] for r in traces[name][1:]),flush=True)

        def compare(row):
            path = recorded/(str(row["game"])+".json")
            raw = json.loads(path.read_bytes())
            log = raw.get("log",raw)
            mine = next(a for a in log["agents"] if a.get("me"))
            rival = next(a for a in log["agents"] if not a.get("me"))
            if log["game_id"]!=row["game"] or mine["agent_id"]!=6967267 or rival["agent_id"]!=6836423:
                raise ValueError(f"Unexpected V110–AllanB recording {path}")
            result = {k:row[k] for k in ("game","seat","anchor","trigger","course")}
            for name,exe in programs.items():
                result[name] = window(ref,exe,env,log,row["anchor"])
            print(result["game"],result["anchor"],[result[k] for k in programs],flush=True)
            return result

        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            rows = list(pool.map(compare,anchors))
    report = dict(source_sha256=hashes,opening_visits=OPENING,regular_visits={k:v[0] for k,v in GROUPS.items()},
                  window=WINDOW,visit_trace_game=935221899,visit_traces=traces,rows=rows)
    args.output.write_text(json.dumps(report,indent=2)+"\n","utf8",newline="\n")


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("compiler","referee","replays","anchors","output"):
        p.add_argument(key,type=Path)
    p.add_argument("--jobs",type=int,default=3)
    run(p.parse_args())
