"""Compare the resident referee against original command-line games and the DLLs against original bot mains."""
import argparse
import ctypes
from hashlib import sha256
import json
import struct
import subprocess
import sys
from time import perf_counter
from zipfile import ZipFile
from client import BIN, HERE, Worker, format_move, parse_move

sys.path.insert(0, str(HERE.parent))
from paired_gate import digest, write
from terminal_regression import transcript

REF = BIN.parent / 'referee.exe'
OUT = HERE.parent / 'resident_results'


def reference_run(commands):
    start=perf_counter()
    output = subprocess.run([REF], input=('\n'.join(commands)+'\n').encode(),
                            capture_output=True, check=True, timeout=20).stdout.splitlines()
    elapsed=perf_counter()-start
    h = sha256()
    seats = [0,0]
    for i,line in enumerate(output):
        if line.startswith(b'###Output '):
            seat = int(line.split()[1])
            nums = [int(x) for s in output[i-4:i] for x in s.split()]
            h.update(struct.pack('<24i', *nums))
            seats[seat] += 1
    end = next(line for line in reversed(output) if line.startswith(b'###End ')).decode().split()
    return seats,h.hexdigest(),end,elapsed


def check_replays():
    folder = HERE.parent / 'v100_first50'
    rows = json.loads((folder/'matches.json').read_bytes())
    traces = []
    n_commands = {'boost':0, 'shield':0, 'numeric':0}
    traditional_s = resident_s = 0
    with ZipFile(folder/'replays.zip') as archive, Worker() as worker:
        for row in rows:
            name = f"{row['seed']}-{row['seat']}.json"
            log = json.loads(archive.read(name))
            coords = [int(x) for x in log['game_options'].split('map=')[1].split()]
            lines = [f'{x} {y}' for x,y in zip(coords[::2], coords[1::2])]
            commands = ['###Validate', str(len(lines)), *lines]
            actions = []
            frames = log['frames']
            for a,b in zip(frames[::2],frames[1::2]):
                if (a['agent'], b['agent']) != (0,1):
                    raise ValueError(name)
                team_lines = a['stdout'].splitlines() + b['stdout'].splitlines()
                if len(team_lines) != 4:
                    raise ValueError(name)
                commands.extend(team_lines)
                moves = [parse_move(s) for s in team_lines]
                for _,_,power in moves:
                    n_commands[{-2:'boost', -1:'shield'}.get(power,'numeric')] += 1
                actions.append(moves)
            seats,checksum,end,elapsed=reference_run(commands)
            traditional_s+=elapsed
            start = perf_counter()
            r = worker.call(Seed=row['seed'], Replay=actions)
            resident_s += perf_counter()-start
            expected = [coords, int(end[1]), end[3], int(end[4]), list(map(int,end[5:9])),
                        list(map(int,end[9:11])), list(map(int,end[11:15])), checksum, seats]
            actual = [r['Map'],r['Winner'],r['Reason'],r['Measured'],r['Passes100'],
                      r['Idle100'],r['FinalPasses'],r['StateSHA'],[r['Turns']]*2]
            if expected != actual or r['Turns'] != row['turns']:
                raise ValueError(f'Referee disagreement on {name}: {expected} versus {actual}')
            traces.append(dict(game=name, turns=r['Turns'], state_sha256=r['StateSHA']))
    return dict(replays=len(traces), turns=sum(r['turns'] for r in traces), commands=n_commands,
                public_snapshots=2*sum(r['turns'] for r in traces), reference_seconds=traditional_s,
                resident_replay_seconds=resident_s, reference_sha256=digest(REF),
                worker_sha256=digest(BIN/'worker.exe'), traces=traces)


def check_competition():
    study=json.loads((OUT/'study.json').read_bytes())
    totals={}
    for name in study['arms']:
        folder=OUT/name
        rows=json.loads((folder/'matches.json').read_bytes())
        expected={tuple(f) for f in study['resident_fixtures']}
        if {(r['seed'],r['seat']) for r in rows if r['execution_mode']=='resident'}!=expected:
            raise ValueError(f'Incomplete resident fixtures in {name}')
        games=turns=0
        with ZipFile(folder/'replays.zip') as archive:
            for r in rows:
                if r['execution_mode']!='resident' or r['end']!='referee':
                    continue
                key=f"{r['seed']}-{r['seat']}.json"
                log=json.loads(archive.read(key))
                coords=log['game_options'].split('map=')[1].split()
                commands=['###Validate',str(len(coords)//2)]
                commands.extend(' '.join(pair) for pair in zip(coords[::2],coords[1::2]))
                commands.extend(line for frame in log['frames'] for line in frame['stdout'].splitlines())
                counts,checksum,end,_=reference_run(commands)
                winner=-1 if r.get('draw') else r['seat'] if r['won'] else 1-r['seat']
                if (counts!=[r['turns']]*2 or checksum!=r['state_sha256'] or int(end[1])!=winner or
                        end[3]!=r['reason'] or list(map(int,end[11:15]))!=r['final_passes'] or
                        int(end[4])!=r['measured_turns'] or list(map(int,end[5:9]))!=r['passes_by_100'] or
                        list(map(int,end[9:11]))!=r['longest_team_idle_by_100']):
                    raise ValueError(f'Recorded in-memory state stream differs in {name}/{key}')
                games+=1
                turns+=r['turns']
        totals[name]=dict(games=games,turns=turns,public_snapshots=2*turns)
    return dict(arms=totals,reference_referee_sha256=digest(REF),
                games=sum(r['games'] for r in totals.values()),
                turns=sum(r['turns'] for r in totals.values()),
                public_snapshots=sum(r['public_snapshots'] for r in totals.values()))


def check_bot(name):
    # Two seats on the same development course; run the same DLL again to test game-state reset.
    data = transcript(REF).decode().splitlines()
    n = int(data[1])
    setup = data[:2+n]
    coords = (ctypes.c_int32 * (2*n))(*[int(x) for s in setup[2:] for x in s.split()])
    library = ctypes.CDLL(str(BIN / (name + '_check.dll')))
    pointer = ctypes.POINTER(ctypes.c_int32)
    library.bot_reset.argtypes=[ctypes.c_int,ctypes.c_int,pointer]
    library.bot_turn.argtypes=[pointer,pointer]
    library.bot_end.restype=None
    hashes=[]
    for seat in (0,1):
        sample=[]
        for i in range(0, 4*64, 4):
            pods = data[2+n+i:2+n+i+4]
            sample.extend(pods[2:]+pods[:2] if seat else pods)
        cli = subprocess.run([BIN / (name+'_check.exe')],input=('\n'.join(setup+sample)+'\n').encode(),
                             capture_output=True,check=True,timeout=120).stdout.decode().splitlines()
        if len(cli)!=128 or library.bot_reset(3,n,coords):
            raise ValueError(f'{name} setup or standalone output')
        actual=[]
        try:
            for i in range(0,len(sample),4):
                state=(ctypes.c_int32*24)(*[int(x) for p in sample[i:i+4] for x in p.split()])
                out=(ctypes.c_int32*6)()
                if library.bot_turn(state,out):
                    raise ValueError(f'{name} callback failed at {i//4}')
                actual.extend([format_move(out[:3]),format_move(out[3:])])
        finally:
            library.bot_end()
        if actual!=cli:
            first=next(i for i,(a,b) in enumerate(zip(actual,cli)) if a!=b)
            raise ValueError(f'{name}, seat {seat}, turn {first//2}: {actual[first]} != {cli[first]}')
        hashes.append(sha256(('\n'.join(cli)+'\n').encode()).hexdigest())
    return dict(matched_pod_commands=256, seats=2, turns_per_seat=64, command_sha256=hashes)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('check',choices=['referee','bots','competition'])
    args=p.parse_args()
    OUT.mkdir(exist_ok=True)
    if args.check=='referee':
        report=check_replays()
    elif args.check=='competition':
        report=check_competition()
    else:
        names=json.loads((BIN/'build.json').read_bytes())['strategies']
        report={name:check_bot(name) for name in names}
    write(OUT/(args.check+'_parity.json'), report)
    print(json.dumps({k:v for k,v in report.items() if k!='traces'},indent=2))
