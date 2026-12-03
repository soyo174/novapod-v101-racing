"""Add local workload accounting to copies of the released V101 and SB-family sources."""
import re


def replace(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f'Expected one {old!r}, found {source.count(old)}. Check the source family.')
    return source.replace(old, new)


def event(name, count=None):
    field = f'racecal::events[racecal::{name}]'
    return f'{field}+={count};' if count else f'++{field};'


def prepend(source, after, addition):
    return replace(source, after, after + addition)


def v101(source):
    source = replace(source, 'bb bL=chrono::steady_clock;', 'bb bL=racecal::Clock;')
    source = source.replace('std::chrono::steady_clock::', 'racecal::Clock::')
    source = prepend(source, 'F pol32[aO],F&val)H{', event('evaluation'))
    source = prepend(source, 'A cid=us++;', event('expansion'))
    source = prepend(source, 'j=zaP(x,1,sq);', event('choice', 'X.k[0]+X.k[1]'))
    source = prepend(source, '++X.N;}', event('visit') + event('level', 'd'))
    source = prepend(source, 'aL step cx,H Cmd cmds[4]){', event('simulation'))
    source = prepend(source, '++zam;', event('collision'))
    source = prepend(source, 'zbV=[&](A oid,A aB){', event('copy'))
    source = replace(source, 'zay t0=zah();', '''racecal::begin();
        if(racecal::collect)cin>>racecal::prediction_quota>>racecal::total_quota;
        zay t0=zah();racecal::events[racecal::startup]=(racecal::turn==0);''')
    source = replace(source, 'bI(c8<predictionEnd)', 'bI(racecal::searching(true,c8<predictionEnd))')
    source = replace(source, 'E(!more)aT;}H aY& root', 'E(!more)aT;}racecal::split();H aY& root')
    source = replace(source, 'block=0;c8<zbe;', 'block=0;racecal::searching(false,c8<zbe);')
    source = prepend(source, 'K.zar=Z;', r'''
        if(racecal::replay){
            racecal::report();
            for(auto &p:zbf)fprintf(stderr," %d %d %d %d %d %d",int(p.x),int(p.y),int(p.vx),int(p.vy),p.angleDeg,p.next);
            fputc('\n',stderr);
            for(auto &p:K.zar)cin>>p.target.x>>p.target.y>>p.power;
        }''')
    return source


def v100(source):
    """Replay V100 with operation prices borrowed from its V101 successor."""
    source = replace(source, 'aW bC=chrono::steady_clock;', 'aW bC=racecal::Clock;')
    hooks = [
        ('F pol32[Qa],F&val)H{', 'evaluation', None),
        ('A cid=us++;', 'expansion', None),
        ('A i=ZP(x,0,sq),j=ZP(x,1,sq);', 'choice', 'X.k[0]+X.k[1]'),
        ('aF QN co,H A bq[4]){', 'simulation', None),
        ('E(ai>=0)bounce(ai,bi);', 'collision', None),
        ('aR QM=[&](A oid,A ay){', 'copy', None),
    ]
    for anchor, kind, count in hooks:
        if kind == 'collision':
            source = replace(source, anchor, 'E(ai>=0){' + event(kind) + 'bounce(ai,bi);}')
        else:
            source = prepend(source, anchor, event(kind, count))
    source = replace(source, '++X.N;\n}\nee', '++X.N;\n}\n' + event('visit') + event('level','d') + 'ee')
    return replace(source, 'Zy t0=Zh();', 'racecal::begin();Zy t0=Zh();')


def sb(source):
    source = replace(source, 'chrono::steady_clock::now().time_since_epoch().count()',
                     'racecal::elapsed_ns()')
    source = prepend(source, 'void forward(NC F*x,F*lo,F*va=0)NC{', event('evaluation'))
    source = prepend(source, 'I i=UN++;', event('expansion'))
    source = prepend(source, 'k=X.k[0]*X.k[1];', event('choice', 'X.k[0]+X.k[1]'))
    source = prepend(source, 'X.n++;}', event('visit') + event('level', 'd'))
    for anchor in ('Q(j,nc[1]){', 'S h=a;'):
        source = prepend(source, anchor, event('simulation'))
    source = prepend(source, 'cp=[&](I c){', event('copy'))
    source = replace(source, 'T0=ns();', '''racecal::begin();
        if(racecal::collect && scanf("%d%d",&racecal::prediction_quota,&racecal::total_quota)!=2)return 1;
        T0=ns();racecal::events[racecal::startup]=(n==1);''')
    if 'D b=bud(n);while' in source:
        source = replace(source, 'l?i<l:ms()<b', 'l?i<l:racecal::searching(false,ms()<b)')
    else:
        source, count = re.subn(r'while\s*\(\s*ms\(\)\s*<\s*budget\s*\*\s*([.\d]+)\s*\)',
            r'while(racecal::searching(true,ms()<budget*\1))', source)
        if count != 1:
            raise ValueError('Unsupported SB response prediction deadline')
        source, count = re.subn(r'(for\s*\(int block\s*=\s*0\s*;)\s*ms\(\)\s*<\s*budget\s*;',
            r'\1racecal::searching(false,ms()<budget);', source)
        if count != 1:
            raise ValueError('Unsupported SB response search deadline')
        source, count = re.subn(r'int other\s*=\s*0\s*;', 'racecal::split();int other=0;', source)
        if count != 1:
            raise ValueError('Unsupported SB response phase split')
    source = prepend(source, 'fflush(stdout);', r'''
        if(racecal::replay){
            racecal::report();
            for(auto &row:Z0)for(auto v:row)fprintf(stderr," %d",v);
            fputc('\n',stderr);
            for(auto &p:PM)if(scanf("%lf%lf%d",&p.tx,&p.ty,&p.thrust)!=3)return 1;
        }''')
    return source


def adapt(source):
    if 'bb bL=chrono::steady_clock;' in source:
        return 'v101', v101(source)
    if 'U T0;U ns(){' in source:
        return 'sb', sb(source)
    raise ValueError('Expected the V101, V51a or a V51a response-controller source.')
