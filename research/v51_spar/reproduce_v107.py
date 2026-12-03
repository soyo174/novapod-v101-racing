"""Verify, replay, or rerun the frozen V107 research from a clean clone."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RESULTS = HERE / 'results'
SOURCE = ROOT / 'versions/novapod_v107_lattice.cpp'
BASELINE = ROOT / 'experiments/novapod_v105_1_time_candidate.cpp'
ARCHIVE = ROOT / 'data/v107_racing_replays.zip'
OUT = ROOT / 'bin/v107-reproduction'
PANELS = {
    'v1051': 'v105-lattice-depth-cache-v1051-dev',
    'v20': 'v105-lattice-depth-cache-v20-16',
    'v6': 'v105-lattice-depth-cache-v6-16',
    'v20-holdout': 'v107-v20-holdout-partial',
    'v6-holdout': 'v107-v6-holdout-partial',
}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def run(script, *args):
    subprocess.run([sys.executable, HERE / script, *args], cwd=ROOT, check=True)


def panel(label):
    return load(RESULTS / (PANELS[label] + '.json'))


def verify():
    sys.path.insert(0, str(HERE / 'command_model'))
    from lattice_search import build, model_literal

    candidate = build(BASELINE, fast=True, cache=True, depth=True, selection=True)
    receipt = load(RESULTS / 'v107-ladder-receipt.json')
    if (candidate.encode('utf8') != SOURCE.read_bytes()
            or digest(SOURCE) != receipt['server_source_sha256']
            or len(candidate.encode('utf-16-le')) // 2 != receipt['source_utf16']
            or model_literal(candidate) != model_literal(BASELINE.read_text('utf8'))):
        raise ValueError('V107 source, platform receipt, or frozen weights differ')
    index = load(RESULTS / 'v107-archive.json')
    if digest(ARCHIVE) != index['archive_sha256']:
        raise ValueError('Replay archive hash differs')
    for label in PANELS:
        report = panel(label)
        if report['manifest']['candidate']['source'] != digest(SOURCE):
            raise ValueError(f'{label} used a different candidate')
    print(f"V107 rebuilt from V105.1, matches CodinGame {receipt['submission_id']} and replay archive.")


def worker(out):
    built = out / 'build'
    run('resident/build.py', '--out', built, 'worker')
    return built


def race(args):
    report = panel(args.opponent)
    reference = args.reference.resolve() if args.reference else BASELINE
    if digest(reference) != report['manifest']['opponent']['source']:
        raise ValueError('The opponent source SHA-256 differs from the frozen panel')
    target = args.out.resolve() / args.opponent
    built = worker(target)
    for filename, name in ((SOURCE, 'v107'), (reference, 'reference')):
        run('resident/build.py', '--out', built, 'bot', filename, name)
    plan = target / 'plan.json'
    plan.write_text(json.dumps(report['manifest']['plan'], indent=2) + '\n', 'utf8')
    run('resident/panel.py', 'v107', 'reference', target / 'matches',
        '--directory', built, '--plan', plan, '--jobs', str(args.jobs))
    run('report.py', target / 'matches', target / 'report.json')


def replay(out):
    built = worker(out.resolve() / 'replay')
    requests, expected = [], []
    with ZipFile(ARCHIVE) as archive:
        for label in PANELS:
            for row in panel(label)['matches']:
                if row['end'] != 'referee':
                    continue
                name = f"local/{label}/{row['seed']}-{row['seat']}.json"
                recording = json.loads(archive.read(name))
                requests.append(json.dumps(dict(Seed=row['seed'], Replay=recording['actions'])))
                expected.append((name, row, recording['map']))
    result = subprocess.run([built / 'worker.exe'], input='\n'.join(requests) + '\n',
                            capture_output=True, text=True, encoding='utf8', check=True, timeout=90)
    rows = result.stdout.splitlines()
    if len(rows) != len(expected):
        raise ValueError('The referee returned an incomplete replay report')
    for line, (name, before, track) in zip(rows, expected):
        actual = json.loads(line)
        if (actual['Error'] or actual['Map'] != track or actual['Turns'] != before['turns']
                or actual['Reason'] != before['reason'] or actual['FinalPasses'] != before['final_passes']
                or (actual['Winner'] == before['seat']) != before['race_win']
                or actual['StateSHA'] != before['state_sha256']):
            raise ValueError(f"Replay mismatch in {name} {actual['Error']}")
    print(f'Replayed {len(rows)} archived local games with matching states and outcomes.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='mode', required=True)
    sub.add_parser('verify')
    fixed = sub.add_parser('replay')
    fresh = sub.add_parser('race')
    fresh.add_argument('opponent', choices=PANELS)
    fresh.add_argument('--reference', type=Path, help='Original V20.0 or V6 source path')
    fresh.add_argument('--jobs', type=int, default=3)
    for command in (fixed, fresh):
        command.add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args()
    if args.mode != 'verify' and os.name != 'nt':
        parser.error('The resident referee uses Windows strategy libraries')
    if args.mode == 'race' and args.opponent != 'v1051' and not args.reference:
        parser.error('Supply the original opponent source with --reference')
    verify()
    if args.mode == 'replay':
        replay(args.out)
    elif args.mode == 'race':
        race(args)


if __name__ == '__main__':
    main()
