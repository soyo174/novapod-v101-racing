"""Use V105.1's frozen 7×7 policy for search, rescue, and emitted moves."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re

from v105_visits import V1051, faster_kernel
from build import single
from timing import TOKEN as BASE_CPP_TOKEN, pack_lines, separator


HEX_FLOAT = r'0[xX](?:[0-9a-fA-F]+(?:\.[0-9a-fA-F]*)?|\.[0-9a-fA-F]+)[pP][+-]?\d+[fFlL]?'
TOKEN = re.compile(HEX_FLOAT + '|' + BASE_CPP_TOKEN.pattern, BASE_CPP_TOKEN.flags)


def rescue(source):
    source=single(source,'I J[2][2];','I J[2][3];')
    start=source.index('for(I e=0;e<2;++e){I a=-1,b=-1;const F*v=l+49*e;')
    end=source.index('J[e][1]=劬(7,b/7,b%7);',start)+len('J[e][1]=劬(7,b/7,b%7);')
    source=source[:start]+'''for(int side=0;side<2;++side){
    int best[3]={-1,-1,-1};
    const F* scores=l+49*side;
    for(int pair=0;pair<49;++pair){
        int i=pair/7,j=pair%7;
        if(!刴[side][0][side?凟[i]:i]||!刴[side][1][side?凟[j]:j])continue;
        for(int rank=0;rank<3;++rank){
            if(best[rank]>=0&&scores[pair]<=scores[best[rank]])continue;
            for(int k=2;k>rank;--k)best[k]=best[k-1];
            best[rank]=pair;
            break;
        }
    }
    int pair=8;
    for(int rank=0;rank<3;++rank){
        if(best[rank]>=0)pair=best[rank];
        J[side][rank]=劬(7,pair/7,pair%7);
    }
'''+source[end:]
    start=source.index('楜&q=a 檑;楜*A=q 殸;劤(q 汫 劂=J[1][s==1];')
    end=source.index('B 劵=a. z==*o;',start)
    return source[:start]+'''auto& q=a.g;
劤(q);
M 勦[4];
劓(q,o,1,J[1][s],勦+2);
'''+source[end:]


def discrete(source):
    source=single(source,'M 决[12]椡;楐 儛;','')
    start=source.index('M*m 様 a>=64){')
    end=source.index('椫<2 榄',start)
    source=source[:start]+'M*m){'+source[end:]
    start=source.index('椎 剥>=64||剦>=64){')
    end=source.index('楜*q=g 殸;',start)
    source=source[:start]+source[end:]
    start=source.index('欟 匉(')
    end=source.index('I r16(',start)
    source=source[:start]+source[end:]
    start=source.index('榟 儃 ')
    end=source.index('欟 樀 櫁',start)
    source=source[:start]+source[end:]
    source=single(source,'椎 氣&&毐<橘*0.72){樁(橘*0.78,橘 椢 ','')
    source=single(source,'樀(n,m,e);if(毐<灺)匉(分,m,e,儛);','樀(n,m,e);')
    source=single(source,'儛=(樝>=64)殀','劓(')
    source=single(source,'儛 橷;int 净','int 净')
    return rescue(source)


def progressive(source):
    source='#include <cstddef>\n'+source
    source=single(source,'刯=T 榳+10','刯=49')
    source=single(source,'Y k 椡,匿,o 榎;A c 氆','Y k 椡,匿,o 榎,tier;A c 氆')
    source=single(source,'F 劲(N&X,I d){','F 劲(N&X,I d){X.tier=0;')
    anchor='I 劳(殉 X'
    source=single(source,anchor,'''bool stepLatticeMove(const G& world,G& next,const Y* order,int a,int b,int depth){
    if(depth>1)return 匯(world,next,order,a,b);
    M commands[4];
    劓(world,order,0,a,commands);
    劓(world,order,1,b,commands+2);
    next=world;
    return next.匮(commands);
}
'''+anchor)
    source=single(source,'N&Z=剈 検;Z 每=匯(X 檑,Z 檑,X 橠,a,b);',
                  'N&Z=剈 検;Z.tier=0;Z.匿=stepLatticeMove(X.g,Z.g,X.o,a,b,d);')
    source=single(source,'檃 l_opp49=nullptr 欳 w=!d?T 榳:d 欰?T. b:T 楥;',
                  '檃 l_opp49=nullptr,int width=0){I w=width?width:!d?T.a:d==1?T.b:T.c;')
    source=single(source,'剅[u]=剈 歹;剅[u]檆 橭;', '''N& copy=剅[u];
const N& cached=剈[c];
memcpy(&copy,&cached,offsetof(N,c));
for(int team=0;team<2;++team)copy_n(cached.c[team],cached.k[team],copy.c[team]);
copy.勌=-1;''')
    source=single(source,'B 勐 櫁','''void widenLattice(N& node,int depth){
    constexpr int widths[]={0,12,20,32,49};
    int tier=node.n>=8192?4:node.n>=2048?3:node.n>=512?2:1;
    if(tier<=node.tier)return;
    node.tier=tier;

    N priors{};
    priors.g=node.g;
    copy_n(node.o,4,priors.o);
    alignas(64) float features[剁],logits[98];
    int view=depth==1;
    卻(node.g,view,features);
    NET.劻(features,logits,nullptr);
    剽(priors,depth,logits+49*view,logits+49*(1-view),widths[tier]);

    int count[2]={node.k[0],node.k[1]};
    A actions[2][49];
    for(int team=0;team<2;++team){
        uint64_t present=0;
        float refreshed[64]={},mass=0;
        copy_n(node.c[team],count[team],actions[team]);
        for(int i=0;i<count[team];++i)present|=uint64_t(1)<<actions[team][i].a;
        for(int i=0;i<priors.k[team];++i){
            const A& arm=priors.c[team][i];
            refreshed[arm.a]=max(.0001f,arm.P);
            uint64_t bit=uint64_t(1)<<arm.a;
            if(!(present&bit)){
                present|=bit;
                actions[team][count[team]++]=arm;
            }
        }
        for(int i=0;i<count[team];++i){
            A& arm=actions[team][i];
            if(refreshed[arm.a]>0)arm.P=refreshed[arm.a];
            mass+=arm.P;
        }
        for(int i=0;i<count[team];++i)actions[team][i].P/=mass;
    }
    if(count[0]==node.k[0]&&count[1]==node.k[1])return;
    if(node.勌>=0){
        int length=count[0]*count[1];
        if(length>刭-到)return;
        int base=到;
        到+=length;
        fill(刮+base,刮+到,-1);
        for(int i=0;i<node.k[0];++i)
            copy_n(刮+node.勌+i*node.k[1],node.k[1],刮+base+i*count[1]);
        node.勌=base;
    }
    for(int team=0;team<2;++team){
        copy_n(actions[team],count[team],node.c[team]);
        node.k[team]=Y(count[team]);
    }
}
B 勐 櫁''')
    return single(source,'椎!X 檿||!X 檖){V=櫓;椿}F q=',
                  '椎!X 檿||!X 檖){V=櫓;椿}if(X.n>=128&&!(X.n&31))widenLattice(X,d);F q=')


def depth_first(source):
    source=single(source,'int tier=node.n>=8192?4:node.n>=2048?3:node.n>=512?2:1;','''int distance=max(0,depth-1);
    int visits=node.n/(1+distance*distance);
    if(visits<128)return;
    int tier=visits>=8192?4:visits>=2048?3:visits>=512?2:1;''')
    return single(source,'X 檿=X 檖=4;椌;', '''X.k[0]=X.k[1]=4;
if(d>=3){
    if(!m[0][0][5]&&!m[0][1][5])X.k[0]=2;
    if(!m1_7[0][5]&&!m1_7[1][5])X.k[1]=2;
    for(int team=0;team<2;++team)if(X.k[team]==2){
        auto* arms=X.c[team];
        float mass=arms[0].P+arms[1].P;
        arms[0].P/=mass;
        arms[1].P/=mass;
    }
}
return;''')


def audit(source):
    before='欟 劓 汛'
    source=single(source,before,r'''inline void requireLatticePair(int action){
    if(unsigned(action)>=64||(action>>3)==4||(action&7)==4){
        fprintf(stderr,"Invalid lattice action %d\n",action);
        abort();
    }
}
'''+before)
    source=single(source,'M*m){椫<2','M*m){requireLatticePair(a);椫<2')
    signature=re.search(r'I 剥,I 剦(?:,int visits=0)?\)\{g=劾;',source)
    if not signature:
        raise ValueError('The movement simulation signature has changed')
    return single(source,signature[0],signature[0].replace('g=劾;','requireLatticePair(剥);requireLatticePair(剦);g=劾;'))


def cached_steering(source):
    needle='函 B 匯(櫑 劾,G&g,毨 o,I 剥,I 剦){'
    source=single(source,needle,'''struct LatticeSteering{
    const G* world;
    uint64_t epoch;
    unsigned mask[4];
    D heading[4][8];
    int thrust[4][8];
};
uint64_t steeringEpoch;
LatticeSteering steeringCache[512];
'''+needle.replace('I 剦){','I 剦,int visits=0){'))
    source=single(source,'楜*q=g 殸;檚 榹 氉 欺{I i=o[歼+k],a=t?剦:剥;D n;I h=凷 氾 劾,i,o[2-歼],!k,k?a&7:a>>3,n);',
                  '''auto* q=g.匊;
LatticeSteering* cache=nullptr;
if(visits>=8){
    uint64_t key=reinterpret_cast<uintptr_t>(&劾);
    cache=&steeringCache[((key>>6)^(key>>16))&511];
    if(cache->world!=&劾||cache->epoch!=steeringEpoch){
        cache->world=&劾;
        cache->epoch=steeringEpoch;
        for(unsigned& mask:cache->mask)mask=0;
    }
}
for(int t=0;t<2;++t)for(int k=0;k<2;++k){
    int i=o[2*t+k],pair=t?剦:剥,action=k?pair&7:pair>>3;
    D n;
    int h;
    if(cache&&(cache->mask[i]&(1u<<action))){
        n=cache->heading[i][action];
        h=cache->thrust[i][action];
    }else{
        h=凷(剗,劾,i,o[2-2*t],!k,action,n);
        if(cache){
            cache->heading[i][action]=n;
            cache->thrust[i][action]=h;
            cache->mask[i]|=1u<<action;
        }
    }
''')
    if 'stepLatticeMove(' in source:
        source=single(source,'int a,int b,int depth){\n    if(depth>1)return 匯(world,next,order,a,b);',
                      'int a,int b,int depth,int visits=0){\n    if(depth>1)return 匯(world,next,order,a,b,visits);')
        source=single(source,'stepLatticeMove(X.g,Z.g,X.o,a,b,d)','stepLatticeMove(X.g,Z.g,X.o,a,b,d,X.n)')
    else:
        source=single(source,'匯(X 檑,Z 檑,X 橠,a,b)','匯(X.g,Z.g,X.o,a,b,X.n)')
    return single(source,'剒=勲();灷=0;','++steeringEpoch;剒=勲();灷=0;')


def cached_selection(source):
    source=single(source,'榟 A{F P,W;I N,a 橞','struct A{F P,W;I N,a;F mean;};')
    source=single(source,'c 樻 歽/c 樻 榝+q','c[t].mean+q')
    source=single(source,'p 榝 歮 p 歽+=V;q 榝 歮 q 歽-=V;',
                  'p.N++;p.W+=V;p.mean=p.W/p.N;q.N++;q.W-=V;q.mean=q.W/q.N;')
    return single(source,'y 歽=x 歽*k/x 榝;r 樻+=k;',
                  'y.W=x.W*k/x.N;y.mean=y.W/y.N;r[t]+=k;')


def bounded_selection(source):
    start=source.index(' I 匆(')
    last='s>e)e=s 氛 t;椌 b;}'
    end=source.index(last,start)+len(last)
    return source[:start]+''' I 匆(const N& node,I team,F q){
    const A* arms=node.c[team];
    const F unseen=(team?-node.v:node.v)-T.f;
    F best=-1e30f;
    I chosen=0;
    for(int i=0;i<node.k[team];++i){
        const A& arm=arms[i];
        F exploration=q*arm.P;
        // Every visited action divides its exploration bonus by at least two.
        if(arm.N&&arm.mean+exploration*.5f<=best)continue;
        F value=arm.N?arm.mean+exploration/(1+arm.N):unseen+exploration;
        if(value>best)best=value,chosen=i;
    }
    return chosen;
}
'''+source[end:]


def retain_policy(source):
    # The value evaluation already calculates this view's shared trunk.
    # Keep its policy heads for later visits instead of evaluating a second time.
    source=single(source,'d 欰?l:0,&櫓','l,&櫓')
    source=single(source,'swap(o 椘,o 榔 楷 d!=1)X 檿=X 檖 椏 ','swap(o[2],o[3]);')
    return single(source,'檫 d 欰)剽(X 歟 l+49,l 檎 櫓','else 剽(X,d,l+49,l);return 櫓')


def retain_root_policy(source):
    source=single(source,'F 劲(N&X,I d){',
                  'alignas(64) F rootPolicy[98],rootOpponentPolicy[49];\nF 劲(N&X,I d){')
    source=single(source,'氶 d)剽(X 楶 l,lo);', ''';if(!d){
    copy_n(l,98,rootPolicy);
    copy_n(lo,49,rootOpponentPolicy);
    剽(X,d,l,lo);
}''')
    return single(source,'''    alignas(64) float features[剁],logits[98];
    int view=depth==1;
    卻(node.g,view,features);
    NET.劻(features,logits,nullptr);
    剽(priors,depth,logits+49*view,logits+49*(1-view),widths[tier]);''', '''    if(depth==0){
        剽(priors,0,rootPolicy,rootOpponentPolicy,widths[tier]);
    }else{
        alignas(64) float features[剁],logits[98];
        int view=depth==1;
        卻(node.g,view,features);
        NET.劻(features,logits,nullptr);
        剽(priors,depth,logits+49*view,logits+49*(1-view),widths[tier]);
    }''')


def model_literal(source):
    return re.search(r'NN_WEIGHTS\[\]="([^"]+)"',source)[1]


def lattice_token_separator(left,right):
    literal=(left[0] in ('"',"'") or left[0].isdigit() or (left.startswith('.') and left[1:2].isdigit()))
    if literal and (right[0].isalnum() or right[0]=='_'):
        return ' '
    return separator(left,right,TOKEN)


def join_lattice_lines(source):
    lines=[]
    previous=None
    for line in source.split('\n'):
        code=line and not line.lstrip().startswith('#') and '//' not in line and not line.endswith('\\')
        if not code or len(line)>4096:
            lines.append(line)
            previous=None
            continue
        tokens=TOKEN.findall(line)
        if previous is not None and len(lines[-1])+len(line)<4096:
            lines[-1]+=lattice_token_separator(previous,tokens[0])+line
        else:
            lines.append(line)
        previous=tokens[-1]
    return '\n'.join(lines)


def pack_identifiers(source,short=False,numbers=False):
    lines=source.split('\n')
    last_include=max(i for i,line in enumerate(lines) if line.lstrip().startswith('#include '))
    conditional=re.compile(r'^[ \t]*#[ \t]*(if|ifdef|ifndef|endif)\b')
    depth=0
    for i,line in enumerate(lines):
        match=conditional.match(line)
        if match:
            depth+=-1 if match[1]=='endif' else 1
        if i>=last_include and depth==0:
            header_end=i+1
            break
    reserved=set(re.findall(r'^[ \t]*#[ \t]*(?:define|undef)[ \t]+(\w+)',source,re.M))
    identifier=re.compile(r'[A-Za-z][A-Za-z_0-9]{1,}' if short else r'[A-Za-z][A-Za-z_0-9]{2,}')
    eligible=[]
    continuation=False
    for i,line in enumerate(lines):
        if i>last_include and not continuation and not line.lstrip().startswith('#') and len(line)<=12000:
            eligible.append(i)
        continuation=line.endswith('\\')

    def available(match):
        word=match[0]
        head=match.string[match.start()-1:match.start()] if match.start()>0 else ''
        if numbers and len(word)>2 and (word[0].isdigit() or (word[0]=='.' and word[1].isdigit())):
            tail=match.string[match.end():match.end()+1]
            return not any(c.isalnum() or c in ('_','.') for c in (head,tail))
        return identifier.fullmatch(word) and word not in reserved and not (head.isalnum() or head=='_')

    counts=Counter(m[0] for i in eligible for m in TOKEN.finditer(lines[i]) if available(m))
    profitable=sorted(((len(word)-1)*count-11-len(word),word) for word,count in counts.items())
    used=set(source)
    letters=(chr(code) for code in range(0x4e00,0xa000) if chr(code) not in used)
    aliases={word:letter for (_,word),letter in zip((p for p in reversed(profitable) if p[0]>0),letters)}
    for i in eligible:
        lines[i]=TOKEN.sub(lambda m:aliases.get(m[0],m[0]) if available(m) else m[0],lines[i])
    definitions=[f'#define {letter} {word}' for word,letter in aliases.items()]
    lines[header_end:header_end]=definitions
    return '\n'.join(lines)


def pack_candidate(source):
    lines=source.split('\n')
    last_include=max(i for i,line in enumerate(lines) if line.lstrip().startswith('#include '))
    directive=re.compile(r'^#define ([\u4e00-\u9fff])\s+(.+)$')
    matches=[]
    for i,line in enumerate(lines):
        match=directive.match(line)
        if match and not line.endswith('\\'):
            matches.append((i,*match.groups()))
    counts=Counter(name for _,name,_ in matches)
    definitions={name:(i,body) for i,name,body in matches if i>last_include and counts[name]==1}
    keywords={'auto','bool','const','double','float','return','struct','void'}
    aliases={body.strip():name for name,(_,body) in definitions.items() if body.strip() in keywords}
    if aliases:
        last_alias=max(definitions[name][0] for name in aliases.values())
        for i in range(last_alias+1,len(lines)):
            if not lines[i].lstrip().startswith('#') and len(lines[i])<=12000:
                lines[i]=TOKEN.sub(lambda match: aliases.get(match[0],match[0]),lines[i])
    definition_lines={i for i,_ in definitions.values()}
    body='\n'.join(line for i,line in enumerate(lines) if i not in definition_lines)
    live=set(TOKEN.findall(body)) & definitions.keys()
    pending=set(live)
    while pending:
        name=pending.pop()
        new=(set(TOKEN.findall(definitions[name][1])) & definitions.keys())-live
        live.update(new)
        pending.update(new)
    unused={i for name,(i,_) in definitions.items() if name not in live}
    remaining='\n'.join(line for i,line in enumerate(lines)
                        if i not in unused and not line.lstrip().startswith('//'))
    compact=pack_lines(remaining,lattice_token_separator,TOKEN)
    if len(compact.encode('utf-16-le'))//2>100000:
        compact=join_lattice_lines(compact)
    if len(compact.encode('utf-16-le'))//2>100000:
        compact=pack_identifiers(compact)
    if len(compact.encode('utf-16-le'))//2>100000:
        compact=pack_identifiers(compact,short=True)
    if len(compact.encode('utf-16-le'))//2>100000:
        compact=pack_identifiers(compact,short=True,numbers=True)
    if model_literal(compact)!=model_literal(source):
        raise ValueError('Packing changed the frozen network')
    return compact


def build(path,fast=False,widen=False,audited=False,cache=False,depth=False,selection=False,
          bound=False,policy=False,root_policy=False):
    data=path.read_bytes()
    if sha256(data).hexdigest()!=V1051:
        raise ValueError('Expected the exact V105.1 submission')
    original=data.decode('utf8')
    candidate=discrete(original)
    if widen or depth:
        candidate=progressive(candidate)
    if depth:
        candidate=depth_first(candidate)
    if fast:
        candidate=faster_kernel(candidate)
    if cache:
        candidate=cached_steering(candidate)
    if selection or bound:
        candidate=cached_selection(candidate)
    if bound:
        candidate=bounded_selection(candidate)
    if policy:
        candidate=retain_policy(candidate)
    if root_policy:
        if not (widen or depth):
            raise ValueError('Root policy retention needs progressive widening')
        candidate=retain_root_policy(candidate)
    if audited:
        candidate=audit(candidate)
    if model_literal(original)!=model_literal(candidate):
        raise ValueError('The policy/value network changed')
    return candidate


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('source',type=Path)
    cli.add_argument('output',type=Path)
    cli.add_argument('--fast',action='store_true',help='Use the exact angle and square-root shortcuts')
    cli.add_argument('--widen',action='store_true',help='Open more legal lattice actions as a node is visited')
    cli.add_argument('--depth',action='store_true',help='Start quiet deep nodes narrow and expand with more visits')
    cli.add_argument('--audit',action='store_true',help='Check all simulated and emitted action codes')
    cli.add_argument('--cache-steering',action='store_true',help='Reuse exact individual controls at heavily visited nodes')
    cli.add_argument('--cache-selection',action='store_true',help='Reuse action values between backups')
    cli.add_argument('--bound-selection',action='store_true',help='Prune score evaluations with a safe exploration bound')
    cli.add_argument('--retain-policy',action='store_true',help='Save policy priors from the original value evaluation')
    cli.add_argument('--retain-root-policy',action='store_true',help='Use the initial symmetric policy for root widening')
    args=cli.parse_args()
    text=build(args.source,args.fast,args.widen,args.audit,args.cache_steering,args.depth,
               args.cache_selection,args.bound_selection,args.retain_policy,args.retain_root_policy)
    data=text.encode('utf8')
    args.output.write_bytes(data)
    print(sha256(data).hexdigest(),len(text.encode('utf-16-le'))//2,
          sha256(model_literal(text).encode()).hexdigest())
