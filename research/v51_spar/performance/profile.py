"""Replay recorded commands at identical per-turn search work and compare CPU/wall time."""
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
from transform import HERE,ROOT,module,original,pack,single,transform

sys.path.insert(0,str(HERE.parent/'calibration'))
from calibrate import FIELDS, game_trace
sys.path.insert(0,str(ROOT/'local'))
from replay import replay as replay_ref

SPAR=Path.home()/'Downloads/sb_v51a_top2_w8666666.cpp'
HOT=[
    ('network','void forward(NC F*x,F*lo,F*va=0)NC{'),
    ('dot','void lw(NC L0&L,NC Q0&q,F*y){'),
    ('features','AI void xf(C G&g,I v,F*f,I*o=0){'),
    ('step','AI B stp(C G&g0,G&g,C Y*o,I a0,I a1){'),
    ('selection','AI I pk(C N&X,I p,F q){'),
    ('policy','void bp(N&X,I d,C F l[30]){'),
    ('reconstruct','void sy(I n){'),('reuse','I kp(I m){'),('solve','I dc(I&ob){'),
    ('rescue','I r16(I&O,I*R0,F&V,M*E){'),('copy','cp=[&](I c){')]


def save(p,v):p.write_text(json.dumps(v,indent=2)+'\n','utf8')


def compile_source(src,path,cc):
    compiler=shutil.which(cc) or str(Path(cc).resolve())
    env={**os.environ,'PATH':str(Path(compiler).parent)+os.pathsep+os.environ['PATH']}
    with tempfile.TemporaryDirectory(dir=path.parent) as td:
        tmp=Path(td);(tmp/'b.cpp').write_bytes(src.encode('utf8'))
        subprocess.run([compiler,'-std=gnu++17','-O2','-DNDEBUG','-static','-s','b.cpp','-o','b.exe'],
                       cwd=tmp,env=env,check=True)
        os.replace(tmp/'b.exe',path)


def instrument(src,profile,sampling):
    resident=module(HERE.parent/'resident/build.py','benchmark_workload')
    src=resident.workload(src,profile)
    src=single(src,'racecal::begin();T0=ns();','workbench::start();racecal::begin();T0=ns();')
    import re
    def gate(original,quota):
        return f'(workbench::{quota}_quota>=0?racecal::events[racecal::visit]<workbench::{quota}_quota:{original})'
    split='workbench::pred_done=racecal::events[racecal::visit];workbench::pred_us=workbench::us()-workbench::wall_start;'
    if 'while(ms()<forecastEnd)' in src:
        src=single(src,'while(ms()<forecastEnd)', 'while('+gate('ms()<forecastEnd','pred')+')')
        src=single(src,'int defaultColumn=0;',split+'int defaultColumn=0;')
        src=single(src,'while(ok&&ms()<end)','while(ok&&'+gate('ms()<end','total')+')')
        src=single(src,'int best=active[0];','workbench::post_start=workbench::us();int best=active[0];')
    else:
        src,count=re.subn(r'while\s*\(\s*(UN<CN\*\.57\s*&&\s*)?ms\(\)\s*<\s*budget\s*\*\s*([.0-9]+)\s*\)',
            lambda m:'while('+(m[1] or '')+gate('ms()<budget*'+m[2],'pred')+')',src)
        if count!=1:raise ValueError('No prediction phase')
        src,count=re.subn(r'int other\s*=\s*0\s*;',split+'int other=0;',src)
        if count!=1:raise ValueError('No phase split')
        src,count=re.subn(r'(for\s*\(int block\s*=\s*0\s*;)\s*ms\(\)\s*<\s*budget\s*;',
            lambda m:m[1]+gate('ms()<budget','total')+';',src)
        if count!=1:raise ValueError('No response phase')
        src,count=re.subn(r'int best\s*=\s*other\s*;', 'workbench::post_start=workbench::us();int best=other;',src)
        if count!=1:raise ValueError('No post-search command')
    src=single(src,'fflush(stdout);',r'''fflush(stdout);
        auto cpu=workbench::cycles()-workbench::cycles_start,wall=workbench::us()-workbench::wall_start;
        fprintf(stderr,"turn %d %lld %lld %d",n-1,wall,cpu,workbench::pred_done);
        for(auto amount:racecal::events)fprintf(stderr," %lld",(long long)amount);
        fprintf(stderr," %lld %lld\n",workbench::pred_us,workbench::post_start?workbench::wall_start+wall-workbench::post_start:0);
        for(auto&p:PM)if(scanf("%lf%lf%d",&p.tx,&p.ty,&p.thrust)!=3)return 1;''')
    if sampling:
        for i,(name,anchor) in enumerate(HOT):
            stride=127 if name in ('network','dot','features','step','selection','policy','copy') else 1
            src=single(src,anchor,anchor+f'workbench::Sample sample(workbench::calls[{i}],workbench::ticks[{i}],{stride});')
        src=single(src,'workbench::start();',r'''static bool once=[](){atexit([](){for(int k=0;k<11;++k)
        fprintf(stderr,"hot %d %llu %llu\n",k,workbench::calls[k],workbench::ticks[k]);});return true;}();workbench::start();''')
    return (HERE/'sample.hpp').read_text('utf8')+'\n'+src


def physical_input(path,family,referee):
    outer=json.loads(path.read_bytes());g=outer.get('log',outer)
    role=next(f['stdout'].splitlines()[0].split()[-1] for f in g['frames']
              if f.get('stdout','').splitlines() and f['stdout'].splitlines()[0].split()[-1] in {'V102','Pulse','F2B','Emit'})
    seat=next(f['agent'] for f in g['frames'] if f.get('stdout','').splitlines() and
              f['stdout'].splitlines()[0].split()[-1]==role)
    by_seat=[[f for f in g['frames'] if f.get('agent')==side] for side in (0,1)]
    states=[]
    replay_ref(referee.resolve(),path,observe_turn=lambda _,pods:states.append(pods))
    coords=next(s[4:] for s in g['game_options'].splitlines() if s.startswith('map=')).split()
    header=['3',str(len(coords)//2),' '.join(coords)]
    rows=[]
    recorded={}
    if role=='V102':recorded={x[0]['turn']:x for x in game_trace(str(path)+'#'+str(seat))[2]}
    for t,frame in enumerate(by_seat[seat]):
        if t>=len(states):break
        pods=states[t];ordered=pods[2*seat:]+pods[:2*seat]
        state=[v for pod in ordered for v in pod]
        if t in recorded and state!=recorded[t][1]:
            raise ValueError(f'Referee and platform disagree on turn {t}')
        text=frame.get('stdout','').splitlines()
        command=[{'SHIELD':'-1','BOOST':'-2'}.get(v,v) for s in text for v in s.split()[:3]]
        ok=len(command)==6
        rows.append(dict(state=state,command=command if ok else ['0']*6,
            platform_iterations=recorded[t][0]['iterations'] if t in recorded and family=='v102' else -1,
            platform_us=recorded[t][0]['us'] if t in recorded else None,output_complete=ok))
    return dict(game=g['game_id'],seat=seat,header=header,rows=rows)


def run(exe,game,quotas,rate=1000,response_rate=None):
    lines=list(game['header'])
    for row,(pred,total) in zip(game['rows'],quotas):
        lines.extend((' '.join(map(str,row['state'])),f'{pred} {total}',' '.join(row['command'])))
    env={**os.environ,'RACE_WORK_RATE_PERMILLE':str(rate)}
    if response_rate is None:
        env.pop('RACE_WORK_RESPONSE_PERMILLE',None)
    else:
        env['RACE_WORK_RESPONSE_PERMILLE']=str(response_rate)
    proc=subprocess.run([str(exe.resolve())],input='\n'.join(lines)+'\n',text=True,capture_output=True,
                        check=True,env=env,timeout=180)
    rows=[];hot={}
    for line in proc.stderr.splitlines():
        fields=line.split()
        if not fields:continue
        if fields[0]=='turn':
            _,wall,cpu,pred,*values=map(int,fields[1:])
            events=values[:len(FIELDS)];extra=values[len(FIELDS):]
            rows.append(dict(wall=wall,cpu=cpu,pred=pred,events=events,stages=extra))
        if fields[0]=='hot':
            i,calls,ticks=map(int,fields[1:]);hot[HOT[i][0]]=dict(calls=calls,sampled_tsc=ticks)
    if len(rows)!=len(quotas) or len(proc.stdout.splitlines())!=2*len(rows):
        raise ValueError('Incomplete workload replay')
    return rows,proc.stdout,hot


def check(ref,rows,moves,baseline):
    if moves!=baseline:
        i=next(i for i,(a,b) in enumerate(zip(moves.splitlines(),baseline.splitlines())) if a!=b)
        raise ValueError(f'Output commands changed on turn {i//2}')
    if [(r['pred'],r['events']) for r in rows]!=[(r['pred'],r['events']) for r in ref]:
        raise ValueError('Search workload changed')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('family',choices=('v102','pulse','f2b'));p.add_argument('--out',type=Path,required=True)
    p.add_argument('--games',nargs='+',type=Path,required=True);p.add_argument('--compiler',default='g++')
    p.add_argument('--spar',type=Path,default=SPAR);p.add_argument('--profile',type=Path,default=HERE.parent/'calibration/profiles/v102-profile.json')
    p.add_argument('--referee',type=Path,default=ROOT/'bin/v51-study/referee.exe')
    p.add_argument('--variants',nargs='+',default=['weight16','geometry_sparse','weight16_geometry_sparse'])
    p.add_argument('--rounds',type=int,default=4);p.add_argument('--skip-hot',action='store_true')
    p.add_argument('--skip-pack',action='store_true');p.add_argument('--max-turns',type=int)
    p.add_argument('--reuse',action='store_true',help='Reuse local binaries only if their complete instrumentation and source hashes match.')
    p.add_argument('--source',type=Path,help='Override with an uncompressed standalone source.')
    p.add_argument('--target-rate',type=int,default=1000,help='Work rate for the reference quotas.')
    a=p.parse_args();out=a.out;out.mkdir(parents=True,exist_ok=True);source=original(a.family,a.spar)
    if a.source:source=a.source.read_text('utf8')
    games=[physical_input(g,a.family,a.referee) for g in a.games]
    if a.max_turns:
        for g in games:g['rows']=g['rows'][:a.max_turns]
    exes={};runs={};info={};rejected={}
    def build(code,path):
        sign=path.with_suffix('.compiled.json');digest=sha256(code.encode()).hexdigest()
        if a.reuse and path.is_file() and sign.is_file() and json.loads(sign.read_bytes())==[digest,a.compiler]:return
        compile_source(code,path,a.compiler);save(sign,[digest,a.compiler])
    for name in ['baseline',*a.variants]:
        code=transform(source,set(name.split('_')))
        exe=out/(name+'.exe');build(instrument(code,a.profile,False),exe)
        exes[name]=exe;runs[name]={str(g['game']):[] for g in games}
        if name!='baseline' and not a.skip_pack:
            release=pack(a.family,code,a.spar);(out/(name+'.cpp')).write_bytes(release.encode())
            info[name]=dict(units=len(release.encode('utf-16-le'))//2,sha256=sha256(release.encode()).hexdigest())
    referee={};warm={}
    for g in games:
        raw,moves,_=run(exes['baseline'],g,[(-1,r['platform_iterations']) for r in g['rows']],a.target_rate)
        target=[(r['pred'],r['events'][2]) for r in raw]
        truth,command,_=run(exes['baseline'],g,target,a.target_rate)
        check(raw,truth,command,moves)
        referee[str(g['game'])]=(target,truth,command)
        warm[str(g['game'])]=dict(events=truth,moves=command.splitlines(),platform=g['rows'])
    save(out/'fixed-work.json',warm)
    hot={}
    if not a.skip_hot:
        exe=out/'hot.exe';build(instrument(source,a.profile,True),exe)
        for g in games:
            k=str(g['game']);target,truth,command=referee[k]
            rows,moves,hot[k]=run(exe,g,target,a.target_rate);check(truth,rows,moves,command)
    for rnd in range(a.rounds):
        labels=list(exes)
        shift=(rnd//2)%len(labels)
        order=labels[shift:]+labels[:shift]
        if rnd&1:order=order[::-1]
        for name in order:
            if name in rejected:continue
            for g in games:
                k=str(g['game']);target,truth,command=referee[k]
                rows,moves,_=run(exes[name],g,target,a.target_rate)
                try:check(truth,rows,moves,command)
                except ValueError as exc:
                    if name=='baseline':raise
                    rejected[name]=f'{k}: {exc}';print(name,rejected[name],flush=True);break
                runs[name][k].append([[r['wall'],r['cpu'],*r['stages']] for r in rows])
        save(out/'timings.json',dict(source_sha256=sha256(source.encode()).hexdigest(),
            profile_sha256=sha256(a.profile.read_bytes()).hexdigest(),variants=info,runs=runs,
            hot=hot,rejected=rejected,target_rate=a.target_rate))
        print('round',rnd+1,flush=True)


if __name__=='__main__':main()
