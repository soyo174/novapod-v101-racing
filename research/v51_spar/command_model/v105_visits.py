"""Build V105.1 variants for root-policy and arithmetic comparisons."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path


V1051='e1426e9334f269832d49500f18adb9ede30b85d506941cbe2602c43b2116115e'


def emitted_root(text):
    marker='I 劳(殉 X'
    if text.count(marker)!=1:
        raise ValueError('The expansion entry point has changed')
    helper='''void 匉(const G&,M*,const M*,bool);
bool rootCommandStep(const G& world,G& next,const Y* order,I ours,I theirs){
    const bool wide=ours>=64;
    const bool shield=!wide&&((ours>>3)==6||(ours&7)==6);
    bool checkpoint=false;
    if(world.卄){
        for(int i=0;i<2;++i){
            const P& pod=world.匊[i];
            checkpoint|=pod.匫==0&&凰(剗.劊[pod.冺]-匍(pod))<=24025e2;
        }
    }
    if(!shield&&!checkpoint)return 匯(world,next,order,ours,theirs);
    M actions[4];
    劓(world,order,0,ours,actions);
    劓(world,order,1,theirs,actions+2);
    匉(world,actions,actions+2,wide);
    next=world;
    return next.匮(actions);
}
'''
    text=text.replace(marker,helper+marker)
    path='Z 每=匯(X 檑,Z 檑,X 橠,a,b);'
    if text.count(path)!=1:
        raise ValueError('The simulation call has changed')
    return text.replace(path,'Z 每=d==1?rootCommandStep(X.g,Z.g,X.o,a,b):匯(X.g,Z.g,X.o,a,b);')


def faster_kernel(text):
    before='函 椆 凄('
    visits='B 勐 櫁'
    changes={
        before:'''inline double limitRevolution(double angle){
    double magnitude=fabs(angle);
    if(magnitude<凛)return angle;
    if(magnitude<2*凛)return copysign(magnitude-凛,angle);
    return fmod(angle,凛);
}
'''+before,
        'fmod(剦-剥,凛 檎':'limitRevolution(剦-剥 檎',
        'fmod(2*劓,凛)':'limitRevolution(2*劓)',
        'fmod(fmod(剮,凛)+凛,凛)':'limitRevolution(limitRevolution(剮)+凛)',
        visits:'''struct VisitSquareRoots{
    float value[1024];
    VisitSquareRoots(){for(int i=0;i<1024;++i)value[i]=sqrtf(float(i));}
};
const VisitSquareRoots visitRoots;
inline float visitRoot(int n){return unsigned(n)<1024?visitRoots.value[n]:sqrtf(float(n));}
'''+visits,
        'sqrtf(X 榜 汫':'visitRoot(X 榜 汫',
    }
    for old,new in changes.items():
        if text.count(old)!=1:
            raise ValueError(f'The kernel anchor changed: {old}')
        text=text.replace(old,new)
    return text


def build(source, softmin=False, inverse_temperature=None, arithmetic=False, rescue_window=None,
          model_output=False, kernel=False):
    data=source.read_bytes()
    if sha256(data).hexdigest()!=V1051:
        raise ValueError('Expected the source of V105.1 submission 41888853')
    text=data.decode('utf8')
    if model_output:
        return emitted_root(text)
    if kernel:
        return faster_kernel(text)
    if arithmetic:
        return text.replace('optimize("O3,inline-functions")',
                            'optimize("O3,inline-functions,no-math-errno")',1)
    if rescue_window is not None:
        marker='<(26)&&r16('
        if text.count(marker)!=1:
            raise ValueError('The checkpoint rescue entry point has changed')
        return text.replace(marker,f'<({rescue_window})&&r16(')
    start=text.index('I 劕(I&')
    final=text.index('勷=o;',start)+len('勷=o;')
    end=text.index('榟 儃 ',final)
    if inverse_temperature is not None:
        coefficient='(s?-u:u)*50.'
        root=text[start:end]
        if root.count(coefficient)!=1:
            raise ValueError('The root equilibrium update has changed')
        return text[:start]+root.replace(coefficient,f'(s?-u:u)*{inverse_temperature}.')+text[end:]
    if softmin:
        final=text.index('F 勗=*W,',final)
        return text[:final]+'''int chosen=0,visitTotal=0;
for(int j=0;j<c;++j)visitTotal+=劃[a[1][j]].N;
double strongest=-1.e30,temp=.16;
for(int i=0;i<r;++i){
    const F* values=W+i*c;
    double worst=*min_element(values,values+c),mass=0;
    for(int j=0;j<c;++j)mass+=劃[a[1][j]].N*exp((worst-values[j])/temp);
    double score=worst-temp*log(mass/visitTotal);
    if(score>strongest)strongest=score,chosen=i;
}
return a[0][chosen];}'''+text[end:]
    return text[:final]+'return b;}'+text[end:]


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('source',type=Path)
    cli.add_argument('output',type=Path)
    methods=cli.add_mutually_exclusive_group()
    methods.add_argument('--softmin',action='store_true')
    methods.add_argument('--qre-beta',type=int,help='Scale payoff differences in the original QRE update')
    methods.add_argument('--arithmetic',action='store_true',help='Use GCC math operations without errno bookkeeping')
    methods.add_argument('--rescue-window',type=int,help='Evaluate the existing rescue from this checkpoint timer')
    methods.add_argument('--emitted-root',action='store_true',help='Simulate the shield and gate steering at the root')
    methods.add_argument('--runtime-kernel',action='store_true',help='Use exact shortcuts for angles and visit square roots')
    args=cli.parse_args()
    if args.qre_beta is not None and args.qre_beta<=0:
        cli.error('QRE beta must be positive')
    if args.rescue_window is not None and not 1<=args.rescue_window<=100:
        cli.error('Use a checkpoint timer in 1–100')
    text=build(args.source,args.softmin,args.qre_beta,args.arithmetic,args.rescue_window,args.emitted_root,
               args.runtime_kernel)
    units=len(text.encode('utf-16-le'))//2
    if units>100_000 and not (args.emitted_root or args.runtime_kernel):
        raise ValueError('Control exceeds the platform source limit')
    output=text.encode('utf8')
    args.output.write_bytes(output)
    print(sha256(output).hexdigest(),units)
