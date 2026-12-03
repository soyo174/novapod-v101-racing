"""Archive the score on each frozen map, timeout ownership and source identities."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import random
import statistics


def load(path):
    return json.loads(path.read_bytes())


def save(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    draft=path.with_suffix('.tmp')
    draft.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n','utf8')
    draft.replace(path)


def summarize(source):
    manifest=load(source/'manifest.json')
    online=(source/'scores.json').exists()
    raw=(load(source/'scores.json') if online else
         [json.loads(x) for x in (source/'matches.jsonl').read_bytes().splitlines()])
    rows=[]
    plan=manifest.get('seeds') or [r['seed'] for r in manifest['plan']]
    seen=set()
    for row in raw:
        seat,seed=row['seat'],row['seed']
        if (seed,seat) in seen or seed not in plan or seat not in (0,1):
            raise ValueError('Duplicate or unexpected fixture')
        seen.add((seed,seat))
        if online:
            errors=row['program_timeouts']
            assert row['race_win']==(row['won'] and not errors)
            out=dict(seed=seed,seat=seat,race_win=row['race_win'],official_game=row['game'],
                     scores=row['scores'],end='timeout' if errors else 'referee',
                     map_sha256=sha256(row['map'].encode()).hexdigest(),offending_seats=errors)
        else:
            errors=row.get('offending_seats',[])
            if not errors and 'offending_seat' in row:
                errors=[row['offending_seat']]
            out=dict(seed=seed,seat=seat,race_win=bool(row['won'] and row['end']=='referee'),
                     end=row['end'],reason=row.get('reason'),turns=row.get('turns'),offending_seats=errors)
            for key in ('state_sha256','tier','rate_permille','first_ms','max_turn_ms','wall_ms','final_passes'):
                if key in row: out[key]=row[key]
        rows.append(out)
    rows.sort(key=lambda r:(plan.index(r['seed']),r['seat']))
    by_map=defaultdict(list)
    for r in rows: by_map[r['seed']].append(r['race_win'])
    pairs=[sum(m) for m in by_map.values() if len(m)==2]
    result=dict(planned_games=2*len(plan),games=len(rows),genuine_wins=sum(r['race_win'] for r in rows),
                by_seat=[dict(games=sum(r['seat']==s for r in rows),
                              wins=sum(r['seat']==s and r['race_win'] for r in rows)) for s in (0,1)],
                own_timeouts=sum(r['seat'] in r['offending_seats'] for r in rows),
                opponent_timeouts=sum(1-r['seat'] in r['offending_seats'] for r in rows),
                complete_pairs=len(pairs),map_wins_histogram=dict(Counter(pairs)))
    measured=[r for r in rows if 'max_turn_ms' in r and r['end']=='referee']
    if measured:
        times=sorted(r['max_turn_ms'][r['seat']] for r in measured)
        result['local_game_maxima_ms']=dict(games=len(times),median=round(statistics.median(times),2),
            p95=round(times[int(.95*(len(times)-1))],2),worst=round(times[-1],2))
    if pairs and len(pairs)==len(plan):
        rng=random.Random(20261202)
        fractions=sorted(sum(rng.choices(pairs,k=len(pairs)))/(2*len(pairs)) for _ in range(20000))
        result['paired_map_bootstrap_95']=[round(fractions[499],4),round(fractions[19500],4)]
    return dict(score=result,manifest=manifest,matches=rows)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory',type=Path)
    p.add_argument('output',type=Path)
    args=p.parse_args()
    data=summarize(args.directory)
    save(args.output,data)
    print(json.dumps(data['score']))
