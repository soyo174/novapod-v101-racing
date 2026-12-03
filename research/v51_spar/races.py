"""Run two original CLI bots against the Go referee on a frozen, seat-swapped panel."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'local'))
from match import play


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def run(args):
    args.output.mkdir(parents=True, exist_ok=True)
    replay_dir = args.output / 'replays'
    replay_dir.mkdir(exist_ok=True)
    seed_key = args.panel
    if seed_key.startswith('holdout'):
        seed_key += '-' + digest(args.source)
    if args.fixtures_from:
        seeds = json.loads(args.fixtures_from.read_bytes())['seeds']
        if len(seeds) != len(set(seeds)) or any(not isinstance(s, int) for s in seeds):
            raise ValueError('Expected a list of distinct integer map seeds')
    else:
        seeds = random.Random(seed_key).sample(range(1, 2**31), args.maps)
    fixtures = [(seed, seat) for seed in seeds for seat in (0,1)]
    manifest = dict(panel=args.panel, seeds=seeds, turn_ms=75, first_ms=1000,
                    candidate_source=digest(args.source), candidate_exe=digest(args.candidate),
                    opponent_source=digest(args.opponent_source), opponent_exe=digest(args.opponent),
                    referee_exe=digest(args.referee))
    path = args.output / 'manifest.json'
    if path.exists() and json.loads(path.read_bytes()) != manifest:
        raise ValueError('This output directory is bound to a different panel or build')
    path.write_text(json.dumps(manifest, indent=2), 'utf8')
    results = args.output / 'matches.jsonl'
    records = [json.loads(line) for line in results.read_text('utf8').splitlines()] if results.exists() else []
    finished = {(r['seed'],r['seat']) for r in records}
    if len(finished) != len(records) or not finished.issubset(fixtures):
        raise ValueError('Unexpected or duplicate results')
    def race(seed, seat):
        return play(args.referee.resolve(), args.candidate.resolve(), args.opponent.resolve(),
                    seed, seat, 75, replay_dir)
    with results.open('a', encoding='utf8') as output, ThreadPoolExecutor(args.jobs) as pool:
        tasks = [pool.submit(race,seed,seat) for seed,seat in fixtures if (seed,seat) not in finished]
        for future in as_completed(tasks):
            row = future.result()
            print(json.dumps(row), file=output, flush=True)
            records.append(row)
            wins = sum(r['end']=='referee' and r['won'] for r in records)
            print(f'{len(records)}/{len(fixtures)}: {wins} race wins', flush=True)
    by_seat = [sum(r['end']=='referee' and r['won'] and r['seat']==s for r in records) for s in (0,1)]
    print(f'Finished. {sum(by_seat)}/{len(records)}; by seat {by_seat}.')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ('source','candidate','opponent_source','opponent','referee','output'):
        p.add_argument(arg, type=Path)
    p.add_argument('--panel', default='novapod-v51-development-v1')
    p.add_argument('--maps', type=int, default=8)
    p.add_argument('--fixtures-from', type=Path, help='Use the same seeds as a completed or frozen panel')
    p.add_argument('--jobs', type=int, default=2)
    a=p.parse_args()
    if a.maps<1 or a.jobs<1:
        p.error('maps and jobs must be positive')
    run(a)
