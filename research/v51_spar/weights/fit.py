"""Fit only the V51a scalar value projection on outcome-labelled, map-disjoint games."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
from build import candidate, GOLDEN

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0,str(HERE.parent/'calibration'))
from calibrate import game_trace

os.environ['OPENBLAS_NUM_THREADS']='1'
os.environ['OMP_NUM_THREADS']='1'
try:
    import numpy as np
except ModuleNotFoundError:
    sys.path.insert(0,str(ROOT/'bin/v51-study/weights/deps'))
    import numpy as np

def save(path, x):
    path.write_text(json.dumps(x,indent=2)+'\n','utf8')


def build(cpp, exe, compiler):
    cc = shutil.which(compiler) or str(Path(compiler).resolve())
    env={**os.environ,'PATH':str(Path(cc).parent)+os.pathsep+os.environ.get('PATH','')}
    with tempfile.TemporaryDirectory(dir=exe.parent) as tmp:
        tmp=Path(tmp)
        (tmp/'bot.cpp').write_bytes(cpp.encode())
        subprocess.run([cc,'-std=gnu++17','-O2','-DNDEBUG','-static','-s','bot.cpp','-o','bot.exe'],
                       cwd=tmp,env=env,check=True)
        os.replace(tmp/'bot.exe',exe)


def platform_worlds(paths):
    block,labels=[],[]
    cursor=0
    for path in paths:
        log=json.loads(path.read_bytes()).get('log',{})
        scores=log['scores']
        if any('Timeout: the program' in f.get('referee','') or 'invalid action' in f.get('referee','').lower()
               for f in log['frames']):
            continue
        seed=int(next(line[5:] for line in log['game_options'].splitlines() if line.startswith('seed=')))
        _,info,first=game_trace(str(path)+'#0')
        _,other,second=game_trace(str(path)+'#1')
        if other!=info or abs(len(first)-len(second))>1:
            raise ValueError(f'Desynchronized observations in {path}')
        clock=[100,100]; shield=[0]*4; boost=[1]*4; passed=[0]*4; last=[1]*4
        stage=[]
        for t,((_,a,ma),(_,b,mb)) in enumerate(zip(first,second)):
            if a[:12]!=b[12:] or a[12:]!=b[:12]:
                raise ValueError('The opposing views must describe the same four pods')
            state=[a[j:j+6] for j in range(0,24,6)]
            for seat in (0,1):
                advance=False
                for i in range(2*seat,2*seat+2):
                    if state[i][5]!=last[i]:
                        advance=True; passed[i]+=1;last[i]=state[i][5]
                if t:
                    clock[seat]=100 if advance else clock[seat]-1
            if t%3==0:
                fields=[t,*clock]
                for i,pod in enumerate(state): fields.extend([*pod,passed[i],shield[i],boost[i]])
                stage.append(' '.join(map(str,fields)))
            powers=ma[2::3]+mb[2::3]
            for i,v in enumerate(powers):
                shield[i]=3 if v=='-1' else max(0,shield[i]-1)
                if v=='-2': boost[i]=0
        block.extend([f'{info[1]} {info[0]}',info[2],str(len(stage)),*stage])
        size=len(stage)*2
        winner=-1 if scores[0]==scores[1] else int(scores[1]>scores[0])
        labels.append(dict(seed=seed,game=path.stem,start=cursor,size=size,split='platform',winner=winner))
        cursor+=size
    return ('\n'.join(block)+'\n').encode('ascii'),labels


def extract(exe, worlds, binary, games):
    run=subprocess.run([str(exe.resolve()),binary.name],input=worlds,
        cwd=binary.parent,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
    head=list(map(float,run.stdout.split()))
    dim=int(head[0])
    if len(head)!=dim+3: raise ValueError('Malformed readout weights')
    rows=np.fromfile(binary,dtype='<f4').astype(float).reshape(-1,dim+3)
    if not np.isfinite(rows).all() or len(rows)!=sum(g['size'] for g in games):
        raise ValueError('Invalid inference rows or game labels')
    matrix=np.column_stack((np.ones(len(rows)),rows[:,1],rows[:,3:]))
    base=np.array(head[1:])
    if np.max(np.abs(matrix@base-rows[:,2]))>1.2e-5: raise ValueError('Projection mismatch')
    return matrix,base


def learning_data(matrix,games):
    y=np.zeros(len(matrix));w=np.zeros(len(matrix));seed=np.zeros(len(matrix),dtype='i8')
    freq=Counter(g['seed'] for g in games)
    for g in games:
        take=slice(g['start'],g['start']+g['size'])
        y[take]=.5 if g['winner']==-1 else (np.arange(g['size'])%2==g['winner'])
        w[take]=1/(g['size']*freq[g['seed']])
        seed[take]=g['seed']
    return y,w,seed


def metrics(x,y,w,c):
    z=2*(x@c)
    p=1/(1+np.exp(-np.clip(z,-60,60)))
    return dict(log_loss=float(np.average(np.logaddexp(0,z)-y*z,weights=w)),
                brier=float(np.average((p-y)**2,weights=w)))


def fit_one(kind,x,y,w,native):
    # All residuals start at the native head. Penalties operate in units of
    # one-standard-deviation changes to the logit and all maps receive equal weight.
    w=w/w.sum()
    if kind=='native':return native.copy()
    score=x@native
    use_gain=kind.startswith('gain')
    use_eta=kind.startswith('gain_eta')
    if use_gain:
        basis = native[:,None]
        if use_eta:
            basis=np.column_stack((basis,np.eye(len(native))[:,1]))
        a=x@basis
        penalty=.012
    else:
        basis=np.eye(len(native))
        a=x
        penalty=float(kind.split('_')[-1])
    scale=np.maximum(np.sqrt(np.sum(w[:,None]*a*a,axis=0)),.12)
    a=2*a/scale
    delta=np.zeros(a.shape[1])
    def objective(v):
        z=2*score+a@v
        return np.dot(w,np.logaddexp(0,z)-y*z)+.5*penalty*np.dot(v,v)
    for _ in range(24):
        z=2*score+a@delta
        p=1/(1+np.exp(-np.clip(z,-60,60)))
        grad=a.T@(w*(p-y))+penalty*delta
        h=a.T@((w*p*(1-p))[:,None]*a)+np.eye(len(delta))*penalty
        direction=np.linalg.solve(h,grad)
        previous=objective(delta)
        step=1.
        while step>1e-5 and objective(delta-step*direction)>previous: step*=.5
        delta-=step*direction
        if np.max(np.abs(step*direction))<1e-7:break
    c=native+basis@(delta/scale)
    return c


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out',type=Path,required=True);ap.add_argument('--compiler',default='g++')
    ap.add_argument('--platform',nargs='*',type=Path,default=[])
    args=ap.parse_args()
    out=args.out;out.mkdir(parents=True,exist_ok=True)
    probe=out/'probe.exe'
    build('#define SB_NO_MAIN\n'+GOLDEN.read_text('utf8')+'\n'+(HERE/'probe.cpp').read_text('utf8'),probe,args.compiler)
    folder=ROOT/'data/calibration';games=json.loads((folder/'labels.json').read_bytes())
    x,base=extract(probe,(folder/'worlds.txt').read_bytes(),out/'archive.f32',games)
    y,w,seeds=learning_data(x,games)
    selected_map=sorted({g['seed'] for g in games if g['split']=='selection'})
    held=sorted({g['seed'] for g in games if g['split']=='validation'})
    if set(held)&set(selected_map): raise ValueError('Overlapping map groups')
    methods=['native','gain','gain_eta','ridge_1.5','ridge_0.5','ridge_0.15']
    # Leave one map in five out inside the original training split. Freeze the
    # readout from these folds alone, before scoring either independent dataset.
    pack=lambda a:np.isin(seeds,a)
    fold_score={k:[] for k in methods}
    for i in range(5):
        test=selected_map[i::5]
        tr=pack([s for s in selected_map if s not in test])
        va=pack(test)
        for k in methods:
            c=fit_one(k,x[tr],y[tr],w[tr],base)
            fold_score[k].append(metrics(x[va],y[va],w[va],c)['log_loss'])
    mean={k:statistics.mean(v) for k,v in fold_score.items()}
    best=min(mean,key=mean.get)
    # A smaller head can replace the best one only within 0.002 log loss.
    choice=next(k for k in methods if mean[k]<=mean[best]+.002)
    tr=pack(selected_map);va=pack(held)
    coeff={k:fit_one(k,x[tr],y[tr],w[tr],base) for k in methods}
    report=dict(training_maps=selected_map,validation_maps=held,games=len(games),positions=len(y),
        chosen=choice,selection_cv=mean,fold_loss=fold_score,native=base.tolist(),
        selected_coefficients=coeff[choice].tolist(),
        training={k:metrics(x[tr],y[tr],w[tr],c) for k,c in coeff.items()},
        validation={k:metrics(x[va],y[va],w[va],c) for k,c in coeff.items()})
    if args.platform:
        raw,extra=platform_worlds(args.platform)
        if {g['seed'] for g in extra}&set(held+selected_map): raise ValueError('Overlapping external maps')
        ex,external_base=extract(probe,raw,out/'platform.f32',extra)
        if not np.array_equal(base,external_base): raise ValueError('Changed projection')
        ey,ew,_=learning_data(ex,extra)
        report['platform']=dict(games=len(extra),maps=len({g['seed'] for g in extra}),positions=len(ey),
            fixtures=[g['game'] for g in extra], native=metrics(ex,ey,ew,base),
            adjusted=metrics(ex,ey,ew,coeff[choice]))
    source=candidate(coeff[choice]);p=out/'response_readout.cpp';p.write_bytes(source.encode())
    report.update(source=sha256(p.read_bytes()).hexdigest(),units=len(source.encode('utf-16-le'))//2)
    save(out/'fit.json',report)
    build(source,out/'response_readout.exe',args.compiler)
    print(json.dumps({k:report.get(k) for k in ['chosen','units','selection_cv','validation','platform','source']},indent=2))


if __name__=='__main__':main()
