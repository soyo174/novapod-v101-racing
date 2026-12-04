"""Instrument V101 and replay the platform's exact public inputs on a local binary."""
import argparse
import json
from pathlib import Path
import statistics
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / 'v90_challenge'))
from donor_kernel import TOKEN, separator


def single(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f'Expected one copy of {old!r}')
    return source.replace(old, new)


def pack_lines(source, token_separator=separator, token_pattern=TOKEN):
    # Preserve directive boundaries, the packed model literal, and token boundaries.
    lines = []
    for line in source.split('\n'):
        if line.lstrip().startswith('#') or len(line) > 12000 or '//' in line:
            lines.append(line)
            continue
        tokens = token_pattern.findall(line)
        if tokens:
            lines.append(tokens[0] + ''.join(token_separator(a, b) + b for a, b in zip(tokens, tokens[1:])))
    return '\n'.join(lines) + '\n'


def instrument(output):
    source = (ROOT / 'versions/novapod_submit_v101_candidate.cpp').read_text('utf8')
    source = single(source, 'zaz Z{};E (!mc.pl', 'int predI=0,respI=0,startNodes=mc.us;bool didWiden=false;zaz Z{};E (!mc.pl')
    source = single(source, 'E(!mc.iter(Q)){more=an;aT;}', 'E(!mc.iter(Q)){more=an;aT;}else ++predI;')
    source = single(source, 'E(widened)bV(before', 'didWiden=widened;E(widened)bV(before')
    source = single(source, 'slot==19?-1:jc,bW)){more=an;aT;}', 'slot==19?-1:jc,bW)){more=an;aT;}else ++respI;')
    source = single(source, 'K.zar=Z;', '''K.zar=Z;
auto usec=chrono::duration_cast<chrono::microseconds>(c8-t0).count();
cerr<<"perf "<<w.aJ<<' '<<predI<<' '<<respI<<' '<<mc.us-startNodes<<' '<<usec<<' '<<reused<<' '<<didWiden;
for(auto &p:zbf)cerr<<' '<<p.x<<' '<<p.y<<' '<<p.vx<<' '<<p.vy<<' '<<p.angleDeg<<' '<<p.next;
cerr<<'\\n';
#ifdef REPLAY_COMMANDS
for(auto &p:K.zar)cin>>p.target.x>>p.target.y>>p.power;
#endif
''')
    source = pack_lines(source)
    units = len(source.encode('utf-16-le')) // 2
    if units > 100000:
        raise ValueError(f'Timing probe too large: {units}')
    output.write_bytes(source.encode())
    print(f'{units} UTF-16 units')


def parse(line):
    fields = list(map(int, line.split()[1:]))
    if len(fields) != 31:
        raise ValueError(f'Incomplete timing record: {line[:120]}')
    turn, pred, response, nodes, us, reuse, widened = fields[:7]
    return dict(turn=turn, pred=pred, response=response, iterations=pred+response,
                nodes=nodes, us=us, reuse=reuse, widened=widened), fields[7:]


def replay_local(path, binary):
    game = json.loads(path.read_bytes())
    game = game.get('log', game)
    seat = next(a['index'] for a in game['agents'] if a.get('me'))
    options = dict(line.split('=', 1) for line in game['game_options'].splitlines() if '=' in line)
    coords = options['map'].split()
    inputs = [str(options.get('laps', 3)), str(len(coords)//2), ' '.join(coords)]
    online = []
    for frame in game['frames']:
        if frame.get('agent') != seat:
            continue
        perf = [s for s in frame.get('stderr', '').splitlines() if s.startswith('perf ')]
        moves = [line.split()[:3] for line in frame.get('stdout', '').splitlines()]
        if not perf or len(moves) != 2:
            continue
        row, state = parse(perf[0])
        if row['turn'] != len(online):
            raise ValueError('Non-contiguous platform trace')
        inputs.append(' '.join(map(str, state)))
        inputs.append(' '.join({'BOOST':'-2', 'SHIELD':'-1'}.get(v, v) for move in moves for v in move))
        online.append(row)
    if len(online) < 2:
        raise ValueError('No usable timing trace. Check the compile log and frame stderr.')
    run = subprocess.run([binary], input='\n'.join(inputs)+'\n', text=True, capture_output=True, check=True)
    records = [parse(s) for s in run.stderr.splitlines() if s.startswith('perf ')]
    if len(records) != len(online) or any(str_input != ' '.join(map(str, state))
            for str_input, (_, state) in zip(inputs[3::2], records)):
        raise ValueError('Local and platform public input streams differ')
    return [dict(online=a, local=b) for a, (b, _) in zip(online, records)]


def summarize(rows):
    regular = [r for r in rows if r['online']['turn'] > 0]
    result = {}
    for field in ('iterations', 'nodes', 'us'):
        for side in ('online', 'local'):
            result[f'{side}_{field}_median'] = statistics.median(r[side][field] for r in regular)
        result[f'{field}_ratio'] = sum(r['online'][field] for r in regular) / max(1, sum(r['local'][field] for r in regular))
    return result


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    cmd = ap.add_subparsers(dest='action', required=True)
    cmd.add_parser('instrument').add_argument('output', type=Path)
    bench = cmd.add_parser('compare')
    bench.add_argument('binary', type=Path)
    bench.add_argument('output', type=Path)
    bench.add_argument('games', nargs='+', type=Path)
    args = ap.parse_args()
    if args.action == 'instrument':
        instrument(args.output)
    else:
        runs = {p.stem: replay_local(p, args.binary.resolve()) for p in args.games}
        summary = summarize([r for run in runs.values() for r in run])
        args.output.write_text(json.dumps(dict(summary=summary, runs=runs), indent=2), 'utf8')
        print(json.dumps(summary))
