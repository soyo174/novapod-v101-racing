"""Run the frozen readout and unmodified control on identical development and reserve maps."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import random
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE.parent/'calibration'))
from suite import schedule, run_panel
from calibrate import write_json


def freeze(path,data):
    if path.exists() and json.loads(path.read_bytes())!=data:
        raise ValueError(f'Frozen panel changed at {path}')
    write_json(path,data)


def audit(path):
    with path.open(encoding='utf8') as f: rows=[json.loads(s) for s in f]
    if len({(r['seed'],r['seat']) for r in rows})!=len(rows):raise ValueError('Duplicate fixture')
    return {(r['seed'],r['seat']):r for r in rows}


def compare(candidate,control):
    if set(candidate)!=set(control):raise ValueError('Mismatched fixtures')
    paired=Counter()
    map_difference={}
    changed=[]
    for k,r in candidate.items():
        b=control[k]
        if r['end']!='referee' or b['end']!='referee':
            paired['excluded_local_failure']+=1
            continue
        if r['tier']!=b['tier'] or r['rate_permille'] != b['rate_permille']:
            raise ValueError('The contenders did not run at the same speed')
        paired['both_won' if r['won'] and b['won'] else 'candidate_only' if r['won'] else
               'control_only' if b['won'] else 'neither_won']+=1
        diff=int(bool(r['won']))-int(bool(b['won']))
        map_difference.setdefault(k[0],[]).append(diff)
        if diff:
            changed.append(dict(seed=k[0],seat=k[1],tier=r['tier'],
                                candidate_won=bool(r['won']),control_won=bool(b['won'])))
    by_arm={}
    for name,rows in [('candidate',candidate),('control',control)]:
        records=list(rows.values())
        by_arm[name]=dict(played=len(records),wins=sum(r['end']=='referee' and r['won'] for r in records),
            draws=sum(bool(r.get('draw')) for r in records),failures=sum(r['end']!='referee' for r in records),
            by_seat=[sum(bool(r['won']) and r['end']=='referee' for r in records if r['seat']==k) for k in (0,1)])
    full=[sum(results)/2 for results in map_difference.values() if len(results)==2]
    interval=None
    if full:
        rng=random.Random('readout-map-bootstrap-v1')
        estimates=sorted(100*sum(rng.choices(full,k=len(full)))/len(full) for _ in range(12000))
        interval=[round(estimates[300],2),round(estimates[-301],2)]
    return dict(**by_arm,paired=dict(paired),changed=changed,
                paired_map_bootstrap_95pp=interval)


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--referee',type=Path,default=ROOT/'bin/v51-study/referee.exe')
    p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--control',type=Path,default=ROOT/'bin/v51-study/calibration/v102.exe')
    p.add_argument('--opponent',type=Path,default=ROOT/'bin/v51-study/calibration/v51a.exe')
    p.add_argument('--plan-only',action='store_true')
    args=p.parse_args()
    out=args.out; out.mkdir(parents=True,exist_ok=True)
    tiers=json.loads((HERE.parent/'calibration/profiles/worker-tiers.json').read_bytes())
    dev=json.loads((ROOT/'bin/v51-study/mirror_dev/manifest.json').read_bytes())['seeds']
    reserve=random.Random('v51-readout-paired-reserve-v1').sample(range(1,2**31),8)
    labels=json.loads((ROOT/'data/calibration/labels.json').read_bytes())
    existing=json.loads((ROOT/'bin/v51-study/holdout-v102/manifest.json').read_bytes())['seeds']
    if set(reserve)&(set(dev)|set(existing)|{g['seed'] for g in labels}):
        raise ValueError('Reserve and development maps overlap')
    plans={name:schedule(tiers,x) for name,x in [('dev8',dev),('reserve8',reserve)]}
    for name,plan in plans.items():
        freeze(out/(name+'-plan.json'),plan)
    if args.plan_only:return
    reports={}
    for name,plan in plans.items():
        entries=[]
        for suffix,binary in [('',args.candidate),('-control',args.control)]:
            folder=out/(name+suffix)
            run_panel(plan,{'V102':binary,'V51a':args.opponent},args.referee,folder,15000,5000)
            entries.append(audit(folder/'matches.jsonl'))
        reports[name]=compare(*entries)
        write_json(out/'races.json',reports)
        print(name,json.dumps(reports[name]),flush=True)


if __name__=='__main__':main()
