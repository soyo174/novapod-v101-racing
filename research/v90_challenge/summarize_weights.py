"""Report paired, whole-match effects of changing weights, inference implementation, and value gain."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from paired_gate import HERE, digest, score, write
from verify_series import paired_interval, win
from weight_study import ARMS


def summarize(directory):
    study=json.loads((directory/'study.json').read_bytes());fixtures=[tuple(f) for f in study['fixtures']]
    families={r['seed']:r['family'] for r in json.loads((HERE/'panel_guarded.json').read_bytes())['holdout']}
    scores={}; records={}; data={}; common=set(fixtures)
    for name in ARMS:
        arm=directory/name;meta=json.loads((arm/'frozen.json').read_bytes());audit=json.loads((arm/'audit.json').read_bytes())
        rows=json.loads((arm/'matches.json').read_bytes()); outcome=score(rows,fixtures)
        if (not outcome['complete'] or meta['fixtures']!=study['fixtures'] or meta['files']!=study['arms'][name] or
                outcome!=audit['games'] or digest(arm/'replays.zip')!=audit['replay_zip_sha256']):
            raise ValueError(f'Identity or audit mismatch in {arm}')
        records[name]={(r['seed'],r['seat']):r for r in rows};scores[name]={k:win(r) for k,r in records[name].items()}
        common.intersection_update(k for k,r in records[name].items() if r['end']=='referee' and r.get('reason') in ('finish','checkpoint_timeout','turn_limit'))
        counts=Counter()
        for r in rows:
            if r['end']!='referee': counts['first_turn' if r['turns']<=1 else 'later_turn']+=1
        data[name]=dict(result=outcome, endings=audit['endings'], faults_by_timing=dict(counts),
                        replays_verified=audit['four_pod_replays_verified'], race_turns=audit['race_turns_verified'])
    for name in ARMS: data[name]['wins_on_common_fault_free_fixtures']=sum(scores[name][f] for f in common)
    differences={}
    for old,new in [('v90_control','direct'),('direct','native'),('native','gain125'),('v90_control','native'),('v90_control','gain125')]:
        counts=Counter((scores[old][k],scores[new][k]) for k in fixtures)
        by_family=defaultdict(list)
        for seed,seat in fixtures:
            if seat==0: by_family[families[seed]].append(sum(scores[new][seed,s]-scores[old][seed,s] for s in (0,1)))
        differences[f'{new}_minus_{old}']=dict(gained=counts[0,1],lost=counts[1,0],win_delta=counts[0,1]-counts[1,0],
                win_rate_delta=(counts[0,1]-counts[1,0])/len(fixtures), map_paired_stratified_95=paired_interval(by_family))
    return dict(maps=len(fixtures)//2,fixtures_per_arm=len(fixtures),same_fault_free_fixtures=len(common),
                arms=data,paired_differences=differences)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('directory',type=Path);args=p.parse_args()
    result=summarize(args.directory);write(args.directory/'comparison.json',result);print(json.dumps(result,indent=2))
