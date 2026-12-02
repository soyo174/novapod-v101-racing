"""Finish the paired V100 weight study in RAM, using the same runner for every arm of each map."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack
import json
from queue import Queue
import shutil
import sys
from zipfile import ZipFile
from client import BIN, HERE, Worker, play

sys.path.insert(0,str(HERE.parent))
from paired_gate import digest, exclusive, score, write
from verify_series import analyze
from weight_study import ARMS, freeze
from summarize_weights import summarize

OUT = HERE.parent/'resident_results'
OLD = HERE.parent/'weight_study_results'
REPLAYS = BIN/'replays'


def read(path):
    return json.loads(path.read_bytes())


def prepare():
    old=read(OLD/'study.json')
    fixtures=[tuple(f) for f in old['fixtures']]
    build=read(BIN/'build.json')
    ref=BIN.parent/'referee.exe'
    if read(OUT/'referee_parity.json')['worker_sha256']!=digest(BIN/'worker.exe'):
        raise ValueError('Recheck this worker against the reference referee')
    if set(read(OUT/'bots_parity.json')) != set(build['strategies']):
        raise ValueError('Strategy parity incomplete')
    for name,source in build['strategies'].items():
        if digest(BIN/(name+'.dll'))!=source['dll']:
            raise ValueError(f'Strategy identity mismatch in {name}')
    if build['reference_referee']!=digest(ref):
        raise ValueError('Reference referee changed')
    by_arm={n:{(r['seed'],r['seat']):r for r in read(OLD/n/'matches.json')} for n in ARMS}
    # Only take a complete consecutive prefix of whole maps where every arm played both seats.
    prefix=[]
    for i in range(0,len(fixtures),2):
        pair=fixtures[i:i+2]
        if not all(f in a for a in by_arm.values() for f in pair):
            break
        prefix.extend(pair)
    regular=set(prefix)
    meta=dict(arms={},fixtures=old['fixtures'],per_arm=len(fixtures),workers=2,
              first_ms=1000,turn_ms=75,resident_build=build,
              process_fixtures=prefix,resident_fixtures=fixtures[len(prefix):],
              unpaired_old_rows={n:[f for f in a if f not in regular] for n,a in by_arm.items()},
              schedule='Common completed two-seat maps before the switch, then simultaneous in-process decisions on every remaining map.',
              weight_selection='All four racers and the gain had already been frozen before either match batch.')
    scores={}
    for name in ARMS:
        previous=read(OLD/name/'frozen.json')
        deps=previous['files']
        if (build['strategies'][name]['source']!=deps['source'] or
            build['strategies']['v100']['source']!=deps['target_source']):
            raise ValueError(f'Source changed in {name}')
        ids=dict(deps,resident_candidate=build['strategies'][name]['dll'],
                 resident_opponent=build['strategies']['v100']['dll'],resident_worker=build['worker'])
        meta['arms'][name]=ids
        dest=OUT/name
        dest.mkdir(exist_ok=True)
        logs=REPLAYS/name
        logs.mkdir(parents=True,exist_ok=True)
        freeze(dest/'frozen.json',dict(previous,phase='process_then_resident_weights',files=ids,
                                       common_process_fixtures=len(prefix),resident_fixtures=len(fixtures)-len(prefix)))
        path=dest/'matches.json'
        rows=read(path) if path.exists() else []
        recorded={(r['seed'],r['seat']):r for r in rows}
        if len(recorded)!=len(rows) or not set(recorded)<=set(fixtures):
            raise ValueError(f'Duplicate or unknown fixture in {name}')
        for f in prefix:
            row=dict(by_arm[name][f],execution_mode='process')
            if f in recorded and recorded[f]!=row:
                raise ValueError(f'Changed historical row in {name}')
            if f not in recorded:
                rows.append(row)
            if row['end']=='referee':
                filename=f'{f[0]}-{f[1]}.json'
                original=BIN.parent/'weight_study_replays'/name/filename
                dst=logs/filename
                if original.is_file():
                    if dst.exists() and digest(dst)!=digest(original):
                        raise ValueError(f'Inconsistent pre-switch replay {filename}')
                    if not dst.exists():
                        shutil.copyfile(original,dst)
                elif not dst.exists():
                    # The completed study carries each original log in its verified archive.
                    with ZipFile(dest/'replays.zip') as archive:
                        dst.write_bytes(archive.read(filename))
        scores[name]=rows
        write(path,rows)
        write(dest/'score.json',score(rows,fixtures))
    freeze(OUT/'study.json',json.loads(json.dumps(meta)))
    return fixtures,scores


def main():
    OUT.mkdir(exist_ok=True)
    with exclusive(BIN/'weight_study.lock'):
        fixtures,reports=prepare()
        done={(n,r['seed'],r['seat']) for n,rows in reports.items() for r in rows}
        # Put the tuned and unmodified native models close together in the schedule.
        names=['gain125','native','direct','v90_control']
        jobs=[]
        for i,(seed,seat) in enumerate(fixtures):
            rotation=i%len(names)
            for n in names[rotation:]+names[:rotation]:
                if (n,seed,seat) not in done:
                    jobs.append((n,seed,seat))
        available=Queue()
        def run(job):
            name,seed,seat=job
            worker=available.get()
            try:
                return play(worker,seed,seat,name,REPLAYS/name)
            finally:
                available.put(worker)
        print(f'{len(done)} existing fixtures, {len(jobs)} resident races scheduled',flush=True)
        with ExitStack() as stack:
            for _ in range(2):
                available.put(stack.enter_context(Worker()))
            with ThreadPoolExecutor(2) as pool:
                pending={pool.submit(run,j):j for j in jobs}
                for future in as_completed(pending):
                    name,seed,seat=pending[future]
                    row=future.result()
                    if row['seed']!=seed or row['seat']!=seat:
                        raise ValueError('Wrong returned fixture')
                    reports[name].append(row)
                    write(OUT/name/'matches.json',reports[name])
                    current=score(reports[name],fixtures)
                    write(OUT/name/'score.json',current)
                    print(sum(map(len,reports.values())),name,current['race_wins'],current['played'],
                          row['end'],row['turns'],flush=True)
        for n in names:
            write(OUT/n/'audit.json',analyze(OUT/n,REPLAYS/n,BIN.parent/'referee.exe'))
        result=summarize(OUT)
        for name,rows in reports.items():
            for mode in ('process','resident'):
                group=[r for r in rows if r['execution_mode']==mode]
                result['arms'][name][mode]=score(group,[(r['seed'],r['seat']) for r in group])
        write(OUT/'comparison.json',result)


if __name__=='__main__':
    main()
