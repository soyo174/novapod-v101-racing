"""Fit a response value correction from multiple opponents and map-disjoint replays."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from fit import HERE, build, extract, fit_one, metrics, np


def load(path):
    return json.loads(path.read_bytes())


def store(path, value):
    path.write_text(json.dumps(value, indent=2)+'\n','utf8')


def power(value):
    if value=='SHIELD':
        return -1
    if value=='BOOST':
        return -2
    return int(value)


def load_races(folder):
    matches=folder/'matches.jsonl'
    if matches.exists():
        for line in matches.read_bytes().splitlines():
            row=json.loads(line)
            if row['end']!='referee':
                continue
            src=folder/'games'/f"{row['seed']}-{row['seat']}.json"
            log=load(src)
            winner=-1 if row['draw'] else row['seat'] if row['won'] else 1-row['seat']
            yield src,row['seed'],log['map'],log['actions'],winner
        return
    for src in sorted(folder.glob('*.json')):
        log=load(src)
        game=log.get('log',log)
        if 'frames' not in game:
            continue
        if any('Timeout: the program' in r.get('referee','') for r in game['frames']):
            continue
        opts=dict(s.split('=',1) for s in game['game_options'].splitlines() if '=' in s)
        moves=[[],[]]
        for row in game['frames']:
            if row.get('agent') not in (0,1) or not row.get('stdout'):
                continue
            commands=[]
            for line in row['stdout'].splitlines():
                x,y,p,*_=line.split()
                commands.append([int(x),int(y),power(p)])
            if len(commands)!=2:
                raise ValueError(f'Missing team instructions in {src}')
            moves[row['agent']].append(commands)
        scores=game['scores']
        winner=-1 if scores[0]==scores[1] else int(scores[1]>scores[0])
        yield src,int(opts['seed']),list(map(int,opts['map'].split())),[a+b for a,b in zip(*moves)],winner


def reconstruct(ref, coordinates, actions, winner):
    lines=['###Validate',str(len(coordinates)//2)]
    lines.extend(f'{x} {y}' for x,y in zip(coordinates[::2],coordinates[1::2]))
    for frame in actions:
        lines.extend(f'{x} {y} '+{-2:'BOOST',-1:'SHIELD'}.get(p,str(p)) for x,y,p in frame)
    proc=subprocess.run([ref],input=('\n'.join(lines)+'\n').encode(),capture_output=True,check=True,timeout=25)
    raw=proc.stdout.splitlines()
    turn_inputs=[]
    for i,line in enumerate(raw):
        if line.startswith(b'###Output 0 '):
            turn_inputs.append([list(map(int,s.split())) for s in raw[i-4:i]])
    stop=next(line for line in reversed(raw) if line.startswith(b'###End ')).split()
    if len(turn_inputs)!=len(actions) or int(stop[1])!=winner:
        raise ValueError('Replay disagrees with the recorded result')
    return turn_inputs


def world_rows(states, actions, count):
    passed=[0]*4
    last=[1]*4
    shield=[0]*4
    boost=[1]*4
    timer=[100,100]
    emitted=[]
    priority=[]
    for t,(pods,commands) in enumerate(zip(states,actions)):
        advanced=[False,False]
        for i,p in enumerate(pods):
            if p[5]!=last[i]:
                passed[i]+=1
                last[i]=p[5]
                advanced[i//2]=True
        if t:
            timer=[100 if advanced[s] else timer[s]-1 for s in (0,1)]
        if t>=3 and t%3==0:
            fields=[t,*timer]
            for i,p in enumerate(pods):
                fields.extend([*p,passed[i],shield[i],boost[i]])
            emitted.append(' '.join(map(str,fields)))
            current=max(passed)
            priority.append(1.6 if 2<=current<=7 else .40 if current>=3*count-2 else 1.)
        for i,(_,_,p) in enumerate(commands):
            shield[i]=3 if p==-1 else max(0,shield[i]-1)
            if p==-2:
                boost[i]=0
    return emitted,priority


def capture(ref, folders):
    worlds=[]
    games=[]
    priorities=[]
    start=0
    for folder in folders:
        for src,seed,coords,actions,winner in load_races(folder):
            try:
                states=reconstruct(ref,coords,actions,winner)
            except ValueError as error:
                print(f'Skipped {src.name}: {error}',flush=True)
                continue
            rows,importance=world_rows(states,actions,len(coords)//2)
            worlds.extend([f'{len(coords)//2} 3',' '.join(map(str,coords)),str(len(rows)),*rows])
            group=sha256(json.dumps(coords).encode()).hexdigest()
            games.append(dict(file=src.name,sha256=sha256(src.read_bytes()).hexdigest(),
                domain=folder.name,seed=seed,group=group,start=start,size=2*len(rows),winner=winner))
            for w in importance:
                priorities.extend([w,w])
            start+=2*len(rows)
    return ('\n'.join(worlds)+'\n').encode(),games,np.array(priorities)


def split_games(games):
    maps=defaultdict(set)
    for game in games:
        maps[game['domain']].add(game['group'])
    order=lambda g:sha256(('response-holdout-dec03/'+g).encode()).hexdigest()
    test=set()
    for groups in maps.values():
        test.update(sorted(groups,key=order)[:max(2,len(groups)//4)])
    train=set.union(*maps.values())-test
    if min(len(train),len(test))<8 or any(not (s & train and s & test) for s in maps.values()):
        raise ValueError('Too few disjoint maps across opponent groups')
    return sorted(train,key=order),sorted(test,key=order)


def train(x, native, games, priority, train_maps, test_maps):
    n=len(x)
    y=np.empty(n)
    w=np.empty(n)
    group=np.empty(n,dtype='U64')
    game_freq=Counter(g['group'] for g in games)
    domains=np.empty(n,dtype='U64')
    for g in games:
        use=slice(g['start'],g['start']+g['size'])
        y[use]=.5 if g['winner']<0 else np.arange(g['size'])%2==g['winner']
        w[use]=priority[use]/(sum(priority[use])*game_freq[g['group']])
        group[use]=g['group']
        domains[use]=g['domain']
    options=['native','gain','gain_eta','ridge_1.5','ridge_0.5','ridge_0.15']
    cv={k:[] for k in options}
    known=np.isin(group,train_maps)
    for fold in range(5):
        validate=np.isin(group,train_maps[fold::5])
        fit=known & ~validate
        for name in options:
            centre=fit_one(name,x[fit],y[fit],w[fit],native)
            cv[name].append(metrics(x[validate],y[validate],w[validate],centre)['log_loss'])
    means={k:sum(losses)/len(losses) for k,losses in cv.items()}
    best=min(means.values())
    selected=next(k for k in options if means[k]<=best+.001)
    learned=fit_one(selected,x[known],y[known],w[known],native)
    # Integer residuals keep the generated source small. Evaluate the actual
    # quantized coefficients in the independent set.
    quantized=np.rint((learned-native)*8192).astype('i8')
    if abs(quantized).max()>32767:
        raise ValueError('Residual does not fit the trained projection')
    actual=native+quantized/8192
    validation=np.isin(group,test_maps)
    result=dict(choice=selected,cv=means,fold_loss=cv,positions=n,delta_q13=quantized.tolist(),
        native=native.tolist(),quantized_coefficients=actual.tolist(),
        heldout=dict(native=metrics(x[validation],y[validation],w[validation],native),
                     learned=metrics(x[validation],y[validation],w[validation],actual)),
        domains={})
    for domain in sorted(set(domains)):
        part=validation & (domains==domain)
        result['domains'][domain]=dict(positions=int(part.sum()),maps=len(set(group[part])),
            native=metrics(x[part],y[part],w[part],native),
            learned=metrics(x[part],y[part],w[part],actual))
    return result


def main(a):
    a.output.mkdir(parents=True,exist_ok=True)
    worlds,games,priority=capture(a.referee.resolve(),a.folders)
    train_maps,test_maps=split_games(games)
    store(a.output/'split.json',dict(training_maps=train_maps,heldout_maps=test_maps,games=games))
    source=a.source.read_text('utf8')
    probe=a.output/'probe.exe'
    build('#define SB_NO_MAIN\n'+source+'\n'+(HERE/'probe.cpp').read_text('utf8'),probe,a.compiler)
    x,native=extract(probe,worlds,a.output/'features.f32',games)
    result=train(x,native,games,priority,train_maps,test_maps)
    result.update(games=len(games),training_maps=len(train_maps),heldout_maps=len(test_maps),
                  backbone_sha256=sha256(a.source.read_bytes()).hexdigest())
    store(a.output/'learned-response.json',result)
    print(json.dumps({k:result[k]for k in ('choice','games','positions','training_maps','heldout_maps','heldout','domains')},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('referee',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('folders',nargs='+',type=Path)
    p.add_argument('--compiler',default='g++')
    main(p.parse_args())
