"""Estimate event costs on a training track and validate search work on other workers."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'performance'))
from transform import module
bench=module(HERE.parent/'performance/profile.py','f2b_timing')
from calibrate import FIELDS,game_trace,solve_prices,training_examples


def measure(binary, path, seat, fixed=False, rate=1000, response_rate=None):
    _,header,trace=game_trace(f'{path}#{seat}')
    game=dict(header=header,rows=[dict(state=s,command=c) for _,s,c in trace])
    quotas=[(o['pred'],o['iterations']) if fixed else (-1,-1) for o,_,_ in trace]
    results,_,_=bench.run(binary,game,quotas,rate,response_rate)
    return [dict(online=o,events=row['events'],local=dict(nodes=row['events'][1],iterations=row['events'][2],
                pred=row['pred'],response=row['events'][2]-row['pred']))
            for (o,_,_),row in zip(trace,results)]


def metrics(rows):
    result=dict(turns=len(rows))
    for key in ('nodes','iterations'):
        pairs=[(r['local'][key],r['online'][key]) for r in rows]
        result[key]=dict(server=sum(b for _,b in pairs),local=sum(a for a,_ in pairs),
            total_error_pct=round(100*(sum(a for a,_ in pairs)/sum(b for _,b in pairs)-1),2),
            median_abs_turn_error_pct=round(median(100*abs(a/b-1) for a,b in pairs if b),2))
    return result


def phase_clock(body):
    body=bench.single(body,'inline int prediction_quota,', '''inline const int second_rate = [] {
        const char* text = std::getenv("RACE_WORK_RESPONSE_PERMILLE");
        return text ? std::atoi(text) : rate;
    }();
    inline bool did_split;
    inline int prediction_quota,''')
    body=bench.single(body,'    ++turn;', '    ++turn;did_split=false;')
    body=bench.single(body,'    return ns * 1000 / rate;', '''    if(did_split && second_rate!=rate){
        std::int64_t first=0;
        for(unsigned i=0;i<events.size();++i) first+=at_prediction[i]*price[i];
        return first*1000/rate+(ns-first)*1000/second_rate;
    }
    return ns * 1000 / rate;''')
    body=bench.single(body,'void split() { at_prediction = events; }',
                      'void split() { at_prediction = events;did_split=true; }')
    return bench.single(body,'workbench::pred_done=racecal::events[racecal::visit];',
                         'racecal::split();workbench::pred_done=racecal::events[racecal::visit];')


def relative_rate(rows,field):
    ratios=[r['online'][field]/r['local'][field] for r in rows if r['online'][field] and r['local'][field]]
    if not ratios:
        raise ValueError(f'Missing prefix data for {field}')
    return max(100,min(10000,round(1000*median(ratios))))


def main(a):
    if any(p.resolve()==a.train.resolve() for p in a.holdout):
        raise ValueError('Training and validation maps must be disjoint')
    a.work.mkdir(exist_ok=True,parents=True)
    source=a.source.read_text('utf8')
    def compile_version(name,profile,native=False,phases=False):
        body=bench.instrument(source,profile,False)
        if native:
            body=bench.single(body,'R racecal::elapsed_ns();','R chrono::steady_clock::now().time_since_epoch().count();')
        if phases:
            body=phase_clock(body)
        exe=a.work/(name+'.exe')
        bench.compile_source(body,exe,a.compiler)
        return exe
    previous=compile_version('existing',a.previous)
    training={str(s):measure(previous,a.train,s,True) for s in (0,1)}
    samples=training_examples(training,'sb')
    # Normalize the training worker to the pre-existing family scale. Only
    # per-event cost, not the population mix of workers, is learned on this map.
    prior=json.loads(a.previous.read_bytes())['price_ns']
    costs=[prior[k] for k in FIELDS]
    rates=[sum(x*y for x,y in zip(costs,r['events']))/(1000*r['online']['us'])
           for rows in training.values() for r in rows if r['online']['turn']>0 and
           r['online']['nodes']>0 and r['online']['iterations']<1.1*r['online']['nodes']]
    training_rate=median(rates)
    prices=solve_prices(samples,'sb',{s:training_rate for s in training})
    profile=a.work/'f2b-price.json'
    profile.write_text(json.dumps(dict(price_ns=dict(zip(FIELDS,prices)),training_rate=training_rate,
        training_map=a.train.stem,exact_quota_samples=len(samples)),indent=2),'utf8')
    fitted=compile_version('fitted',profile)
    physical=compile_version('native',a.previous,True)
    phases=compile_version('phase',profile,phases=True) if a.phase_rates else None
    report=dict(source_sha256=sha256(a.source.read_bytes()).hexdigest(),profile=json.loads(profile.read_bytes()),
                prefix_turns=8,games={})
    for path in a.holdout:
        for seat in (0,1):
            table={}
            for name,exe in [('previous',previous),('fitted',fitted),('native',physical)]:
                rows=measure(exe,path,seat)
                table[name]=metrics(rows[9:])
                if name!='native':
                    rate=relative_rate(rows[1:9],'nodes')
                    matched=measure(exe,path,seat,rate=rate)
                    table[name+'_prefix']=dict(rate_permille=rate,**metrics(matched[9:]))
                if name=='fitted' and phases:
                    pred=relative_rate(rows[1:9],'pred')
                    preview=measure(phases,path,seat,rate=pred,response_rate=1000)
                    resp=relative_rate(preview[1:9],'response')
                    matched=measure(phases,path,seat,rate=pred,response_rate=resp)
                    table['phase_prefix']=dict(pred_rate_permille=pred,response_rate_permille=resp,**metrics(matched[9:]))
            report['games'][path.stem+'#'+str(seat)]=table
            a.out.write_text(json.dumps(report,indent=2)+'\n','utf8')
            print(path.stem,seat,table['fitted_prefix'],flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source','previous','train','work','out'):p.add_argument(key,type=Path)
    p.add_argument('holdout',type=Path,nargs='+')
    p.add_argument('--compiler',default='g++')
    p.add_argument('--phase-rates',action='store_true')
    main(p.parse_args())
