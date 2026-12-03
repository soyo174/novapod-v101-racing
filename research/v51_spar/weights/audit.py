"""Verify the generated C++ phase switch and report map-clustered predictive uncertainty."""
from argparse import ArgumentParser
import json
from pathlib import Path
import subprocess

from fit import HERE, ROOT, GOLDEN, build, learning_data, metrics, np, platform_worlds, save


def paired_metrics(binary, games, native, adjusted):
    rows=np.fromfile(binary,dtype='<f4').astype(float).reshape(-1,len(native)+1)
    x=np.column_stack((np.ones(len(rows)),rows[:,1],rows[:,3:]))
    y,w,seeds=learning_data(x,games)
    scores=[]
    turn=np.zeros(len(rows),dtype=int)
    for game in games:
        start,n=game['start'],game['size']
        turn[start:start+n]=3*(np.arange(n)//2)
    split=np.isin(seeds,[g['seed'] for g in games if g['split'] in ('validation','platform')])
    for seed in sorted({g['seed'] for g in games if g['split'] in ('validation','platform')}):
        use=seeds==seed
        scores.append(metrics(x[use],y[use],w[use],adjusted)['log_loss']-
                      metrics(x[use],y[use],w[use],native)['log_loss'])
    a=np.array(scores)
    means=np.random.default_rng(40723).choice(a,size=(12000,len(a)),replace=True).mean(axis=1)
    stages={}
    for tag,mask in [('turns_0_to_57',turn<60),('turns_60_to_147',(turn>=60)&(turn<150)),
                     ('turns_150_plus',turn>=150)]:
        mask=split&mask
        if np.any(mask):
            stages[tag]=dict(positions=int(mask.sum()),native=metrics(x[mask],y[mask],w[mask],native),
                             adjusted=metrics(x[mask],y[mask],w[mask],adjusted))
    return dict(maps=len(a),improved_maps=int(np.count_nonzero(a<0)),mean_log_loss_delta=float(a.mean()),
                bootstrap_map_95pct=np.quantile(means,[.025,.975]).tolist(),by_turn=stages)


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('--out',type=Path,required=True);p.add_argument('--compiler',default='g++')
    args=p.parse_args();out=args.out
    fit=json.loads((out/'fit.json').read_bytes())
    probe=out/'reference_probe.exe'
    build('#define SB_NO_MAIN\n'+GOLDEN.read_text('utf8')+'\n'+(HERE/'probe.cpp').read_text('utf8'),probe,args.compiler)
    worlds=(ROOT/'data/calibration/worlds.txt').read_bytes()
    subprocess.run([str(probe.resolve()),'archive-check.f32','reference.bin'],input=worlds,
                   cwd=out,check=True,capture_output=True)
    if (out/'archive-check.f32').read_bytes()!=(out/'archive.f32').read_bytes():
        raise ValueError('Historical feature probes differ')
    checked=out/'check.exe'
    build('#define SB_NO_MAIN\n'+(out/'response_readout.cpp').read_text('utf8')+'\n'+
          (HERE/'verify.cpp').read_text('utf8'),checked,args.compiler)
    run=subprocess.run([str(checked.resolve()),'reference.bin'],cwd=out,check=True,capture_output=True)
    result=dict(source=fit['source'],compiled_switch=json.loads(run.stdout))
    base=np.array(fit['native']);adjusted=np.array(fit['selected_coefficients'])
    games=json.loads((ROOT/'data/calibration/labels.json').read_bytes())
    result['validation']=paired_metrics(out/'archive.f32',games,base,adjusted)
    fixtures=fit.get('platform',{}).get('fixtures',[])
    if fixtures:
        _,extra=platform_worlds([ROOT/'bin/v51-study/online-duel'/(g+'.json') for g in fixtures])
        result['platform']=paired_metrics(out/'platform.f32',extra,base,adjusted)
    save(out/'audit.json',result)
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
