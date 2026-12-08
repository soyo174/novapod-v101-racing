"""Windows in-memory arena adapter and original four-worker paired-match driver."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import gzip
import json
from math import comb
import random
import re
import subprocess

from v69_runtime import ENV, GCC, judge



def flatten(path):
    lines = path.read_text(encoding='utf-8-sig').splitlines()
    includes = [l for l in lines if l.lstrip().startswith('#include')]
    bare = '\n'.join(l for l in lines if not l.lstrip().startswith('#include'))
    compiled = subprocess.run(
        [GCC, '-E', '-P', '-DNDEBUG', '-std=gnu++17', '-x', 'c++', '-'],
        input=bare.encode(), capture_output=True, env=ENV, check=True,
    ).stdout.decode()
    plain = re.sub(r'\\U([0-9a-fA-F]{8})|\\u([0-9a-fA-F]{4})',
                   lambda m: chr(int(m[1] or m[2], 16)), compiled)
    return '\n'.join(includes) + '\n' + plain


def native_turn(s, label):
    # Only replace stdin/stdout and the surrounding input loop. Search uses its native clock.
    head, main = re.split(r'\bint\s+main\s*\(\s*\)\s*\{',s)
    namespace = re.search(r'using\s+namespace\s+(\w+)',main)[1]
    loop = re.search(r'for\s*\(\s*I\s+n\s*=\s*1\s*;;\s*n\s*\+\+\s*\)\s*\{',main)
    main = main[loop.end():].rstrip()
    main = re.sub(r'\}\s*\}\s*$','', main, count=1)
    read = re.search(r'\bif\s*\(\s*!\s*(\w+)\s*\(',main)[1]
    main = re.sub(r'\b'+read+r'\s*\(', 'nextInput(',main)
    # Missing input/load failures must be visible to the referee.
    main = re.sub(r'(if\s*\(\s*!(?:nextInput|NET\.load)\([^)]*\)\s*\)\s*)return\s+0\s*;',r'\1return 10;',main)
    cells = re.search(r'printf\("%.0f %.0f ",\s*q\.(\w+)\s*\+\s*0\.,\s*q\.(\w+)\s*\+\s*0\.\)\s*;\s*h\s*==\s*(\w+)\s*\?\s*puts\("SHIELD"\)\s*:\s*h\s*==\s*(\w+)\s*\?\s*puts\("BOOST"\)\s*:\s*printf\("%d\\n",\s*h\s*\)\s*;',main)
    x,y,shield,boost=cells.groups()
    main=main[:cells.start()]+f'result[3*k]=int(std::nearbyint(q.{x}));result[3*k+1]=int(std::nearbyint(q.{y}));result[3*k+2]=h=={shield}?-1:h=={boost}?-2:h;'+main[cells.end():]
    main=re.sub(r'fflush\(stdout\s*\)\s*;', '', main)
    main=re.sub(r'fprintf\(stderr,"[^"]*",[^;]*\);','(void)0;',main)
    lap,count,coords=('Ƌ','ფ','み') if label=='v69' else ('で','გ','と')
    assert 'scanf' not in main and 'puts(' not in main and 'fflush' not in main
    return head+f'''
using namespace {namespace};
static int ticks;
extern "C" __declspec(dllexport) int bot_reset(int laps,int gates,const int* pos){{
    if(ticks||gates<2||2*gates>int(sizeof({coords})/sizeof({coords}[0])))return 1;
    {lap}=laps; {count}=gates; for(int k=0;k<2*gates;k++){coords}[k]=pos[k];return 0;
}}
extern "C" __declspec(dllexport) int bot_turn(const int* input,int* result){{
    int n=++ticks, index=0;
    auto nextInput=[&](int &v){{if(index>=24)return false;v=input[index++];return true;}};
    {main}
    return index==24?0:11;
}}
extern "C" __declspec(dllexport) void bot_end(){{}}
'''


def write(path,obj):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,indent=2)+'\n',encoding='utf-8')
    tmp.replace(path)


def play(task, output):
    stage,a,b,seed,seat=task
    bots=(a,b) if seat==0 else (b,a)
    query=dict(Bots=bots,Seed=seed,Record=True,Parallel=False)
    p=subprocess.run([output/'worker.exe'],input=json.dumps(query).encode()+b'\n',capture_output=True,
                     check=True,timeout=120,env={**ENV,"MPR_BUDGET":"60","MPR_BUDGET1":"800","GOMAXPROCS":"1"},
                     creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    r=json.loads(p.stdout)
    assert not r['Error'] and r['Reason'] in ('timeout','checkpoint_timeout','finish','turn_limit'),r.get('Error')
    assert r['Turns']==len(r['Actions'] or []) and r['Winner'] in (-1,0,1)
    replay=output/'replays'/f'{stage}_{a}_{b}_{seed}_{seat}.json.gz'
    with gzip.open(replay,'wt',encoding='utf-8') as f:
        json.dump(dict(map=r['Map'],actions=r['Actions'],bots=bots,seed=seed,reason=r['Reason'],winner=r['Winner']),f,separators=(',',':'))
    winner=r['Winner']
    return dict(stage=stage,candidate=a,opponent=b,seed=seed,seat=seat,points=0.5 if winner<0 else int(winner==seat),
        reason=r['Reason'],own_cp=r['Reason']=='checkpoint_timeout' and r['FinalTimers'][seat]<=0,
        own_output=r['Slow'][seat],other_output=r['Slow'][1-seat],turns=r['Turns'],first_ms=r['FirstMS'],
        max_ms=r['MaxMS'],map=r['Map'],state_sha256=r['StateSHA'],replay=replay.name)


def metric(rows):
    cnt=Counter(x['points'] for x in rows)
    return dict(n=len(rows),wins=cnt[1],losses=cnt[0],draws=cnt[0.5],points=sum(x['points'] for x in rows),
                own_cp=sum(x['own_cp'] for x in rows),own_output=sum(x['own_output'] for x in rows),
                other_output=sum(x['other_output'] for x in rows))


def table(rows):
    return dict(all=metric(rows),seat0=metric([x for x in rows if x['seat']==0]),
                seat1=metric([x for x in rows if x['seat']==1]),
                opponents={o:{'all':metric([x for x in rows if x['opponent']==o]),
                             'seat1':metric([x for x in rows if x['opponent']==o and x['seat']==1])}
                           for o in sorted(set(x['opponent'] for x in rows))})


def key(r):
    return tuple(r[k] for k in ('stage','candidate','opponent','seed','seat'))


def batch(stage,tasks,log,output):
    pre=[r for r in log if r['stage']==stage]
    seen={key(r) for r in pre}
    assert len(pre)==len(seen) and seen.issubset(set(tasks))
    pending=[t for t in tasks if t not in seen]
    # Keep the original shuffled map and seat order on fresh runs.
    random.Random(177103).shuffle(pending)
    with ThreadPoolExecutor(max_workers=4) as pool,(output/'games.jsonl').open('a',encoding='utf-8') as f:
        futures=[pool.submit(play,t,output) for t in pending]
        for ft in as_completed(futures):
            r=ft.result()
            f.write(json.dumps(r,separators=(',',':'))+'\n');f.flush()
            pre.append(r); log.append(r)
            if len(pre)%4==0 or len(pre)==len(tasks):
                write(output/'progress.json',dict(stage=stage,done=len(pre),total=len(tasks),
                      scores={a:metric([r for r in pre if r['candidate']==a]) for a in sorted(set(x['candidate'] for x in pre))}))
                print(stage,len(pre),'/',len(tasks),flush=True)
    assert {key(r) for r in pre}==set(tasks)
    return pre


def paired(values):
    up=sum(x>0 for x in values);down=sum(x<0 for x in values);n=up+down
    p=min(1,2*sum(comb(n,i) for i in range(min(up,down)+1))/2**n) if n else 1
    return dict(ahead=up,even=len(values)-n,behind=down,exact_two_sided_sign_p=p)


def verify(rows, read_replay):
    reasons=Counter()
    powers={-1:"SHIELD",-2:"BOOST"}
    for row in rows:
        replay=json.loads(gzip.decompress(read_replay(row["replay"])))
        assert (replay["seed"],replay["map"],replay["reason"])==(row["seed"],row["map"],row["reason"])
        assert replay["bots"][row["seat"]]==row["candidate"] and len(replay["actions"])==row["turns"]
        if row["reason"]=="timeout":
            assert row["own_output"] or row["other_output"]
            reasons["output_deadline"]+=1
            continue
        coords=replay["map"]
        lines=["###Validate",str(len(coords)//2),*(f"{x} {y}" for x,y in zip(coords[::2],coords[1::2],strict=True))]
        for frame in replay["actions"]:
            lines.extend(f"{x} {y} {powers.get(p,p)}" for x,y,p in frame)
        output=subprocess.run([judge()],input=("\n".join(lines)+"\n").encode(),capture_output=True,
                              check=True,timeout=20).stdout.splitlines()
        end=next(l for l in reversed(output) if l.startswith(b"###End ")).decode().split()
        winner=int(end[1])
        points=.5 if winner<0 else int(winner==row["seat"])
        assert winner==replay["winner"] and points==row["points"] and end[3]==row["reason"],row["replay"]
        reasons[end[3]]+=1
    return dict(checked=len(rows),verdicts=dict(reasons))
