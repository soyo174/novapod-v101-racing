"""The supervisor transfers one request and one response per full race."""
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BIN = ROOT / 'bin/v90challenge/resident'


class Worker:
    def __enter__(self):
        self.proc = subprocess.Popen([BIN / 'worker.exe'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return self

    def call(self, **request):
        self.proc.stdin.write(json.dumps(request, separators=(',', ':')).encode() + b'\n')
        self.proc.stdin.flush()
        raw = self.proc.stdout.readline()
        if not raw:
            raise RuntimeError(f'Resident worker exited with code {self.proc.poll()}')
        result = json.loads(raw)
        if result['Error']:
            raise ValueError(result['Error'])
        return result

    def __exit__(self, *args):
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()


def parse_move(line):
    x, y, power = line.split()[:3]
    return [int(x), int(y), -2 if power == 'BOOST' else -1 if power == 'SHIELD' else int(power)]


def format_move(move):
    x, y, power = move
    return f'{x} {y} ' + {-2:'BOOST', -1:'SHIELD'}.get(power, str(power))


def play(worker, seed, seat, candidate, replay_dir=None, parallel=True):
    teams = [candidate, 'v100'] if seat == 0 else ['v100', candidate]
    r = worker.call(Seed=seed, Bots=teams, Record=replay_dir is not None, Parallel=parallel)
    winner = r['Winner']
    row = dict(seed=seed, seat=seat, won=winner==seat, turns=r['Turns'], reason=r['Reason'],
               end='referee', max_turn_ms=r['MaxMS'], first_ms=r['FirstMS'], wall_ms=r['WallMS'],
               sum_strategy_ms=r['SumMS'], state_sha256=r['StateSHA'], execution_mode='resident')
    if r['Reason'] == 'timeout':
        row['end'] = 'timeout'
        row['offending_seats'] = [i for i,v in enumerate(r['Slow']) if v]
        if len(row['offending_seats']) == 1:
            row['offending_seat'] = row['offending_seats'][0]
        return row
    if winner < 0:
        row['draw'] = True
    row.update(final_passes=r['FinalPasses'], passes_by_100=r['Passes100'],
               longest_team_idle_by_100=r['Idle100'], measured_turns=r['Measured'])
    if replay_dir is not None:
        other_score = 0 if r['Reason'] == 'checkpoint_timeout' else 1
        scores = [2 if i == winner else other_score for i in (0, 1)]
        if winner < 0 and other_score == 1:
            scores = [2, 2]
        frames = [dict(agent=i, stdout='\n'.join(format_move(move) for move in f[2*i:2*i+2]))
                  for f in r['Actions'] for i in (0, 1)]
        replay = dict(source='local-resident', game_id=f'resident-{seed}-{seat}',
                      game_options=f'seed={seed}\nmap=' + ' '.join(map(str, r['Map'])),
                      agents=[dict(index=i, name=n, me=(i==seat)) for i,n in enumerate(teams)],
                      frames=frames, ranking=[0,1] if winner<0 else [winner,1-winner], scores=scores)
        path = replay_dir / f'{seed}-{seat}.json'
        tmp = path.with_suffix('.tmp')
        tmp.write_bytes(json.dumps(replay,separators=(',', ':')).encode())
        tmp.replace(path)
    return row
