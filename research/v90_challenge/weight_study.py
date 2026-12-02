"""Interleave four frozen racers against original V100 on identical maps, seats and clocks."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import subprocess
from time import perf_counter

from paired_gate import HERE, ROOT, digest, exclusive, play_one, score, write
from terminal_regression import transcript
from verify_series import analyze

ARMS = {
    'v90_control': ('novapod_v90_joint_response.cpp', 'joint_response.exe'),
    'direct': ('novapod_joint_response_v100_weights.cpp', 'joint_v100_weights.exe'),
    'native': ('novapod_joint_response_v100_native.cpp', 'joint_v100_native.exe'),
    'gain125': ('novapod_joint_response_v100_gain125.cpp', 'joint_v100_gain125.exe'),
}


def freeze(path, value):
    if path.exists() and json.loads(path.read_bytes()) != value:
        raise ValueError(f'Frozen experiment identity differs: {path}')
    if not path.exists(): write(path,value)


def warm(executables, referee):
    # Each executable receives one identical development observation in a separate
    # process. Scored games always start fresh and retain their full input deadlines.
    data=transcript(referee).splitlines(keepends=True)
    first=b''.join(data[:2+int(data[1])+4]); results={}
    for label, exe in executables.items():
        start=perf_counter(); proc=subprocess.run([str(exe)],input=first,capture_output=True,check=True,timeout=12)
        if len(proc.stdout.splitlines())!=2: raise ValueError(f'Invalid first-turn response from {label}')
        results[label]=round((perf_counter()-start)*1000,2)
    return results


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('artifacts','out','replays'): p.add_argument(arg,type=Path)
    p.add_argument('--jobs',type=int,choices=(1,2),default=2)
    args=p.parse_args(); art=args.artifacts.resolve(); out=args.out.resolve(); replays=args.replays.resolve()
    out.mkdir(parents=True,exist_ok=True); replays.mkdir(parents=True,exist_ok=True)
    with exclusive(out/'.study.lock'):
        baseline=json.loads((HERE/'v100_first50/frozen.json').read_bytes()); ref=art/'referee.exe'; foe=art/'v100.exe'
        if digest(ref)!=baseline['files']['referee'] or digest(foe)!=baseline['files']['opponent']:
            p.error('Referee or V100 differs from original first 50 games')
        fixtures=[tuple(f) for f in baseline['fixtures']]; names=list(ARMS)
        jobs=[]; reports={}; exes={}; hashes={}
        for name,(source_name,exe_name) in ARMS.items():
            src=ROOT/'versions'/source_name;exe=art/exe_name;exes[name]=exe
            files=dict(baseline['files'],source=digest(src),candidate=digest(exe));hashes[name]=files
            units=len(src.read_text(encoding='utf8').encode('utf-16-le'))//2
            if units>100000: p.error(f'Source exceeds the limit in {name}')
            arm=out/name; arm.mkdir(exist_ok=True); (replays/name).mkdir(exist_ok=True)
            identity={k:baseline[k] for k in ('panel','fixtures','referee_source','manager','first_ms','turn_ms','cores')}
            identity.update(phase='weight_study',files=files,units=units,jobs=args.jobs,gate_runner=digest(Path(__file__)))
            freeze(arm/'frozen.json',identity)
            path=arm/'matches.json'; reports[name]=json.loads(path.read_bytes()) if path.exists() else []
            keys={(r['seed'],r['seat']) for r in reports[name]}
            if len(keys)!=len(reports[name]) or not keys<=set(fixtures): p.error('Invalid recorded fixture')
            write(arm/'score.json', score(reports[name],fixtures))
        if hashes['v90_control']['source']!=baseline['files']['source'] or hashes['v90_control']['candidate']!=baseline['files']['candidate']:
            p.error('Control source or binary differs from the historical 34/50')
        done={(name,row['seed'],row['seat']) for name,rows in reports.items() for row in rows}
        for i,(seed,seat) in enumerate(fixtures):
            rotation=i%len(names)
            for name in names[rotation:]+names[:rotation]:
                if (name,seed,seat) not in done: jobs.append((name,seed,seat))
        freeze(out/'study.json',dict(arms=hashes,per_arm=len(fixtures),fixtures=baseline['fixtures'],workers=args.jobs,
               order='For each fixed seed/seat, rotate the order of the four arms by fixture index.',
               scoring='All fixtures are counted. Program forfeits are not race wins. No selective replays.',
               tuning='Only the final value projection weights, bias and progress skip are scaled by 1.25 in gain125.'))
        if not (out/'first_turn_smoke_ms.json').exists():
            write(out/'first_turn_smoke_ms.json',warm(dict(exes,opponent=foe),ref))
        with ThreadPoolExecutor(args.jobs) as pool:
            pending={pool.submit(play_one,ref,exes[name],foe,replays/name,seed,seat):(name,seed,seat)
                     for name,seed,seat in jobs}
            for future in as_completed(pending):
                name,seed,seat=pending[future]; row=future.result()
                if (row['seed'],row['seat'])!=(seed,seat): raise ValueError('Unexpected returned fixture')
                reports[name].append(row); arm=out/name; write(arm/'matches.json',reports[name]); current=score(reports[name],fixtures)
                write(arm/'score.json',current)
                print(sum(map(len,reports.values())), '/',len(fixtures)*len(names),name,current['race_wins'],'/',current['played'],flush=True)
        for name in names:
            audit=analyze(out/name,replays/name,ref)
            write(out/name/'audit.json',audit)


if __name__=='__main__':
    main()
