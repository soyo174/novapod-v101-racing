"""Recompute all three Pulse panels and compare the official games seat for seat."""
from pathlib import Path
from collections import Counter
import json
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from platform_series import result


def read(path):
    return json.loads(path.read_bytes())


def local(directories,expected_maps):
    rows=[]
    seen=set()
    for path in directories:
        manifest=read(path/'manifest.json')
        group=[json.loads(line) for line in (path/'matches.jsonl').read_text('utf8').splitlines()]
        fixtures={(seed,seat) for seed in manifest['seeds'] for seat in (0,1)}
        actual={(r['seed'],r['seat']) for r in group}
        if actual!=fixtures or len(group)!=len(actual) or seen&actual:
            raise ValueError('Incomplete or duplicate local fixture')
        seen.update(actual)
        rows.extend(group)
    if len(rows)!=2*expected_maps:
        raise ValueError('Unexpected local panel size')
    wins=[r for r in rows if r['end']=='referee' and r['won']]
    return dict(games=len(rows),race_wins=len(wins),wins_by_seat=[sum(r['seat']==s for r in wins) for s in (0,1)],
                referee_losses=sum(r['end']=='referee' and not r['won'] for r in rows),
                candidate_program_timeouts=sum(r['end']=='timeout' and r['offending_seat']==r['seat'] for r in rows),
                opponent_program_timeouts=sum(r['end']=='timeout' and r['offending_seat']!=r['seat'] for r in rows))


def run(base, games=24):
    dev=local([base/'continuous/pilot',base/'continuous/pilot-suffix'],8)
    screen=local([base/'continuous/screen-v2'],12)
    original=base/'online-duel'
    challenger=base/'online-pulse'
    seeds=read(challenger/'manifest.json')['seeds']
    if seeds!=read(original/'manifest.json')['seeds'] or len(set(seeds))!=12:
        raise ValueError('Official seeds differ')
    source_scores=read(challenger/'scores.json')
    if not 1<=games<=24 or len(source_scores)!=games:
        raise ValueError('Official results differ from the requested prefix')
    counts=Counter()
    by_seat=[0,0]
    differences=[]
    for i,seed in enumerate(seeds):
        for seat in (0,1):
            if 2*i+seat>=games:
                continue
            current=result(read(challenger/f'{seed}-{seat}.json'),seat,seed,'Pulse')
            prior=result(read(original/f'{seed}-{seat}.json'),seat,seed,'V102')
            if current not in source_scores or current['map']!=prior['map']:
                raise ValueError('Official fixture or score differs')
            won=current['race_win']
            counts['race_wins']+=won
            counts['baseline_race_wins']+=prior['race_win']
            by_seat[seat]+=won
            counts['candidate_program_timeouts']+=seat in current['program_timeouts']
            counts['opponent_program_timeouts']+=(1-seat) in current['program_timeouts']
            if won!=prior['race_win']:
                differences.append(dict(seed=seed,seat=seat,pulse_won=won,pulse_game=current['game'],v102_game=prior['game']))
    parity=read(base/'continuous/dual-parity.json')
    if len(parity)!=4 or len({(r['seat'],r['role']) for r in parity})!=4 or min(r['commands'] for r in parity)<240:
        raise ValueError('Incomplete dual-controller equivalence audit')
    return dict(local_development=dev,local_second_panel=screen,official=dict(games=games,planned=24,**counts,
                wins_by_seat=by_seat,same_map_differences=differences),parity_commands=sum(r['commands'] for r in parity))


if __name__=='__main__':
    base=HERE.parents[2]/'bin/v51-study'
    score=run(base,int(sys.argv[1]) if len(sys.argv)>1 else 24)
    (base/'continuous/results.json').write_text(json.dumps(score,indent=2)+'\n','utf8')
    print(json.dumps(score))
