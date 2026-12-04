"""Compare blocker forecasts and closing contacts on original ladder observations."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import hypot
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from measure_rhea_eta import FLAGS, build, fixture, once, replay
from rhea_replies import steer

PROBE = """
    advice(分,rootPolicy);
    printf("%d %d ",rootPolicy.o[0],rootPolicy.o[3]);
    M normal[4],alternate[4];
    劓(分,rootPolicy.o,1,rootPolicy.c[1][0].a,normal+2);
    int second=rootPolicy.k[1]>1;
    劓(分,rootPolicy.o,1,rootPolicy.c[1][second].a,alternate+2);
    M geometry[4]{},intercept[4]{};
    for(int i=2;i<4;++i) geometry[i]=intercept[i]=alternate[i];
    geometryReply(分,rootPolicy,geometry);
    blockingReply(分,rootPolicy,intercept);
    const M* forecasts[]={normal,alternate,geometry,intercept};
    for(auto pair : forecasts) for(int i=2;i<4;++i)
        printf("%.0f %.0f %d ",pair[i].卅,pair[i].卆,pair[i].匽);
    puts("");
    for(auto& cmd:剉)if(scanf("%lf%lf%d",&cmd.卅,&cmd.卆,&cmd.匽)!=3)return 3;
}}
"""


def command(line):
    x,y,p = line.split()[:3]
    return int(x), int(y), int({"SHIELD":"-1", "BOOST":"-2"}.get(p,p))


def match(pod, a, b):
    return (a[2]==b[2] or min(a[2],b[2])>=0 and abs(a[2]-b[2])<=10) and abs(steer(pod,a)-steer(pod,b))<=2.


def audit(path, referee, exe, env):
    raw = json.loads(path.read_bytes())
    log = raw.get("log",raw)
    mine = next(a for a in log["agents"] if a.get("me"))
    enemy = next(a for a in log["agents"] if not a.get("me"))
    seat = mine["index"]
    truth = [tuple(map(command,f["stdout"].splitlines()[:2])) for f in log["frames"]
             if f.get("agent")==1-seat and "stdout" in f]
    coords = next(s[4:].split() for s in log["game_options"].splitlines() if s.startswith("map="))
    course = list(zip(map(int,coords[::2]),map(int,coords[1::2])))
    contacts = defaultdict(list)

    def contact(t, a, b, *motion):
        contacts[t].append((a,b,motion))

    check = replay(referee,path,observe_contact=contact)
    row = dict(game=log["game_id"],opponent=enemy["name"],enemy=enemy["agent_id"],
               seat=seat,archive_sha256=sha256(path.read_bytes()).hexdigest(),
               course=sha256(" ".join(coords).encode()).hexdigest(),ending=check["local_ending"])
    if not (check["same_duration"] and check["same_winner"]):
        return dict(row,replay_mismatch=check)
    tape,n = fixture(referee,path,500)
    predicted = subprocess.run([exe],input=tape.encode(),stdout=subprocess.PIPE,
                               env=env,check=True,timeout=30).stdout.splitlines()
    if len(predicted)!=n:
        raise ValueError(f"Incomplete forecast at {path}")
    lines = tape.splitlines()
    counts = Counter()
    examples = []
    for t in range(1,n):
        pods = [tuple(map(int,line.split())) for line in lines[3+6*t:7+6*t]]
        runner, defender, *moves = map(int,predicted[t].split())
        if len(moves)!=24 or runner not in (0,1) or defender not in (2,3):
            raise ValueError(f"Invalid forecast at {path} turn {t}")
        our_id, their_id = runner+2*seat, defender-2*seat
        gate = course[pods[runner][-1]]
        opposing_contact = []
        for a,b,m in contacts[t]:
            if {a,b}!={our_id,their_id}:
                continue
            j = int(b==our_id)*2
            dx,dy = gate[0]-m[j],gate[1]-m[j+1]
            change = ((m[8+j]-m[4+j])*dx+(m[9+j]-m[5+j])*dy)/max(1.,hypot(dx,dy))
            opposing_contact.append(change)
        counts["turns"] += 1
        if opposing_contact:
            counts["contact_turns"] += 1
            change = sum(opposing_contact)
            if change < -100:
                counts["slowed_by_contact"] += 1
                examples.append([t,round(change,1)])
            if change > 100:
                counts["sped_up_by_contact"] += 1
        actions = [moves[j+3*(defender-2):j+3*(defender-1)] for j in range(0,24,6)]
        ok = [match(pods[defender],act,truth[t][defender-2]) for act in actions]
        prior = ok[0] or ok[1]
        counts["prior_hits"] += prior
        for name, j in (("geometry",2),("intercept",3)):
            changed = not match(pods[defender],actions[1],actions[j])
            counts[name+"_changed"] += changed
            counts[name+"_hits"] += ok[0] or ok[j]
            counts[name+"_added_hits"] += not prior and ok[j]
            counts[name+"_lost_hits"] += prior and not (ok[0] or ok[j])
            counts[name+"_changed_in_contact"] += changed and bool(opposing_contact)
    return dict(row,counts=dict(counts),slowing_contacts=examples)


def run(args):
    cc, ref = args.compiler.resolve(), args.referee.resolve()
    env = {**os.environ,"PATH":str(cc.parent)+os.pathsep+os.environ["PATH"]}
    source = build(True,"intercept")
    geometry = Path(__file__).with_name("rhea_blocking.cpp").read_text("utf8")
    source = once(source,"float score(const Plan& plan) {",
                  geometry.replace("void blockingReply","void geometryReply")+"\nfloat score(const Plan& plan) {")
    source = source.split("M m[2];decide(n,m);",1)[0]+PROBE
    with TemporaryDirectory() as td:
        cpp, exe = Path(td)/"probe.cpp", Path(td)/"probe.exe"
        cpp.write_bytes(source.encode())
        subprocess.run([cc,*FLAGS,cpp,"-o",exe],env=env,check=True)
        rows = [audit(p,ref,exe,env) for p in args.games]
    totals = defaultdict(Counter)
    for row in rows:
        if "counts" in row:
            totals[row["opponent"]].update(row["counts"])
    args.output.write_text(json.dumps(dict(games=rows,totals=totals),indent=2)+"\n","utf8",newline="\n")
    for name, counts in totals.items():
        print(name,dict(counts))


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("compiler","referee","output"):
        p.add_argument(key,type=Path)
    p.add_argument("games",type=Path,nargs="+")
    run(p.parse_args())
