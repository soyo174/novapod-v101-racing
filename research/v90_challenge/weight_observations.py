"""Prepare labeled positions only from the original 40 development seeds, keeping both seats together."""
import argparse
from collections import Counter
import json
from pathlib import Path

from paired_gate import HERE, write
from probe_positions import positions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('artifacts', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    panel = json.loads((HERE / 'panel_guarded.json').read_bytes())
    referee = (args.artifacts / 'referee.exe').resolve()
    rows, meta = [], []
    folders = ['replica_replays/v90', 'augmented_replays/v90', 'augmented_shared_replays']
    cursor = 0
    for index, info in enumerate(panel['development']):
        directory = args.artifacts / folders[0 if index < 8 else 1 if index < 16 else 2]
        for seat in (0, 1):
            replay = directory / f"{info['seed']}-{seat}.json"
            if not replay.exists(): continue  # Program forfeits have no replay or terminal label.
            states = positions(referee, replay)
            game = json.loads(replay.read_bytes())
            winner = -1 if game['scores'][0] == game['scores'][1] else game['ranking'][0]
            size = 2 * int(states[2]); rows.extend(states)
            meta.append(dict(seed=info['seed'], family=info['family'], seat=seat, winner=winner,
                             split='selection' if (index//10)%2==0 else 'validation', start=cursor, size=size))
            cursor += size
    if {r['seed'] for r in meta} != {r['seed'] for r in panel['development']}:
        raise ValueError('Missing an entire development map')
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output/'worlds.txt').write_bytes(('\n'.join(rows)+'\n').encode('ascii'))
    write(args.output/'labels.json', meta)
    print(cursor, 'team positions', len(meta), 'games', Counter(r['split'] for r in meta))


if __name__ == '__main__':
    main()
