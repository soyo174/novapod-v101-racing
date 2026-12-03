"""Fit a deterministic platform-work clock and compile local-only racing executables."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile

from adapters import adapt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from timing import parse

FIELDS = 'evaluation expansion visit level choice simulation collision copy startup'.split()
PRIORS = {
    'v101': [9800, 1080, 22, 50, 3, 500, 180, 180, 2000000],
    'sb': [8900, 1900, 26, 60, 4, 1850, 0, 250, 3500000],
}
SPREAD = [6000, 1700, 60, 60, 4, 1000, 450, 500, 18000000]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + '\n', encoding='utf8')


def compile_bot(source, output, prices, compiler):
    if source.resolve() == output.resolve():
        raise ValueError('Use a separate executable path for the local build.')
    family, body = adapt(source.read_text('utf8'))
    weights = prices or PRIORS[family]
    if len(weights) != len(FIELDS) or min(weights) < 0 or weights[2] < 1:
        raise ValueError('Invalid clock weights')
    header = (HERE / 'work_clock.hpp').read_text('utf8')
    header = header.replace('CALIBRATION_PRICES', ', '.join(str(int(x)) for x in weights))
    output.parent.mkdir(parents=True, exist_ok=True)
    compiler = shutil.which(compiler) or str(Path(compiler).resolve())
    env = os.environ.copy()
    env['PATH'] = str(Path(compiler).parent) + os.pathsep + env.get('PATH', '')
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        cpp = Path(directory) / 'local.cpp'
        exe = Path(directory) / 'local.exe'
        cpp.write_bytes((header + '\n' + body).encode('utf8'))
        subprocess.run([compiler, '-std=gnu++17', '-O2', '-DNDEBUG', '-static', '-s',
                        cpp.name, '-o', exe.name], cwd=directory, env=env, check=True)
        os.replace(exe, output)
    return family


def game_trace(spec):
    path_string, mark, seat_text = spec.rpartition('#')
    path = Path(path_string if mark else spec)
    data = json.loads(path.read_bytes())
    log = data.get('log', data)
    if mark:
        if seat_text in ('V102','V51a'):
            markers = set()
            for frame in log['frames']:
                lines = frame.get('stdout', '').splitlines()
                if lines and lines[0].split()[-1] == seat_text:
                    markers.add(frame['agent'])
            if len(markers) != 1:
                raise ValueError(f'{path}: expected one seat labelled {seat_text}, got {markers}')
            seat = markers.pop()
        else:
            seat = int(seat_text)
    else:
        own = [agent['index'] for agent in log['agents'] if agent.get('me')]
        if len(own) != 1:
            raise ValueError(f'{path}: append #0 or #1 to select the instrumented seat.')
        seat = own[0]
    options = dict(line.split('=', 1) for line in log['game_options'].splitlines() if '=' in line)
    coords = options['map'].split()
    header = [str(options.get('laps', 3)), str(len(coords) // 2), ' '.join(coords)]
    frames = [frame for frame in log['frames'] if frame.get('agent') == seat]
    # CodinGame can cut stderr at a byte boundary when it receives the two stdout
    # moves, then deliver the rest in the following frame, even in the middle of a number.
    chunks = [frame.get('stderr', '') for frame in frames]
    stream = ''.join(('\n' if chunk.startswith('perf ') else '') + chunk for chunk in chunks)
    records = {}
    for line in stream.splitlines():
        if line.startswith('perf ') and len(line.split()) == 32:
            online, state = parse(line)
            records[online['turn']] = (online, state)
    trace = []
    for turn, frame in enumerate(frames):
        moves = [s.split()[:3] for s in frame.get('stdout', '').splitlines()]
        if turn not in records or len(moves) != 2 or any(len(move) != 3 for move in moves):
            if any(t > turn for t in records):
                raise ValueError(f'{path} seat {seat}: missing trace or moves on turn {turn}')
            continue
        online, state = records[turn]
        command = [{'BOOST': '-2', 'SHIELD': '-1'}.get(v, v) for move in moves for v in move]
        trace.append((online, state, command))
    if len(trace) < 2:
        raise ValueError(f'{path} seat {seat}: missing per-turn platform performance records')
    return f'{path.stem}#{seat}', header, trace


def replay(binary, spec, collect, rate=1000):
    label, header, trace = game_trace(spec)
    lines = list(header)
    for online, state, command in trace:
        lines.append(' '.join(map(str, state)))
        if collect:
            pred = online['pred'] if online['response'] else -1
            lines.append(f"{pred} {online['iterations']}")
        lines.append(' '.join(command))
    env = os.environ.copy()
    for name in ('RACE_WORK_COLLECT', 'MPR_BUDGET', 'MPR_BUDGET1'):
        env.pop(name, None)
    env['RACE_WORK_REPLAY'] = '1'
    env['RACE_WORK_RATE_PERMILLE'] = str(rate)
    if collect:
        env['RACE_WORK_COLLECT'] = '1'
    run = subprocess.run([str(binary.resolve())], input='\n'.join(lines) + '\n', env=env,
                         text=True, capture_output=True, check=True, timeout=300)
    local = []
    for line in run.stderr.splitlines():
        if not line.startswith('work '):
            continue
        values = [int(s) for s in line.split()[1:]]
        turn, ns = values[:2]
        if len(values) != 2 + 2*len(FIELDS) + 24 or turn != len(local):
            raise ValueError(f'{label}: malformed workload row at turn {len(local)}')
        pred = values[2:2+len(FIELDS)]
        total = values[2+len(FIELDS):-24]
        online, state, _ = trace[turn]
        if state != values[-24:]:
            raise ValueError(f'{label}: different public input on turn {turn}')
        local.append(dict(online=online, local=dict(
            turn=turn, nodes=total[1], iterations=total[2], us=ns/1000,
            pred=pred[2], response=total[2]-pred[2]), prediction=pred, events=total))
    if len(local) != len(trace):
        raise ValueError(f'{label}: received {len(local)} of {len(trace)} turns')
    return label, local


def training_examples(runs, family):
    samples = []
    for label, rows in runs.items():
        for r in rows:
            target, local = r['online'], r['local']
            # An early rescue can bypass tree search. A cap can also stop before the deadline.
            # Neither gives a timed search sample, although both remain in the independent results.
            if not target['iterations'] or abs(local['iterations'] - target['iterations']) > 7:
                continue
            t = target['us'] * 1000
            if t <= 0:
                continue
            group = ('opening' if not target['turn'] else
                     'terminal' if target['iterations'] > target['nodes']*1.4 else 'ordinary')
            samples.append((label, group, [c/t for c in r['events']]))
            if family == 'v101' and target['pred'] and target['response']:
                # The shipped predictor stops at 49% of its 770/54 ms turn budget.
                split = (770 if not target['turn'] else 54) * 490000
                samples.append((label, group, [c/split for c in r['prediction']]))
    if not samples:
        raise ValueError('No exact-quota platform turns available for fitting')
    return samples


def solve_prices(samples, family, game_rates):
    # Relative residuals keep the opening and late terminal loops on the same scale.
    # Ridge priors resolve collinearity between network calls and node allocations.
    prior = PRIORS[family]
    prices = prior.copy()
    count = Counter((label, group) for label, group, _ in samples)
    share = {'opening': .025, 'ordinary': .755, 'terminal': .22}
    base = [share[g]/count[label, g]/len(game_rates) for label, g, _ in samples]
    features = [[c/game_rates[label] for c in x] for label, _, x in samples]
    for _ in range(5):
        residual = [sum(c*p for c, p in zip(x, prices))-1 for x in features]
        weights = [w*min(1, .10/max(abs(err), 1e-12)) for w, err in zip(base, residual)]
        gram = [[0.]*len(prior) for _ in prior]
        rhs = [0.]*len(prior)
        for w, x in zip(weights, features):
            for i, a in enumerate(x):
                rhs[i] += w*a
                for j, b in enumerate(x):
                    gram[i][j] += w*a*b
        for _ in range(400):
            largest = 0
            for i, scale in enumerate(SPREAD):
                ridge = .00045/scale**2
                gradient = sum(g*p for g,p in zip(gram[i],prices))-rhs[i] + ridge*(prices[i]-prior[i])
                curvature = gram[i][i] + ridge
                lower = 1 if FIELDS[i] == 'visit' else 0
                change = max(lower, prices[i]-gradient/curvature)-prices[i]
                prices[i] += change
                largest = max(largest, abs(change)/scale)
            if largest < 1e-6:
                break
    return [round(p) for p in prices]


def worker_rates(runs, prices):
    rates = {}
    for name, rows in runs.items():
        relative = []
        for row in rows:
            online = row['online']
            if (online['turn'] and online['nodes'] > 0 and
                    online['iterations'] <= 1.1*online['nodes'] and online['us'] > 0):
                relative.append(sum(c*p for c,p in zip(row['events'],prices))/(1000*online['us']))
        if not relative:
            raise ValueError(f'{name}: no routine expansion-dominated turns for measuring worker speed')
        rates[name] = statistics.median(relative)
    return rates


def fit_prices(runs, family):
    samples = training_examples(runs, family)
    prices = solve_prices(samples, family, dict.fromkeys(runs, 1))
    if family == 'sb':
        # A few entire machines execute this kernel approximately twice as fast.
        # Estimate one multiplier per training game before learning operation costs.
        for _ in range(2):
            rates = worker_rates(runs, prices)
            centre = statistics.median(rates.values())
            prices = solve_prices(samples, family, {k:r/centre for k,r in rates.items()})
    return prices


def summary(rows):
    def table(sample):
        result = {'turns': len(sample)}
        for field in ('nodes', 'iterations'):
            online = [r['online'][field] for r in sample]
            local = [r['local'][field] for r in sample]
            paired = [abs(a-b)/b*100 for a,b in zip(local, online) if b]
            def delta(a, b):
                return round((a/b-1)*100, 2) if b else None
            result[field] = dict(online_median=statistics.median(online),
                local_median=statistics.median(local),
                median_delta_pct=delta(statistics.median(local), statistics.median(online)),
                online_total=sum(online), local_total=sum(local), total_delta_pct=delta(sum(local),sum(online)),
                median_abs_turn_error_pct=round(statistics.median(paired), 2) if paired else None)
        return result
    return dict(all=table(rows), regular=table([r for r in rows if r['online']['turn']]), opening=table(rows[:1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    fit = commands.add_parser('fit', help='Use only training games to calibrate a source family')
    fit.add_argument('source', type=Path)
    fit.add_argument('profile', type=Path)
    fit.add_argument('--games', nargs='+', required=True, metavar='GAME[#SEAT]')
    fit.add_argument('--work-dir', type=Path, required=True)
    build = commands.add_parser('build', help='Compile the local executable from unchanged source')
    build.add_argument('source', type=Path)
    build.add_argument('binary', type=Path)
    build.add_argument('--profile', type=Path, required=True)
    for p in (fit, build):
        p.add_argument('--compiler', default='g++')
    verify = commands.add_parser('verify', help='Replay using only public inputs and preceding actions')
    verify.add_argument('binary', type=Path)
    verify.add_argument('output', type=Path)
    verify.add_argument('--games', nargs='+', required=True, metavar='GAME[#SEAT]')
    verify.add_argument('--rate', type=int, default=1000, help='Worker speed in permille, 1000 is typical')
    args = parser.parse_args()
    if args.command == 'fit':
        scratch = args.work_dir
        scratch.mkdir(parents=True, exist_ok=True)
        binary = scratch / 'collector.exe'
        family = compile_bot(args.source, binary, None, args.compiler)
        runs = dict(replay(binary, g, True) for g in args.games)
        prices = fit_prices(runs, family)
        if family == 'sb' and 'D b=bud(n);while' not in args.source.read_text('utf8'):
            # Dual-platform logs expose total visits and allocations; the separate
            # prediction visit count is absent. Reconstruct that phase using each
            # training worker's measured speed and the controller's own time split.
            rates = worker_rates(runs, prices)
            compile_bot(args.source, binary, prices, args.compiler)
            runs = dict(replay(binary, g, True, round(1000*rates[game_trace(g)[0]]))
                        for g in args.games)
            prices = fit_prices(runs, family)
        write_json(scratch / 'training-events.json', runs)
        profile = dict(family=family, price_ns=dict(zip(FIELDS, prices)), train=list(runs),
                       worker_rate={k:round(v,5) for k,v in worker_rates(runs, prices).items()},
                       training_source_sha256=digest(args.source))
        write_json(args.profile, profile)
        print(json.dumps(profile, indent=2))
    elif args.command == 'build':
        p = json.loads(args.profile.read_bytes())
        family = adapt(args.source.read_text('utf8'))[0]
        if family != p['family']:
            parser.error(f"Cannot apply {p['family']} profile to {family} source")
        compile_bot(args.source, args.binary, [p['price_ns'][s] for s in FIELDS], args.compiler)
        print(args.binary, digest(args.binary))
    else:
        if not 100 <= args.rate <= 10000:
            parser.error('Choose a rate from 100 through 10000 permille')
        runs = dict(replay(args.binary, g, False, args.rate) for g in args.games)
        stats = {name: summary(rows) for name, rows in runs.items()}
        write_json(args.output, dict(binary_sha256=digest(args.binary), rate_permille=args.rate,
                                     summary=stats, runs=runs))
        print(json.dumps(stats, indent=2))


if __name__ == '__main__':
    main()
