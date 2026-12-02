"""Compare the same candidate against V90 and V100 on strictly matched two-seat maps."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from paired_gate import HERE, PANELS, digest, score, write
from verify_series import paired_interval, win


def load(directory):
    meta = json.loads((directory / 'frozen.json').read_bytes())
    rows = json.loads((directory / 'matches.json').read_bytes())
    audit = json.loads((directory / 'audit.json').read_bytes())
    fixtures = [tuple(f) for f in meta['fixtures']]
    summary = score(rows, fixtures)
    if summary != audit['games']:
        raise ValueError('Inconsistent replay audit')
    if not summary['complete']:
        stop = json.loads((directory / 'stop.json').read_bytes())
        if stop['matches_sha256'] != digest(directory / 'matches.json') or stop['completed'] != len(rows):
            raise ValueError('The stopped V90 series differs from the archived results')
    if digest(directory / 'replays.zip') != audit['replay_zip_sha256']:
        raise ValueError('Archived replay hash mismatch')
    return meta, {(r['seed'], r['seat']): win(r) for r in rows}, audit


def compare(first_dir, second_dir):
    first, v90, first_audit = load(first_dir)
    second, v100, second_audit = load(second_dir)
    pilot = second['phase'] == 'v100_first50'
    if (first['phase'] != 'holdout' or second['phase'] not in ('v100_first50', 'v100') or
            not second_audit['games']['complete'] or not pilot and not first_audit['games']['passed']):
        raise ValueError('Expected the V90 baseline and its completed V100 comparison')
    fixtures = second['fixtures']
    if fixtures != first['fixtures'][:50 if pilot else 200] or any(tuple(pair) not in v90 for pair in fixtures):
        raise ValueError('The paired race fixtures differ')
    if pilot and second['paired_v90_baseline']['matches_sha256'] != digest(first_dir / 'matches.json'):
        raise ValueError('The V90 baseline changed after the first 50 V100 fixtures were frozen')
    common = ['panel', 'referee_source', 'manager', 'units',
              'first_ms', 'turn_ms', 'jobs', 'cores']
    if any(first[k] != second[k] for k in common):
        raise ValueError('The fixtures or execution conditions differ')
    if any(first['files'][k] != second['files'][k] for k in ('source', 'candidate', 'referee')):
        raise ValueError('Candidate source, binary, or referee differs between the two series')
    panel_file, expected = PANELS['guarded']
    if expected != first['panel'] or digest(HERE / panel_file) != expected:
        raise ValueError('Unexpected panel')
    panel = json.loads((HERE / panel_file).read_bytes())
    if (first['files']['target_source'] != panel['target_source_sha256'] or
            second['files']['target_source'] != json.loads((HERE / 'next_opponent.json').read_bytes())['source_sha256']):
        raise ValueError('Unexpected opponent source')
    paired = Counter((v90[key], v100[key]) for key in v100)
    by_family = defaultdict(list)
    for row in panel['holdout']:
        seed = row['seed']
        if (seed, 0) not in v100: continue
        delta = sum(v100[seed,seat] - v90[seed,seat] for seat in (0, 1))
        by_family[row['family']].append(delta)
    paired_v90 = sum(v90[key] for key in v100)
    return dict(seeds=len(v100)//2, fixtures=len(v100), candidate=first['files']['candidate'],
                source=first['files']['source'], referee=first['files']['referee'], panel=first['panel'],
                v90_at_stop=first_audit['games'], v90_wins_same_fixtures=paired_v90, v100=second_audit['games'],
                fixture_wins={'both': paired[1,1], 'v90_only': paired[1,0],
                              'v100_only': paired[0,1], 'neither': paired[0,0]},
                v100_minus_v90_win_rate=(sum(v100.values())-paired_v90)/len(v100),
                map_paired_stratified_delta_95=paired_interval(by_family))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('v90', type=Path)
    p.add_argument('v100', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    comparison = compare(args.v90, args.v100)
    write(args.output, comparison)
    print(json.dumps(comparison, indent=2))
