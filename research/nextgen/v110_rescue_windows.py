"""Fork archived AllanB losses 42 turns before the original team deadline."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from build_v110_pace import build as v110, once
from build_v110_rescue import build as rescue
from measure_rhea_eta import FLAGS, replay
from rhea_eta_windows import window
CHECKPOINT_LOSSES = (935221989,935222492,935222587,935222922)
HORIZON = 43


def run(args):
    cc, ref = args.compiler.resolve(),args.referee.resolve()
    env = {**os.environ,"PATH":str(cc.parent)+os.pathsep+os.environ["PATH"]}
    with TemporaryDirectory() as td:
        executables, sources = {}, {}
        for name, builder in (("v110",v110),("rescue",rescue)):
            code = builder(visits=12000,opening=126000)
            sources[name] = sha256(code.encode()).hexdigest()
            code = once(code,"fflush(stdout);",'''fflush(stdout);
                int forced;if(scanf("%d",&forced)!=1)return 3;
                if(forced)for(auto& cmd:剉)if(scanf("%lf%lf%d",&cmd.卅,&cmd.卆,&cmd.匽)!=3)return 3;''')
            cpp = Path(td)/(name+".cpp")
            exe = cpp.with_suffix(".exe")
            cpp.write_bytes(code.encode())
            subprocess.run([cc,*FLAGS,cpp,"-o",exe],env=env,check=True)
            executables[name] = exe

        def compare(game):
            path = args.archives/f"{game}.json"
            raw = json.loads(path.read_bytes())
            log = raw.get("log",raw)
            check = replay(ref,path)
            if not (check["same_winner"] and check["same_duration"] and check["local_ending"]=="checkpoint_timeout"):
                raise ValueError(f"Unexpected official outcome for {game}")
            anchor = min(check["online_turns"])-HORIZON
            row = dict(game=game,anchor=anchor)
            for name,exe in executables.items():
                row[name] = window(ref,exe,env,log,anchor,length=HORIZON,count_all_pods=True)
            print(row,flush=True)
            return row

        with ThreadPoolExecutor(max_workers=2) as pool:
            rows = list(pool.map(compare,CHECKPOINT_LOSSES))
    report = dict(trials=12000,horizon=HORIZON,fixed_work_sha256=sources,rows=rows)
    args.output.write_text(json.dumps(report,indent=2)+"\n","utf8",newline="\n")


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler","referee","archives","output"):
        p.add_argument(name,type=Path)
    run(p.parse_args())
