"""Re-score a frozen panel, replay each referee finish, and archive its original commands."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import atan2, degrees, remainder
from pathlib import Path
from random import Random
from statistics import median
import zipfile

from paired_gate import HERE, PANELS, RACE_ENDS, digest, score, write
from replay import replay


def win(row):
    return int(row['end'] == 'referee' and row.get('reason') in RACE_ENDS
               and row['won'] and not row.get('draw', False))


def paired_interval(by_family):
    """Percentile interval, drawing whole two-seat maps within each course family."""
    rng = Random(20261202)
    groups = list(by_family.values())
    fixtures = 2 * sum(len(group) for group in groups)
    rates = []
    for _ in range(10000):
        wins = sum(sum(rng.choices(group, k=len(group))) for group in groups)
        rates.append(wins / fixtures)
    rates.sort()
    return [rates[249], rates[9749]]


def observe_commands(log, candidate_seat, counters):
    moves = [[f['stdout'].splitlines() for f in log['frames'] if f.get('agent') == i and 'stdout' in f]
             for i in (0, 1)]
    def observe(turn, pods):
        if not turn:
            return  # The first turn uses free initial headings.
        for seat in (0, 1):
            tally = counters[seat ^ candidate_seat]
            unusual = False
            for pod, action in zip(pods[2*seat:2*seat+2], moves[seat][turn]):
                x, y, power = action.split()[:3]
                angle = degrees(atan2(int(y)-pod[1], int(x)-pod[0]))
                steering = abs(remainder(angle-pod[4], 360))
                special = power in ('BOOST', 'SHIELD')
                # V90 emits this literal command when its modeled race is already over.
                origin_full = (int(x), int(y), power) == (0, 0, '200')
                new_power = power == '100'
                new_heading = not origin_full and min(steering, abs(steering-18)) > 1.5
                curved_special = special and steering > 1.5
                outside = new_power or new_heading or curved_special
                tally['pod_commands'] += 1
                tally['origin_full_thrust'] += origin_full
                tally['half_thrust'] += new_power
                tally['intermediate_or_other_heading'] += new_heading
                tally['turning_boost_or_shield'] += curved_special
                tally['outside_v90_menu'] += outside
                unusual |= outside
            tally['team_turns'] += 1
            tally['team_turns_outside_v90_menu'] += unusual
    return observe


def analyze(directory, replay_dir, referee):
    frozen = json.loads((directory / 'frozen.json').read_bytes())
    rows = json.loads((directory / 'matches.json').read_bytes())
    file = next((name for name, expected in PANELS.values() if expected == frozen['panel']), None)
    if not file or digest(HERE / file) != frozen['panel']:
        raise ValueError('Panel identity mismatch')
    panel = json.loads((HERE / file).read_bytes())
    if digest(referee) != frozen['files']['referee']:
        raise ValueError('Referee binary differs from the match runner')
    fixtures = [tuple(pair) for pair in frozen['fixtures']]
    scores = score(rows, fixtures)
    if scores != json.loads((directory / 'score.json').read_bytes()):
        raise ValueError('Stored scores differ from recorded games')
    if not scores['complete']:
        stop_path = directory / 'stop.json'
        stop = json.loads(stop_path.read_bytes()) if stop_path.exists() else {}
        played = {(r['seed'], r['seat']) for r in rows}
        if (stop.get('matches_sha256') != digest(directory / 'matches.json') or
                stop.get('completed') != len(rows) or len(played) != len(rows) or not played <= set(fixtures)):
            raise ValueError('Incomplete series without a matching explicit stop record')
    families = {row['seed']: row['family'] for row in panel['development'] + panel['holdout']}
    by_seed = defaultdict(dict)
    endings = Counter()
    margins = defaultdict(list)
    max_response = [0., 0.]
    commands = [Counter(), Counter()]
    total_turns = replay_count = 0
    archive = directory / 'replays.zip'
    work = archive.with_suffix('.tmp')
    with zipfile.ZipFile(work, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=7) as output:
        for row in sorted(rows, key=lambda r: (r['seed'], r['seat'])):
            seed, seat = row['seed'], row['seat']
            by_seed[seed][seat] = win(row)
            times = row['max_turn_ms']
            for i in (0, 1):
                max_response[i] = max(max_response[i], times[seat ^ i])
            if row['end'] != 'referee':
                offender = row.get('offending_seat')
                side = 'candidate' if offender == seat else 'opponent' if offender == 1-seat else 'unknown'
                endings[side + '_' + row['end']] += 1
                continue
            path = replay_dir / f'{seed}-{seat}.json'
            content = path.read_bytes()
            log = json.loads(content)
            expected = -1 if row.get('draw') else seat if row['won'] else 1-seat
            recorded = -1 if log['scores'][0] == log['scores'][1] else log['ranking'][0]
            if recorded != expected or f'seed={seed}' not in log['game_options'].splitlines():
                raise ValueError(f'Fixture differs from original replay {path}')
            gate_turns = [{}, {}]
            def on_gate(turn, pod, gate):
                gate_turns[pod // 2].setdefault(gate, turn + 1)
            final_passes = []
            result = replay(referee, path, observe_gate=on_gate, effect_seat=seat,
                            observe_end_passes=final_passes.extend, below_normal=True,
                            observe_turn=observe_commands(log, seat, commands))
            if not (result['same_duration'] and result['same_winner'] and
                    result['local_ending'] == row['reason'] and result['local_turns'] == [row['turns']]*2
                    and final_passes == row['final_passes']):
                raise ValueError(f'Four-pod replay disagrees with result {path}')
            for gate in gate_turns[0].keys() & gate_turns[1].keys():
                margins[gate].append(gate_turns[1-seat][gate] - gate_turns[seat][gate])
            outcome = 'draw' if expected == -1 else 'win' if expected == seat else 'loss'
            endings[f"{outcome}_{row['reason']}"] += 1
            info = zipfile.ZipInfo(path.name, (2026, 12, 2, 0, 0, 0))
            output.writestr(info, content, compress_type=zipfile.ZIP_DEFLATED, compresslevel=7)
            total_turns += row['turns']
            replay_count += 1
    work.replace(archive)
    by_family = defaultdict(list)
    family_games = defaultdict(Counter)
    unpaired = []
    for seed, seats in sorted(by_seed.items()):
        family = families[seed]
        family_games[family]['wins'] += sum(seats.values())
        family_games[family]['played'] += len(seats)
        if set(seats) == {0, 1}:
            by_family[family].append(seats[0] + seats[1])
        else:
            unpaired.extend({'seed': seed, 'seat': seat, 'race_win': value} for seat,value in seats.items())
    maps_by_wins = Counter(v for values in by_family.values() for v in values)
    unseen = sum((family_games[g] for g in panel['withheld_families'] if g in family_games), Counter())
    return dict(phase=frozen['phase'], games=scores, endings=dict(sorted(endings.items())),
                maps_by_number_of_race_wins={i: maps_by_wins[i] for i in (0, 1, 2)},
                family_games=dict(sorted(family_games.items())), unpaired_fixtures=unpaired,
                excluded_development_families={'families': panel['withheld_families'],
                                               'wins': unseen['wins'], 'played': unseen['played']},
                stratified_paired_bootstrap_95=paired_interval(by_family) if by_family else None,
                four_pod_replays_verified=replay_count, race_turns_verified=total_turns,
                observed_commands_after_opening={'candidate': dict(commands[0]), 'opponent': dict(commands[1])},
                max_observed_successful_turn_ms={'candidate': max_response[0], 'opponent': max_response[1]},
                gate_lead_turns={g: {'both_reached': len(t), 'median': median(t)} for g,t in sorted(margins.items())},
                replay_zip_sha256=sha256(archive.read_bytes()).hexdigest())


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory', type=Path)
    p.add_argument('replays', type=Path)
    p.add_argument('referee', type=Path)
    args = p.parse_args()
    result = analyze(args.directory, args.replays, args.referee.resolve(strict=True))
    write(args.directory / 'audit.json', result)
    print(json.dumps(result, indent=2))
