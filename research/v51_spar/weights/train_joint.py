"""Distill V6's joint-action dependence beyond its individual-pod priors."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
import subprocess

from fit import HERE, build, np
from train_responses import capture, split_games, store


KEEP=[0,1,2,3,5,6,7]
MIRROR=[2,1,0,4,3,5,6]


def softmax(x):
    v=np.exp(x-np.max(x,axis=1,keepdims=True))
    return v/v.sum(axis=1,keepdims=True)


def train(prior, teacher, weights, regularization):
    count=prior.shape[1]
    scores=np.zeros(count)
    weights=weights/weights.sum()
    bias=np.where(prior>0,np.log(np.maximum(prior,1e-30)),-1e20)
    for _ in range(20):
        p=softmax(bias+scores)
        mean=weights@p
        residual=weights@(p-teacher)+regularization*scores
        jacobian=np.diag(mean+regularization)-(p.T@(p*weights[:,None]))
        change=np.linalg.solve(jacobian,residual)
        scores-=change
        if abs(change).max()<1e-7:
            break
    matrix=scores.reshape(7,7)
    symmetric=(matrix+matrix[np.ix_(MIRROR,MIRROR)])*.5
    return symmetric.reshape(-1)


def loss(prior, teacher, weights, delta):
    x=np.where(prior>0,np.log(np.maximum(prior,1e-30)),-1e20)+delta
    return float(np.average(-(teacher*np.log(np.maximum(1e-30,softmax(x)))).sum(axis=1),weights=weights))


def main(a):
    a.output.mkdir(exist_ok=True,parents=True)
    worlds,races,priority=capture(a.referee.resolve(),a.folders)
    training,heldout=split_games(races)
    store(a.output/'split.json',dict(training_maps=training,heldout_maps=heldout,games=races))
    original=a.teacher.read_text('utf-8-sig')
    if sha256(a.teacher.read_bytes()).hexdigest()!='61c33a1d875141616eb6a2b5ce1ce10799b1d3ef821401c1e9f9d34269359641':
        raise ValueError('The expected V6 joint-policy reference has changed')
    macros=set(re.findall(r'^#define\s+(\w+)',original,re.M))
    undefs='\n'.join('#undef '+m for m in sorted(macros|{'main'}))
    exe=a.output/'joint-probe.exe'
    build('#define main reference_main\n'+original+'\n'+undefs+'\n'+(HERE/'joint_probe.cpp').read_text('utf8'),
          exe,a.compiler)
    features=a.output/'teacher.f32'
    subprocess.run([exe.resolve(),features.name],input=worlds,cwd=a.output,check=True)
    raw=np.fromfile(features,dtype='<f4').astype(float).reshape(-1,50)
    if len(raw)!=len(priority) or not np.isfinite(raw).all():
        raise ValueError('Unexpected policy data')
    teacher=softmax(raw[:,1:])
    matrix=teacher.reshape(-1,7,7)
    independent=(matrix.sum(axis=2)[:,:,None]*matrix.sum(axis=1)[:,None,:]).reshape(-1,49)
    weights=np.empty(len(raw))
    group=np.empty(len(raw),dtype='U64')
    repeats=Counter(g['group'] for g in races)
    for g in races:
        take=slice(g['start'],g['start']+g['size'])
        weights[take]=priority[take]/(sum(priority[take])*repeats[g['group']])
        group[take]=g['group']
    contexts={}
    for contact in (0,1):
        scope=raw[:,0]==contact
        prior=[.04,.12,.32]
        cv={rate:[] for rate in prior}
        known=scope & np.isin(group,training)
        for i in range(5):
            validate=scope & np.isin(group,training[i::5])
            use=known & ~validate
            for rate in prior:
                delta=train(independent[use],teacher[use],weights[use],rate)
                cv[rate].append(loss(independent[validate],teacher[validate],weights[validate],delta))
        rate=min(prior,key=lambda k:np.mean(cv[k]))
        value=train(independent[known],teacher[known],weights[known],rate)
        rounded=np.rint(value*256).astype(int)
        validate=scope & np.isin(group,heldout)
        def heldout_loss(bias):
            return loss(independent[validate],teacher[validate],weights[validate],bias)
        contexts[str(contact)]=dict(delta_q8=rounded.tolist(),lambda_=rate,cv=cv,
            validation_positions=int(validate.sum()),validation_maps=len(set(group[validate])),
            independent_loss=heldout_loss(0),joint_loss=heldout_loss(rounded/256))
    result=dict(teacher=sha256(a.teacher.read_bytes()).hexdigest(),action_order=KEEP,mirror=MIRROR,
                games=len(races),training_maps=len(training),heldout_maps=len(heldout),contexts=contexts)
    store(a.output/'joint-distillation.json',result)
    print({k:(v['independent_loss'],v['joint_loss'],v['validation_positions'])for k,v in contexts.items()})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('teacher','referee','output'):
        parser.add_argument(key,type=Path)
    parser.add_argument('folders',nargs='+',type=Path)
    parser.add_argument('--compiler',default='g++')
    main(parser.parse_args())
