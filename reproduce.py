"""Rebuild, inspect saved calibration, replay archived results, or start fresh local races."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parent
RESEARCH=ROOT/'research/v90_challenge'
RESULTS=RESEARCH/'resident_results'
BIN=ROOT/'bin/v90challenge'
V90=ROOT/'baselines/novapod_submit_v90.cpp'
V100=ROOT/'baselines/novapod_submit_v100_c055_safe.cpp'
FINAL=ROOT/'versions/novapod_submit_v101_candidate.cpp'
EXT='.exe' if os.name=='nt' else ''
REF=BIN/('referee'+EXT)
sys.path[:0]=[str(RESEARCH),str(ROOT/'local')]
from paired_gate import score
from replay import replay


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def command(*args):
    subprocess.run([str(arg) for arg in args],cwd=ROOT,check=True)


def tool(name):
    env='CXX' if name=='g++' else 'GO'
    selected=shutil.which(os.environ.get(env,name))
    if not selected:
        raise SystemExit(f'Install {name} on PATH or set {env} to its executable.')
    return selected


def referee():
    BIN.mkdir(parents=True,exist_ok=True)
    command(tool('go'),'build','-trimpath','-o',REF,ROOT/'local/referee/referee.go')


def rebuild():
    BIN.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=BIN) as temporary:
        generated=Path(temporary)/'rebuilt.cpp'
        command(sys.executable,RESEARCH/'transplant.py',V90,V100,generated,'--native-compiler',tool('g++'),
                '--value-gain','1.25')
        expected=read(RESULTS/'release.json')['sha256']
        if digest(FINAL)!=expected or digest(generated)!=expected:
            raise SystemExit('Generated and submitted source hashes differ. Use the documented toolchain.')
        print('V101 source SHA-256',expected)
    compile_bot(FINAL,BIN/('v101'+EXT))
    referee()


def compile_bot(source,output):
    command(tool('g++'),'-std=c++17','-O3','-mavx2','-mfma','-DNDEBUG','-finput-charset=UTF-8',
            '-fexec-charset=UTF-8',source, '-o', output)


def archived_series(folder):
    manifest=read(folder/'frozen.json')
    records=read(folder/'matches.json')
    recorded=read(folder/'audit.json')
    if digest(folder/'replays.zip')!=recorded['replay_zip_sha256']:
        raise SystemExit(f'Archive identity mismatch: {folder.name}')
    scores=score(records,[tuple(f) for f in manifest['fixtures']])
    if scores!=recorded['games'] or scores!=read(folder/'score.json'):
        raise SystemExit(f'Stored score mismatch: {folder.name}')
    games=turns=0
    with TemporaryDirectory() as temp, ZipFile(folder/'replays.zip') as archive:
        for row in records:
            if row['end']!='referee':
                continue
            p=Path(temp)/f"{row['seed']}-{row['seat']}.json"
            p.write_bytes(archive.read(p.name))
            passes=[]
            r=replay(REF,p,observe_end_passes=passes.extend)
            if (not r['same_winner'] or not r['same_duration'] or r['local_ending']!=row['reason']
                    or r['local_turns']!=[row['turns']]*2 or passes!=row['final_passes']):
                raise SystemExit(f'{folder.name}: replay disagrees on {p.name}')
            games+=1
            turns+=row['turns']
    if games!=recorded['four_pod_replays_verified'] or turns!=recorded['race_turns_verified']:
        raise SystemExit(f'{folder.name}: incomplete replay set')
    print(f"{folder.name}: {scores['race_wins']}/{len(records)} race wins; {games} refereed finishes, {turns} turns.")


def calibration():
    import numpy as np
    from calibrate_weights import score_values
    data=ROOT/'data/calibration'
    with ZipFile(data/'probe_arrays.zip') as z:
        native=z.read('compatible_same_inputs.out')
        tuned=z.read('gain_on_same_inputs.out')
        donor=z.read('donor_same_inputs.out')
    meta=read(RESEARCH/'weight_integrity.json')
    if native!=donor or sha256(native).hexdigest()!=meta['native_output_sha256']:
        raise SystemExit('Matched-input donor and native outputs differ.')
    original=np.frombuffer(native,dtype='<f4').reshape(-1,33)
    adjusted=np.frombuffer(tuned,dtype='<f4').reshape(-1,33)
    if not np.array_equal(original[:,:32],adjusted[:,:32]):
        raise SystemExit('Changing the value head altered the recorded policy logits.')
    games=read(data/'labels.json')
    for scale in (.75,.90,1.,1.1,1.25):
        metric=score_values(original[:,32],games,scale)
        print(scale,json.dumps(metric))


def fresh(args):
    if args.panel:
        fixtures=[tuple(f) for f in read(RESULTS/'study.json')['fixtures']]
    else:
        fixtures=[(s,seat) for s in (args.seed or [856007198]) for seat in (0,1)]
    BIN.mkdir(parents=True,exist_ok=True)
    runs=BIN/'fresh'
    runs.mkdir(exist_ok=True)
    import tempfile
    folder=Path(tempfile.mkdtemp(prefix='series-',dir=runs))
    print('New output directory',folder,flush=True)
    rows=[]
    if args.action=='resident':
        if os.name!='nt':
            raise SystemExit('The in-memory worker uses the Windows DLL ABI. Use the race command for native processes.')
        if not (BIN/'resident/build.json').exists():
            referee()
            command(sys.executable,RESEARCH/'resident/build.py','--gcc',tool('g++'),'--go',tool('go'),'--opponent',V100)
        sys.path.insert(0,str(RESEARCH/'resident'))
        from client import Worker,play
        with Worker() as worker:
            for seed,seat in fixtures:
                rows.append(play(worker,seed,seat,args.arm,folder))
                (folder/'matches.json').write_bytes(json.dumps(rows,indent=2).encode())
    else:
        from match import play
        referee()
        candidate,opponent=folder/('candidate'+EXT),folder/('opponent'+EXT)
        compile_bot(args.candidate.resolve(),candidate)
        compile_bot(args.opponent.resolve(),opponent)
        for seed,seat in fixtures:
            rows.append(play(REF,candidate,opponent,seed,seat,75,replay_dir=folder))
            (folder/'matches.json').write_bytes(json.dumps(rows,indent=2).encode())
    print(json.dumps(score(rows,fixtures),indent=2))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    sub.add_parser('rebuild',help='Regenerate V101 from both original snapshots, compare bytes and compile.')
    audit=sub.add_parser('replay',help='Replay saved commands using a newly built Go referee.')
    audit.add_argument('--history',action='store_true',help='Also include the previous V90, V100 and pilot series.')
    sub.add_parser('calibration',help='Recompute value gain metrics from archived probe outputs (requires NumPy).')
    for name in ('race','resident'):
        run=sub.add_parser(name,help='Run new local games, saving them under bin/v90challenge/fresh/.')
        choice=run.add_mutually_exclusive_group()
        choice.add_argument('--seed',type=int,action='append',help='Run both seats on this seed; repeat for more seeds.')
        choice.add_argument('--panel',action='store_true',help='Use the exact 50 archived fixtures.')
        if name=='resident':
            run.add_argument('--arm',choices=['v90_control','direct','native','gain125'],default='gain125')
        else:
            run.add_argument('--candidate',type=Path,default=FINAL)
            run.add_argument('--opponent',type=Path,default=V100)
    args=parser.parse_args()
    if args.action=='rebuild':
        rebuild()
    elif args.action=='replay':
        referee()
        for arm in read(RESULTS/'study.json')['arms']:
            archived_series(RESULTS/arm)
        if args.history:
            for name in ('guarded_v90','v100_first50','weights_direct50'):
                archived_series(RESEARCH/name)
    elif args.action=='calibration':
        calibration()
    else:
        fresh(args)


if __name__=='__main__':
    main()
