"""Time full live games under the unchanged clocks, normalizing by actual completed turns."""
import json
import sys
from time import perf_counter
from client import BIN, HERE, Worker, play as resident_play

sys.path.insert(0, str(HERE.parent))
from paired_gate import play as process_play, write


def main():
    out=HERE.parent/'resident_results'
    out.mkdir(exist_ok=True)
    panel=json.loads((HERE.parent/'panel_guarded.json').read_bytes())
    fixtures=[(r['seed'],i) for i,r in enumerate(panel['development'][:2])]
    results=[]
    with Worker() as worker:
        for i,(seed,seat) in enumerate(fixtures):
            order=['process','resident'] if i==0 else ['resident','process']
            for mode in order:
                start=perf_counter()
                if mode=='process':
                    r=process_play(BIN.parent/'referee.exe',BIN.parent/'joint_v100_gain125.exe',
                                   BIN.parent/'v100.exe',seed,seat,75)
                else:
                    r=resident_play(worker,seed,seat,'gain125')
                elapsed=perf_counter()-start
                row=dict(mode=mode,seed=seed,seat=seat,turns=r['turns'],end=r['end'],
                         reason=r.get('reason'),seconds=elapsed,
                         ms_per_turn=1000*elapsed/r['turns'] if r['turns'] else None)
                results.append(row)
                print(row,flush=True)
    totals={}
    for mode in ('process','resident'):
        valid=[r for r in results if r['mode']==mode and r['end']=='referee']
        totals[mode]=dict(games=len(valid),turns=sum(r['turns'] for r in valid),
                          seconds=sum(r['seconds'] for r in valid))
        t=totals[mode]
        t['ms_per_turn']=1000*t['seconds']/t['turns'] if t['turns'] else None
    speed=(totals['process']['ms_per_turn']/totals['resident']['ms_per_turn']
           if all(t['ms_per_turn'] for t in totals.values()) else None)
    write(out/'benchmark.json',dict(fixtures=results,totals=totals,live_turn_speedup=speed,
          first_ms=1000,turn_ms=75,comparison='One complete race at a time on both runners.'))


if __name__=='__main__':
    main()
