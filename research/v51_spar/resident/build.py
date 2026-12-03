"""Build a local, in-process arena from the original referee and standalone strategies."""
import argparse
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LEGACY = ROOT / 'research/v90_challenge/resident'
OUT = ROOT / 'bin/v51-study/resident'
CAL = HERE.parent / 'calibration'
sys.path.insert(0, str(CAL))
from adapters import event, prepend, replace, v100, v101
from calibrate import FIELDS


def legacy_builder():
    spec = spec_from_file_location('original_resident_builder', LEGACY / 'build.py')
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    draft = path.with_suffix('.tmp')
    draft.write_text(json.dumps(data, indent=2) + '\n', encoding='utf8')
    draft.replace(path)


def worker(go, out):
    legacy = legacy_builder()
    legacy.BIN = out
    referee = ROOT / 'local/referee/referee.go'
    legacy.bridge(referee)
    src = (LEGACY / 'host_windows.go').read_text('utf8')
    start = src.index('valid := map[string]bool{')
    end = src.index('exe,err :=', start)
    src = src[:start] + '''if len(name)!=65 || name[0]!='m' { return nil,fmt.Errorf("invalid library id") }
    if _,err:=hex.DecodeString(name[1:]);err!=nil { return nil,err }
    ''' + src[end:]
    src = replace(src, 'Seed int64', 'Seed int64\n FirstMS, TurnMS int')
    src = replace(src, 'if tick==0 {limit=time.Second}', '''if req.TurnMS>0 {limit=time.Duration(req.TurnMS)*time.Millisecond}
            if tick==0 {limit=time.Second;if req.FirstMS>0 {limit=time.Duration(req.FirstMS)*time.Millisecond}}''')
    (out / 'host_windows.go').write_text(src, 'utf8')
    subprocess.run([go, 'build', '-trimpath', '-o', 'worker.exe', 'rules.go', 'bridge.go', 'host_windows.go'],
                   cwd=out, check=True)
    write_json(out / 'worker.json', dict(worker=digest(out/'worker.exe'), referee=digest(referee),
               go=subprocess.check_output([go, 'version'], text=True).strip()))


def workload(text, profile):
    if 'bb bL=chrono::steady_clock;' in text:
        text = v101(text)
    elif 'aW bC=chrono::steady_clock;' in text:
        text = v100(text)
    else:
        text = replace(text, 'chrono::steady_clock::now().time_since_epoch().count()', 'racecal::elapsed_ns()')
        for anchor, name, count in [
            ('void forward(NC F*x,F*lo,F*va=0)NC{', 'evaluation', None),
            ('I i=UN++;', 'expansion', None), ('k=X.k[0]*X.k[1];', 'choice', 'X.k[0]+X.k[1]'),
            ('cp=[&](I c){', 'copy', None), ('Q(j,nc[1]){', 'simulation', None),
            ('S h=a;', 'simulation', None)]:
            text = prepend(text, anchor, event(name, count))
        text = prepend(text, 'X.n++;}', event('visit') + event('level','d'))
        text = replace(text, 'T0=ns();', 'racecal::begin();T0=ns();racecal::events[racecal::startup]=(n==1);')
        # Additional standalone rollouts do not pass the fitted MCTS expansion hook.
        # Charge the extra simulator work and tree copies using the fitted event prices.
        for anchor in ('s.step(pair);', 'game.step(chosen);'):
            text = text.replace(anchor, event('simulation') + anchor)
        if 'QU[phaseCount++]=x;' in text:
            text = prepend(text, 'QU[phaseCount++]=x;', event('copy'))
        elif 'P2[x]=PL[x];' in text:
            text = prepend(text, 'P2[x]=PL[x];', event('copy'))
    prices = json.loads(profile.read_bytes())['price_ns']
    header = (CAL / 'work_clock.hpp').read_text('utf8')
    return header.replace('CALIBRATION_PRICES', ','.join(str(prices[k]) for k in FIELDS)) + '\n' + text


def expand_entry(text, compiler, flags):
    # Leave the model bytes in the original translation unit.
    bare = '\n'.join(line.split('"', 1)[0]+'"";' if len(line)>16000 else line
                     for line in text.splitlines() if not line.lstrip().startswith('#include'))
    expanded = subprocess.run([compiler,'-E','-P','-DNDEBUG',*flags,'-x','c++','-'],
                              input=bare.encode(), capture_output=True, check=True).stdout.decode()
    return re.sub(r'\\U([0-9a-fA-F]{8})',lambda m:chr(int(m[1],16)),expanded)


def sb_wrapper(text, compiler):
    expanded = expand_entry(text,compiler,['-std=gnu++17'])
    main = re.split(r'\bint\s+main\s*\(\s*\)\s*\{', expanded)
    if len(main)!=2:
        raise ValueError('Expected one standalone main')
    main=main[1]
    namespace = re.search(r'using\s+namespace\s+(\w+)',main)[1]
    initial = re.search(r'if\s*\(!\w+\((\w+)\)\s*\|\|\s*!\w+\((\w+)\)\)',main)
    coords = re.search(r'if\s*\(!\w+\((\w+)\s*\[i\]\)\)',main)[1]
    readings = re.search(r'for\s*\(\s*auto\s*&\s*r\s*:\s*(\w+)\s*\)\s*\{.*?r\s*\[4\]\s*%=\s*360;\s*\}',main,re.S)
    field = r'q\s*\.\s*(\w+)\s*\+\s*0\.'
    output = re.search(r'printf\("%.0f %.0f ",\s*'+field+r',\s*'+field+r'\);'
                       r'\s*h\s*==\s*(\w+)\?puts\("SHIELD"\):h\s*==\s*(\w+)\?puts\("BOOST"\)',main)
    if not initial or not readings or not output:
        raise ValueError('Unrecognized SB-family entry point')
    body = main[readings.end():output.start()]
    # Original failure to initialize cannot produce a valid pair of commands.
    body = re.sub(r'(if\s*\(!NET\s*\.\s*load\(NN_WEIGHTS\)\)\s*)return 0;',r'\1return 2;',body)
    marker = '#ifndef SB_NO_MAIN'
    after_turn = ''
    if marker in text:
        base = text[:text.index(marker)]
    else:
        base = '#define main original_main\n'+text+'\n#undef main'
        after_flush = re.search(r'fflush\(stdout\);(.*)\}\s*\}\s*$',main,re.S)
        if not after_flush:
            raise ValueError('Unrecognized SB-family turn ending')
        # V105.1 updates the next-turn budget after writing both moves.
        after_turn = after_flush[1]
    undef = '\n'.join('#undef '+s for s in sorted(set(re.findall(r'^#define\s+(\w+)',base,re.M))))
    tx,ty,shield,boost=output.groups()
    return base+'\n'+undef+f'''
using namespace {namespace};
static int residentTurn;
extern "C" __declspec(dllexport) int bot_reset(int laps, int count, const int32_t* coordinates) {{
    if (residentTurn || count < 2 || count > int(sizeof({coords})/sizeof({coords}[0])/2)) return 1;
    {initial[1]}=laps; {initial[2]}=count;
    for(int i=0;i<2*count;++i) {coords}[i]=coordinates[i];
    return 0;
}}
extern "C" __declspec(dllexport) int bot_turn(const int32_t* input, int32_t* result) {{
    int n=++residentTurn;
    for(int i=0;i<4;++i) {{
        for(int j=0;j<6;++j) {readings[1]}[i][j]=input[6*i+j];
        {readings[1]}[i][4]%=360;
    }}
    {body}
        result[3*k] = int32_t(std::nearbyint(q.{tx}+0.));
        result[3*k+1] = int32_t(std::nearbyint(q.{ty}+0.));
        result[3*k+2] = h=={shield}? -1 : h=={boost}? -2 : h;
    }}
    {after_turn}
    return 0;
}}
extern "C" __declspec(dllexport) void bot_end() {{}}
'''


def v20_wrapper(text, compiler, flags):
    expanded=expand_entry(text,compiler,flags)
    main=re.split(r'\bint\s+main\s*\(\s*int\s+argc,\s*char\s*\*\*\s*argv\)\s*\{',expanded)
    if len(main)!=2:
        raise ValueError('Expected the V20 standalone main')
    body=main[1]
    initialize=body[body.index('auto decode_start='):body.index('Track tr;')]
    turn=body[body.index('auto t0='):body.index('tracker.last_own=out;')+len('tracker.last_own=out;')]
    macros=sorted(set(re.findall(r'^#define\s+(\w+)',text,re.M))|{'main'})
    undefs='\n'.join('#undef '+name for name in macros)
    return '#define main original_main\n'+text+'\n'+undefs+f'''
using namespace a7;
static A7Net net;
static Track tr;
static Tracker tracker;
static MCTS* mc;
extern "C" __declspec(dllexport) int bot_reset(int laps,int count,const int32_t* coords) {{
    if (mc||laps<1||count<2||count>MAX_CP) return 1;
    {initialize}
    tr.laps=laps;
    tr.n=count;
    for(int i=0;i<count;++i)tr.cp[i]={{double(coords[2*i]),double(coords[2*i+1])}};
    tr.prepare();
    mc=new MCTS();
    return 0;
}}
extern "C" __declspec(dllexport) int bot_turn(const int32_t* input,int32_t* result) {{
    if(!mc)return 1;
    Tracker::ObsPod obs[4];
    for(int i=0;i<4;++i){{
        const int32_t* p=input+6*i;
        obs[i]={{double(p[0]),double(p[1]),double(p[2]),double(p[3]),p[4],p[5]}};
    }}
    {turn}
    for(int i=0;i<2;++i){{
        result[3*i]=int32_t(round_half_up(out[i].target.x));
        result[3*i+1]=int32_t(round_half_up(out[i].target.y));
        int power=out[i].power;
        result[3*i+2]=power==THR_SHIELD?-1:power==THR_BOOST?-2:max(0,min(200,power));
    }}
    return 0;
}}
extern "C" __declspec(dllexport) void bot_end() {{}}
'''


def bot(args,out):
    compiler = shutil.which(args.compiler) or str(Path(args.compiler).resolve())
    os.environ['PATH'] = str(Path(compiler).parent) + os.pathsep + os.environ['PATH']
    source = (args.expanded or args.source).resolve()
    text = source.read_text('utf8')
    is_v20='"V20 LOAD_ERR=' in text
    target=['-std=gnu++20','-O3','-mavx2','-mfma'] if is_v20 else ['-std=gnu++17','-O2']
    if args.profile:
        if is_v20:
            raise ValueError('A V20 workload profile is not available')
        text=workload(text,args.profile)
    with TemporaryDirectory(dir=out) as folder:
        folder=Path(folder)
        local=folder/'local.cpp'
        local.write_bytes(text.encode())
        if is_v20:
            wrapper=v20_wrapper(text,compiler,target)
        elif '#ifndef SB_NO_MAIN' in text or ('"MPR_BUDGET1"' in text and 'fflush(stdout);' in text):
            wrapper=sb_wrapper(text,compiler)
        else:
            wrapper,_=legacy_builder().wrapper(local,compiler)
            wrapper=wrapper.replace(local.as_posix(),local.name)
        wrapped=folder/'resident.cpp'
        wrapped.write_bytes(wrapper.encode())
        dll=folder/'module.dll'
        flags=[*target,'-DNDEBUG','-static','-s','-Wl,--no-insert-timestamp',
               '-finput-charset=UTF-8','-fexec-charset=UTF-8']
        if args.fixture:
            flags+=['-include',str(LEGACY/'fixture_clock.hpp')]
        subprocess.run([compiler,*flags,'-shared',wrapped.name,'-o',dll.name],cwd=folder,check=True)
        name='m'+digest(dll)
        target=out/(name+'.dll')
        if not target.exists():
            shutil.copyfile(dll,target)
        meta=dict(module=name,source=digest(args.source),expanded=digest(source),
                  mode='workload' if args.profile else 'fixture' if args.fixture else 'native',
                  profile=digest(args.profile) if args.profile else None)
        if args.reference:
            subprocess.run([compiler,*flags,local.name,'-o','standalone.exe'],cwd=folder,check=True)
            shutil.copyfile(folder/'standalone.exe',args.reference)
            meta['reference']=digest(args.reference)
        write_json(out/(args.label+'.json'),meta)
        print(args.label,name,flush=True)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out',type=Path,default=OUT)
    sub=ap.add_subparsers(dest='action',required=True)
    host=sub.add_parser('worker')
    host.add_argument('--go',default='go')
    module=sub.add_parser('bot')
    module.add_argument('source',type=Path)
    module.add_argument('label')
    module.add_argument('--expanded',type=Path)
    mode=module.add_mutually_exclusive_group()
    mode.add_argument('--profile',type=Path)
    mode.add_argument('--fixture',action='store_true')
    module.add_argument('--reference',type=Path)
    module.add_argument('--compiler',default='g++')
    args=ap.parse_args()
    args.out.mkdir(exist_ok=True,parents=True)
    if args.action=='worker': worker(args.go,args.out)
    else: bot(args,args.out)


if __name__=='__main__':
    main()
