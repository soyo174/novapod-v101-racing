"""Calibrate V105.1's value projection without using either benchmark opponent."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

from fit import HERE, build, extract, fit_one, metrics, np
from train_responses import capture, split_games, store


BASE='e1426e9334f269832d49500f18adb9ede30b85d506941cbe2602c43b2116115e'
BENCHMARKS={
    'e19a315c6d9c409c414a2727bd9d2ce6a954bda3e9f1d8fe7de9f5fa5017bbc6',
    '61c33a1d875141616eb6a2b5ce1ce10799b1d3ef821401c1e9f9d34269359641',
}
METHODS=('native','gain','gain_eta','ridge_1.5','ridge_0.5','ridge_0.15')


def quantize(weights):
    scale=np.float32(1.06)
    words=(np.asarray(weights)/scale).astype('f4').view('u4')
    rounded=((words+8192)>>14<<14).astype('u4').view('f4')
    return (scale*rounded).astype(float)


def arrays(games,priority):
    y=np.empty(len(priority))
    labels=np.empty(len(y),dtype='U64')
    maps=np.empty(len(y),dtype='U64')
    weight=np.zeros(len(y))
    groups=defaultdict(list)
    for race in games:
        groups[race['domain'],race['group']].append(race)
    for (_,track),races in groups.items():
        for race in races:
            part=slice(race['start'],race['start']+race['size'])
            y[part]=.5 if race['winner']<0 else np.arange(race['size'])%2==race['winner']
            labels[part]=race['domain']
            maps[part]=track
            weight[part]=priority[part]/(priority[part].sum()*len(races))
    for label in set(labels):
        mask=labels==label
        weight[mask]/=weight[mask].sum()
    return y,labels,maps,weight


def train(x,native,games,priority,fit_maps,validation_maps):
    y,labels,maps,weights=arrays(games,priority)
    fit=np.isin(maps,fit_maps)
    test=np.isin(maps,validation_maps)
    domain_cv={}
    cv={method:[] for method in METHODS}

    for domain in sorted(set(labels)):
        losses={method:[] for method in METHODS}
        for fold in range(3):
            reserved=np.isin(maps,fit_maps[fold::3])
            outside=fit & ~reserved & (labels!=domain)
            validation=reserved & (labels==domain)
            if not outside.any() or not validation.any():
                continue
            for method in METHODS:
                trained=fit_one(method,x[outside],y[outside],weights[outside],native)
                if method!='native':
                    trained=quantize(trained)
                losses[method].append(metrics(x[validation],y[validation],weights[validation],trained)['log_loss'])
        if not losses['native']:
            raise ValueError(f'Missing cross-validation data for {domain}')
        domain_cv[domain]={name:float(np.mean(rows)) for name,rows in losses.items()}
        for name,value in domain_cv[domain].items():
            cv[name].append(value)

    average={name:float(np.mean(v)) for name,v in cv.items()}
    choice=min(average,key=average.get)
    if average['native']<=average[choice]+.001:
        choice='native'
    weights_out=fit_one(choice,x[fit],y[fit],weights[fit],native)
    if choice!='native':
        weights_out=quantize(weights_out)
    domains={}
    for domain in sorted(set(labels)):
        validation=test & (labels==domain)
        domains[domain]=dict(native=metrics(x[validation],y[validation],weights[validation],native),
                             learned=metrics(x[validation],y[validation],weights[validation],weights_out))
    return dict(choice=choice,cross_opponent_log_loss=average,folds_by_domain=domain_cv,heldout=domains,
                native=native.tolist(),learned=weights_out.tolist(),positions=len(y),
                train_maps=fit_maps,validation_maps=validation_maps)


def check_inputs(source,folders):
    if sha256(source.read_bytes()).hexdigest()!=BASE:
        raise ValueError('Expected the exact V105.1 submission')
    for folder in folders:
        manifest=folder/'manifest.json'
        if manifest.is_file():
            jobs=json.loads(manifest.read_bytes())
            identities={jobs.get(role,{}).get('source') for role in ('candidate','opponent')}
            identities.update(jobs.get(role+'_source') for role in ('candidate','opponent'))
            if identities & BENCHMARKS:
                raise ValueError(f'{folder} contains a frozen benchmark opponent')


def main(a):
    check_inputs(a.source,a.folders)
    a.output.mkdir(parents=True,exist_ok=True)
    worlds,games,priority=capture(a.referee.resolve(),a.folders)
    fit,validation=split_games(games)
    store(a.output/'split.json',dict(training=fit,validation=validation,games=games))
    exe=a.output/'v105-probe.exe'
    original=a.source.read_text('utf8')
    build('#define main replay_main\n'+original+'\n#undef main\n'+(HERE/'v105_probe.cpp').read_text('utf8'),
          exe,a.compiler)
    matrix,native=extract(exe,worlds,a.output/'features.f32',games)
    result=train(matrix,native,games,priority,fit,validation)
    result.update(source=BASE,game_count=len(games))
    store(a.output/'weights.json',result)
    print(result['choice'],result['cross_opponent_log_loss'],flush=True)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ('source','referee','output'):
        cli.add_argument(name,type=Path)
    cli.add_argument('folders',nargs='+',type=Path)
    cli.add_argument('--compiler',default='g++')
    main(cli.parse_args())
