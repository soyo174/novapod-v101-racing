"""After the two challenger matches, measure original V100 versus original V90 on the same grid."""
import argparse
import json
from pathlib import Path

from compare_series import compare
from paired_gate import digest, exclusive, score, write
from series import main as series
from verify_series import analyze


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ('challenger_v90', 'challenger_v100', 'source100', 'bot100', 'source90', 'bot90',
                'referee', 'out', 'replays'):
        p.add_argument(arg, type=Path)
    args = p.parse_args()
    compare(args.challenger_v90, args.challenger_v100)
    first, second = [json.loads((directory / 'frozen.json').read_bytes())
                     for directory in (args.challenger_v90, args.challenger_v100)]
    files = {'source': digest(args.source100), 'candidate': digest(args.bot100),
             'target_source': digest(args.source90), 'opponent': digest(args.bot90), 'referee': digest(args.referee)}
    if (files['source'], files['candidate']) != (second['files']['target_source'], second['files']['opponent']):
        p.error('Use the exact original V100 source and executable from the challenger comparison')
    if (files['target_source'], files['opponent'], files['referee']) != (
            first['files']['target_source'], first['files']['opponent'], first['files']['referee']):
        p.error('Use the same original V90 and referee as the qualifying series')
    units = len(args.source100.read_text(encoding='utf-8').encode('utf-16-le')) // 2
    seeds = [s for s, seat in first['fixtures'] if seat == 0]
    config = dict(first, phase='original_v100_vs_v90', files=files, units=units,
                  seeds=seeds, prior_expected_win_rate=0.75, gate_runner=digest(Path(__file__)),
                  series_runner=digest(Path(__file__).resolve().parents[2] / 'local/series.py'))
    out = args.out.resolve(); out.mkdir(parents=True, exist_ok=True)
    replays = args.replays.resolve(); replays.mkdir(parents=True, exist_ok=True)
    with exclusive(out / '.gate.lock'):
        frozen = out / 'frozen.json'
        if frozen.exists() and json.loads(frozen.read_bytes()) != config:
            p.error('Frozen reference-match identities differ')
        write(frozen, config)
        report = replays / 'series_progress.json'
        series([str(report), str(args.bot100), str(args.bot90), '--maps', str(len(seeds)),
                '--same-maps-as', str(frozen), '--jobs', str(config['jobs']),
                '--referee', str(args.referee), '--replay-dir', str(replays)])
        rows = json.loads(report.read_bytes())['matches']
        fixtures = [tuple(k) for k in config['fixtures']]
        outcome = score(rows, fixtures)
        if not outcome['complete']:
            raise ValueError('The original-versus-original series is incomplete')
        write(out / 'matches.json', rows)
        write(out / 'score.json', outcome)
        audit = analyze(out, replays / args.bot90.stem, args.referee.resolve())
        write(out / 'audit.json', audit)
        print(json.dumps({'score': outcome, 'map_paired_95': audit['stratified_paired_bootstrap_95']}, indent=2))


if __name__ == '__main__':
    main()
