"""Freeze empirical platform speed tiers, validate on other maps and run seat-swapped matches."""
import argparse
import json
import math
import os
from collections import Counter
from contextlib import nullcontext
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import statistics
from time import perf_counter

from calibrate import HERE, digest, replay, summary, write_json

TIERS = ('slow', 'typical', 'fast')
ROLES = ('V102', 'V51a')
PREFIX = 8


def freeze(profiles):
    observations = {}
    for role, profile in zip(ROLES, profiles):
        for label, speed in profile['worker_rate'].items():
            game, seat = label.rsplit('#', 1)
            observations.setdefault(game, {})[role] = (int(seat), speed)
    for game, by_role in observations.items():
        if set(by_role) != set(ROLES) or by_role[ROLES[0]][0] == by_role[ROLES[1]][0]:
            raise ValueError(f'{game}: need both controllers on opposite seats')
    if len(observations) < 3:
        raise ValueError('Need at least three completed platform games to estimate three tiers')
    ordered = sorted((statistics.mean(math.log(speed) for _,speed in obs.values()),game)
                     for game,obs in observations.items())
    # Both players share the host. Cluster their geometric-mean relative speeds into
    # three contiguous groups. The observed group sizes define the mixed schedule.
    def groups(i, j):
        return ordered[:i], ordered[i:j], ordered[j:]
    def error(group):
        middle = statistics.mean(x for x,_ in group)
        return sum((x-middle)**2 for x,_ in group)
    _, left, right = min((sum(error(g) for g in groups(i,j)),i,j)
            for i in range(1,len(ordered)-1) for j in range(i+1,len(ordered)))
    result = {}
    for name, group in zip(TIERS, groups(left, right)):
        rate = math.exp(statistics.mean(x for x,_ in group))
        result[name] = dict(rate_permille=round(1000*rate), weight=len(group),
                            training_games=[game for _,game in group])
    return dict(tiers=result, training={game:dict(
        combined_rate_permille=round(1000*math.exp(x)),
        by_role={r:dict(seat=s, rate_permille=round(1000*v))
                 for r,(s,v) in observations[game].items()}) for x,game in ordered})


def metrics(rows):
    return summary(rows)['all']


def validate(tiers, games, binaries):
    default = tiers['tiers']['typical']['rate_permille']
    record = {}
    aggregate = {r:{'typical':[], 'prefix_classified':[]} for r in ROLES}
    for path in games:
        if path.stem in tiers['training']:
            raise ValueError(f'{path.stem} belongs to the tier-training fixtures.')
        typical = {r:replay(binaries[r],f'{path}#{r}',False,default)[1] for r in ROLES}
        relative = []
        for r in ROLES:
            for row in typical[r][1:PREFIX+1]:
                n, local = row['online'], row['local']
                if n['nodes'] and local['nodes'] and n['iterations'] <= 1.1*n['nodes']:
                    relative.append(n['nodes']/local['nodes'])
        if len(relative) < PREFIX:
            raise ValueError(f'{path.stem}: insufficient expansion-dominated opening turns')
        estimate = round(default*statistics.median(relative))
        selected = min(TIERS, key=lambda t:abs(math.log(estimate/tiers['tiers'][t]['rate_permille'])))
        rate = tiers['tiers'][selected]['rate_permille']
        trained = [v['combined_rate_permille'] for v in tiers['training'].values()]
        location = 'below' if estimate < min(trained) else 'above' if estimate > max(trained) else 'inside'
        per_role = {}
        for r in ROLES:
            matched = typical[r] if rate == default else replay(binaries[r],f'{path}#{r}',False,rate)[1]
            scores = {}
            for mode, rows in [('typical',typical[r]),('prefix_classified',matched)]:
                scored = rows[PREFIX+1:]
                if not scored:
                    raise ValueError(f'{path.stem} ended inside the classification prefix')
                scores[mode] = metrics(scored)
                aggregate[r][mode].extend(scored)
            per_role[r] = dict(metrics=scores, typical=typical[r], prefix_classified=matched)
        record[path.stem] = dict(classification_turns=list(range(1,PREFIX+1)), first_scored_turn=PREFIX+1,
            estimated_rate_permille=estimate, selection=selected, rate_permille=rate,
            training_range_location=location, by_role=per_role)
        print(path.stem, selected, estimate, location, flush=True)
    return dict(tiers=tiers, binaries={r:digest(p) for r,p in binaries.items()},
                aggregate={r:{m:metrics(s) for m,s in scores.items()} for r,scores in aggregate.items()},
                games=record)


def schedule(tiers, seeds, fixed_tier=None):
    if not seeds or len(seeds) != len(set(seeds)):
        raise ValueError('Use distinct integer map seeds')
    if fixed_tier:
        assigned = dict.fromkeys(seeds, fixed_tier)
    else:
        # Largest-remainder allocation makes the complete panel match the training
        # frequency. The seeded ordering gives both seat swaps the same fixed tier.
        weights = {t:tiers['tiers'][t]['weight'] for t in TIERS}
        total = sum(weights.values())
        count = {t:len(seeds)*w//total for t,w in weights.items()}
        by_remainder = sorted(TIERS, key=lambda t:-(len(seeds)*weights[t]%total))
        for tier in by_remainder[:len(seeds)-sum(count.values())]:
            count[tier] += 1
        labels = [t for t in TIERS for _ in range(count[t])]
        permuted = sorted(seeds,key=lambda s:sha256(f'work-panel-v1/{s}'.encode()).digest())
        assigned = dict(zip(permuted, labels))
    return [dict(seed=s, tier=assigned[s], rate_permille=tiers['tiers'][assigned[s]]['rate_permille'])
            for s in seeds]


def workload_referee(first_ms, turn_ms):
    # The shared referee runner exposes a per-turn scheduling hook and a two-line
    # receiver. Bind them to a private runner instance so its native 1000/75 ms
    # mode and other matches in the same interpreter keep their own deadlines.
    spec = spec_from_file_location('workload_match', HERE.parents[2] / 'local' / 'match.py')
    runner = module_from_spec(spec)
    spec.loader.exec_module(runner)
    read_before = runner.receive

    class Watchdog:
        def slot(self, regular, _turn_ms):
            self.deadline = perf_counter() + (turn_ms if regular else first_ms)/1000
            return nullcontext()

        def receive(self, output, _referee_deadline):
            return read_before(output, self.deadline)

    watchdog = Watchdog()
    runner.receive = watchdog.receive
    return runner.play, watchdog


def run_panel(plan, binaries, referee, output, first_ms, turn_ms):
    play, watchdog = workload_referee(first_ms, turn_ms)
    output.mkdir(parents=True, exist_ok=True)
    replays = output / 'replays'
    replays.mkdir(exist_ok=True)
    identity = dict(measurement='strength_at_fixed_platform_workload',
                    plan=plan, binaries={r:digest(p) for r,p in binaries.items()},
                    referee=digest(referee), watchdog_first_ms=first_ms, watchdog_turn_ms=turn_ms)
    manifest = output / 'manifest.json'
    if manifest.exists() and json.loads(manifest.read_bytes()) != identity:
        raise ValueError('Use a separate result directory for this plan, timeout or binary pair')
    write_json(manifest, identity)
    results = output / 'matches.jsonl'
    rows = [json.loads(s) for s in results.read_text('utf8').splitlines()] if results.exists() else []
    done = {(r['seed'],r['seat']) for r in rows}
    if len(done) != len(rows):
        raise ValueError('Duplicate completed fixture')
    for var in ('RACE_WORK_COLLECT','RACE_WORK_REPLAY','MPR_BUDGET','MPR_BUDGET1'):
        os.environ.pop(var,None)
    with results.open('a', encoding='utf8') as stream:
        for fixture in plan:
            # play() launches two subprocesses synchronously in this runner. Both
            # inherit the same fixed rate. Its wall-clock watchdog remains independent.
            os.environ['RACE_WORK_RATE_PERMILLE'] = str(fixture['rate_permille'])
            for seat in (0,1):
                if (fixture['seed'],seat) in done:
                    continue
                row = play(referee.resolve(),binaries['V102'].resolve(),binaries['V51a'].resolve(),
                           fixture['seed'],seat,turn_ms,replays,turn_slots=watchdog)
                if row['end'] == 'timeout':
                    row.update(end='workload_watchdog', won=None)
                row.update(fixture)
                print(json.dumps(row),file=stream,flush=True)
                print(json.dumps(row),flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action',required=True)
    p = sub.add_parser('freeze')
    p.add_argument('v102_profile',type=Path)
    p.add_argument('v51a_profile',type=Path)
    p.add_argument('output',type=Path)
    v = sub.add_parser('verify')
    v.add_argument('tiers',type=Path)
    v.add_argument('output',type=Path)
    v.add_argument('--games',nargs='+',type=Path,required=True)
    make = sub.add_parser('plan')
    make.add_argument('tiers',type=Path)
    make.add_argument('output',type=Path)
    source = make.add_mutually_exclusive_group(required=True)
    source.add_argument('--seeds',nargs='+',type=int)
    source.add_argument('--seeds-from',type=Path,help='An existing panel manifest with a seeds array')
    make.add_argument('--tier',choices=TIERS,help='Use one worker tier for the entire panel')
    race = sub.add_parser('match')
    race.add_argument('plan',type=Path)
    race.add_argument('output',type=Path)
    race.add_argument('--referee',type=Path,required=True)
    race.add_argument('--watchdog-turn-ms','--turn-ms',dest='turn_ms',type=int,default=5000,
                      help='Physical local protection, default 5000 ms')
    race.add_argument('--watchdog-first-ms','--first-ms',dest='first_ms',type=int,default=15000,
                      help='Physical local opening protection, default 15000 ms')
    for cmd in (race,v):
        cmd.add_argument('--v102',type=Path,required=True,help='Candidate workload binary')
        cmd.add_argument('--v51a',type=Path,required=True,help='Sparring workload binary')
    args = parser.parse_args()
    if args.action == 'freeze':
        profiles = [json.loads(p.read_bytes()) for p in (args.v102_profile,args.v51a_profile)]
        result = freeze(profiles)
        write_json(args.output, result)
        print(json.dumps(result,indent=2))
    elif args.action == 'verify':
        data = validate(json.loads(args.tiers.read_bytes()),args.games,dict(zip(ROLES,(args.v102,args.v51a))))
        write_json(args.output,data)
        print(json.dumps(data['aggregate'],indent=2))
    elif args.action == 'plan':
        seeds = args.seeds or json.loads(args.seeds_from.read_bytes())['seeds']
        plan = schedule(json.loads(args.tiers.read_bytes()),seeds,args.tier)
        write_json(args.output,plan)
        print(json.dumps(dict(Counter(f['tier'] for f in plan))))
    else:
        if args.turn_ms < 1 or args.first_ms < 1:
            parser.error('Both physical watchdogs must be positive')
        run_panel(json.loads(args.plan.read_bytes()),dict(zip(ROLES,(args.v102,args.v51a))),
                  args.referee,args.output,args.first_ms,args.turn_ms)


if __name__ == '__main__':
    main()
