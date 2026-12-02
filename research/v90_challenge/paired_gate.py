"""Freeze identities, run exact paired fixtures under equal deadlines, and score race wins."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
import ctypes
from hashlib import sha256
import json
import multiprocessing
import os
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/"local"))
from arena import exclusive
from match import play

PANEL_SHA="d3b1eea8946dde1db71f9d6c36bc87d7d1a395987dd99524eac8fb3c82d795c6"
PANELS = {
    'initial': ('panel.json', PANEL_SHA),
    'guarded': ('panel_guarded.json', '2a0aa9c62221b76d386b22be7526bd6ba1d2d8e37dceef7086129870fff57d32'),
}
RACE_ENDS={"finish","turn_limit","checkpoint_timeout"}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def write(path,data):
    tmp=path.with_suffix(".tmp")
    tmp.write_bytes((json.dumps(data,indent=2)+"\n").encode())
    tmp.replace(path)


def windows_kernel():
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.GetCurrentProcess.restype=ctypes.c_void_p
    kernel.GetProcessAffinityMask.argtypes=[ctypes.c_void_p,ctypes.POINTER(ctypes.c_size_t),ctypes.POINTER(ctypes.c_size_t)]
    kernel.SetProcessAffinityMask.argtypes=[ctypes.c_void_p,ctypes.c_size_t]
    return kernel


def cores():
    if os.name=="nt":
        class Processor(ctypes.Structure):
            _fields_=[("mask",ctypes.c_size_t),("relationship",ctypes.c_int),("details",ctypes.c_ulonglong*2)]
        kernel=windows_kernel()
        count=ctypes.c_ulong()
        kernel.GetLogicalProcessorInformation(None,ctypes.byref(count))
        records=(Processor*(count.value//ctypes.sizeof(Processor)))()
        if not kernel.GetLogicalProcessorInformation(records,ctypes.byref(count)): raise ctypes.WinError()
        process_mask,system_mask=ctypes.c_size_t(),ctypes.c_size_t()
        if not kernel.GetProcessAffinityMask(kernel.GetCurrentProcess(),ctypes.byref(process_mask),ctypes.byref(system_mask)):
            raise ctypes.WinError()
        masks=[r.mask&process_mask.value for r in records if r.relationship==0 and r.mask&process_mask.value]
        return [[n for n in range(8*ctypes.sizeof(ctypes.c_size_t)) if mask&(1<<n)] for mask in masks]
    allowed=os.sched_getaffinity(0)
    groups={}
    for cpu in sorted(allowed):
        path=Path(f"/sys/devices/system/cpu/cpu{cpu}/topology")
        key=(path/"physical_package_id").read_text(),(path/"core_id").read_text()
        groups.setdefault(key,[]).append(cpu)
    return list(groups.values())


def bind_worker(queue):
    group=queue.get()
    if os.name=="nt":
        mask=sum(1<<n for n in group)
        kernel=windows_kernel()
        if not kernel.SetProcessAffinityMask(kernel.GetCurrentProcess(),ctypes.c_size_t(mask)): raise ctypes.WinError()
    else:
        os.sched_setaffinity(0,group)


def play_one(referee,candidate,opponent,replays,seed,seat):
    return play(referee,candidate,opponent,seed,seat,75,replay_dir=replays)


def score(rows,fixtures):
    tally=Counter()
    for r in rows:
        if r["end"]=="referee" and r.get("reason") in RACE_ENDS:
            outcome="draw" if r.get("draw") else "race_win" if r["won"] else "race_loss"
        else:
            offender=r.get("offending_seat")
            if offender is None and r.get("reason")=="invalid_action":
                offender=1-r["seat"] if r["won"] else r["seat"]
            outcome=("unclassified" if offender is None else
                     "candidate_fault" if offender==r["seat"] else "opponent_fault")
        tally[r["seat"],outcome]+=1
    by_seat=[{key:tally[s,key] for key in ("race_win","race_loss","draw","candidate_fault","opponent_fault","unclassified")}
             for s in (0,1)]
    wins=sum(s["race_win"] for s in by_seat)
    keys={(r["seed"],r["seat"]) for r in rows}
    complete=keys==set(fixtures) and len(keys)==len(rows)
    passed=(complete and len(fixtures)==200 and wins>=160 and min(s["race_win"] for s in by_seat)>=75
            and not any(s["candidate_fault"] or s["unclassified"] for s in by_seat))
    return dict(played=len(rows),planned=len(fixtures),race_wins=wins,by_seat=by_seat,
                complete=complete,passed=passed)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("source","candidate","target_source","opponent","referee","out","replays"):
        p.add_argument(arg,type=Path)
    p.add_argument("--phase",choices=["development","holdout","v100","v100_first50","weights_dev","weights_v100"],required=True)
    p.add_argument('--panel', choices=PANELS, default='guarded')
    p.add_argument("--start",type=int,default=0)
    p.add_argument("--count",type=int)
    p.add_argument("--seats",choices=["both","outer","inner"],default="both")
    p.add_argument("--jobs",type=int,default=4)
    p.add_argument("--pin-workers",action="store_true",help="Reproduce the isolated-core development trial")
    p.add_argument("--qualified", "--baseline",type=Path,help="V90 series used as the paired baseline")
    args=p.parse_args()
    inputs=[args.source,args.candidate,args.target_source,args.opponent,args.referee]
    source,candidate,target_source,opponent,referee=[path.resolve(strict=True) for path in inputs]
    filename,panel_sha=PANELS[args.panel]
    panel_path=HERE/filename
    if digest(panel_path)!=panel_sha: p.error("Seed panel changed")
    panel=json.loads(panel_path.read_bytes())
    if args.phase!='development' and args.panel=='initial': p.error('The original holdout has been retired')
    weights_trial=args.phase in ('weights_dev','weights_v100')
    if not weights_trial and 'candidate_source_sha256' in panel and digest(source)!=panel['candidate_source_sha256']:
        p.error('Candidate source differs from the one frozen for this panel')
    target_sha=panel["target_source_sha256"]
    facing_v100=args.phase in ('v100','v100_first50')
    if facing_v100 or weights_trial:
        target_sha=json.loads((HERE/"next_opponent.json").read_bytes())["source_sha256"]
    if digest(target_source)!=target_sha: p.error("Opponent source hash mismatch")
    units=len(source.read_text(encoding="utf-8").encode("utf-16-le"))//2
    if units>100000: p.error("Candidate exceeds the submission size limit")
    if weights_trial and (args.seats!='both' or args.pin_workers): p.error('Weight trials require paired seats and shared scheduling')
    if not weights_trial and args.phase!="development" and (args.start or args.count is not None or args.seats!="both" or args.pin_workers):
        p.error("Use the fixed maps for this comparison in both seats with shared CPU scheduling")
    schedule=panel["development" if args.phase in ("development",'weights_dev') else "holdout"]
    if args.phase=='v100_first50': schedule=schedule[:25]
    count=(25 if args.phase=='weights_v100' else len(schedule)-args.start) if args.count is None else args.count
    if args.start<0 or count<=0 or args.start+count>len(schedule): p.error("Invalid panel slice")
    seats={"both":[0,1],"inner":[0],"outer":[1]}[args.seats]
    fixtures=[(row["seed"],seat) for row in schedule[args.start:args.start+count] for seat in seats]
    if facing_v100:
        if not args.qualified: p.error("Supply the V90 baseline directory")
        prior=json.loads((args.qualified/"frozen.json").read_bytes())
        prior_rows=json.loads((args.qualified/'matches.json').read_bytes())
        expected={"candidate":digest(candidate),"source":digest(source),"referee":digest(referee),
                  "target_source":panel["target_source_sha256"]}
        if (prior["phase"]!="holdout" or prior["panel"]!=panel_sha or
            prior['fixtures'][:len(fixtures)]!=[list(f) for f in fixtures] or
            any(prior["files"].get(k)!=v for k,v in expected.items())):
            p.error('The paired baseline has different participants or fixtures')
        selected=set(fixtures)
        paired=[r for r in prior_rows if (r['seed'],r['seat']) in selected]
        baseline_score=score(paired,fixtures)
        if not baseline_score['complete']: p.error('Missing V90 results for some of these same starting slots')
        if args.phase=='v100' and not baseline_score['passed']: p.error('The complete V90 gate did not pass')
    groups=cores()
    if not 1<=args.jobs<=len(groups): p.error("Choose one worker per available physical core or fewer")
    assigned=groups[1:1+args.jobs] if len(groups)>args.jobs else groups
    config=dict(phase=args.phase,panel=panel_sha,files={k:digest(v) for k,v in zip(
        ("source","candidate","target_source","opponent","referee"),inputs)},
        referee_source=digest(ROOT/"local/referee/referee.go"),manager=digest(ROOT/"local/match.py"),
        gate_runner=digest(Path(__file__)),units=units,first_ms=1000,turn_ms=75,jobs=args.jobs,
        cores=assigned if args.pin_workers else "shared",
        fixtures=fixtures)
    if args.phase=='v100_first50':
        config['paired_v90_baseline']={'matches_sha256':digest(args.qualified/'matches.json'),
                                       'completed':len(prior_rows), 'same_fixtures':baseline_score}
    # JSON uses lists for tuples. Normalize before comparing a resumed frozen run.
    config=json.loads(json.dumps(config))
    out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
    replays=args.replays.resolve();replays.mkdir(parents=True,exist_ok=True)
    with exclusive(out/".gate.lock"):
        frozen=out/"frozen.json"; report=out/"matches.json"; result=out/"score.json"
        if frozen.exists():
            if json.loads(frozen.read_bytes())!=config: p.error("Frozen run identities or schedule differ")
        else:
            write(frozen,config)
        rows=json.loads(report.read_bytes()) if report.exists() else []
        done={(r["seed"],r["seat"]) for r in rows}
        if len(done)!=len(rows) or not done<=set(fixtures): p.error("Duplicate or invalid recorded fixture")
        write(result,score(rows,fixtures))
        pending=[f for f in fixtures if f not in done]
        if not pending: return
        queue=None
        if args.pin_workers:
            ctx=multiprocessing.get_context("spawn")
            queue=ctx.Queue()
            for group in assigned: queue.put(group)
            executor=ProcessPoolExecutor(args.jobs,mp_context=ctx,initializer=bind_worker,initargs=(queue,))
        else:
            executor=ThreadPoolExecutor(args.jobs)
        with executor as pool:
            jobs={pool.submit(play_one,referee,candidate,opponent,replays,*f):f for f in pending}
            for future in as_completed(jobs):
                row=future.result()
                if (row["seed"],row["seat"])!=jobs[future]: raise ValueError("Fixture identity mismatch")
                rows.append(row)
                write(report,rows)
                status=score(rows,fixtures);write(result,status)
                print(status["played"],"/",len(fixtures),"race wins",status["race_wins"],flush=True)
        if queue: queue.close()


if __name__=="__main__":
    main()
