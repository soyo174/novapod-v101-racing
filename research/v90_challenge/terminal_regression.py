"""Check the full 135-turn official-input transcript that reached an empty search root."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'local'))
from replay import replay


def transcript(referee):
    filename = '1649012027-0.json'
    with ZipFile(HERE / 'augmented_shared/replays.zip') as archive:
        data = archive.read(filename)
    game = json.loads(data)
    seat = next(a['index'] for a in game['agents'] if a['me'])
    coords = next(s[4:].split() for s in game['game_options'].splitlines() if s.startswith('map='))
    lines = ['3', str(len(coords) // 2)] + [' '.join(coords[i:i+2]) for i in range(0, len(coords), 2)]
    def turn(t, pods):
        own_first = pods[2:] + pods[:2] if seat else pods
        lines.extend(' '.join(map(str, pod)) for pod in own_first)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / filename
        path.write_bytes(data)
        result = replay(referee.resolve(), path, observe_turn=turn)
    assert result['same_duration'] and result['same_winner'] and result['online_turns'] == [135, 135]
    raw = ('\n'.join(lines) + '\n').encode()
    assert sha256(raw).hexdigest() == 'c1416131ff4fe24c66496ef0d67b3a1666c635e1c7f055403769da3fe84f9c78'
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('referee', type=Path)
    parser.add_argument('bounds_checked_bot', type=Path)
    parser.add_argument('--expect-old-trap', action='store_true')
    args = parser.parse_args()
    bot = subprocess.run([str(args.bounds_checked_bot.resolve())], input=transcript(args.referee),
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=35)
    moves = bot.stdout.decode('ascii').splitlines()
    if args.expect_old_trap:
        if not bot.returncode or len(moves) != 268:
            raise RuntimeError('The original bounds failure was not reproduced')
    else:
        if bot.returncode or len(moves) != 270:
            raise RuntimeError('The guarded bot did not answer all 135 turns')
        for line in moves:
            x, y, power = line.split()
            if not re.fullmatch('-?\\d+', x) or not re.fullmatch('-?\\d+', y):
                raise ValueError(f'Invalid coordinates in {line}')
            if power not in ('BOOST', 'SHIELD') and not (power.isdecimal() and 0 <= int(power) <= 200):
                raise ValueError(f'Invalid thrust in {line}')
    print(json.dumps({'returncode': bot.returncode, 'valid_output_lines': len(moves), 'expected': 270,
                      'last_two': moves[-2:]}, indent=2))


if __name__ == '__main__':
    main()
