"""Lossless, independent implementation changes for the original SB search kernel."""
from pathlib import Path
from importlib.util import module_from_spec, spec_from_file_location
import sys
import re
from prove import weight_bounds

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE.parent))
from timing import single, pack_lines
from arena_probe import shorten


def module(path,name):
    spec=spec_from_file_location(name,path)
    result=module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def original(family,spar):
    if family=='v102':return (ROOT/'versions/novapod_v102_response.cpp').read_text('utf8')
    if family=='f2b':return (ROOT/'bin/v51-study/forecast/f2b-expanded.cpp').read_text('utf8')
    builder=module(HERE.parent/'continuous/build.py','pulse_performance_source')
    return builder.build(spar.read_bytes(),pack=False)


def transform(src,flags):
    if 'wrap' in flags:
        # Every checkpoint index in a simulated race is in [0, count).
        # On a one-step advance we can wrap without an integer division.
        src=single(src,'struct Game{','''inline int nextGate(int current,int count){
            int next=current+1;
            return next==count?0:next;
        }
        struct Game{''')
        for index, count in (('p.next','n'),('p.next','tr.n'),
                             ('op.next','tr.n'),('nx','tr.n'),('p.NX','NP')):
            src=src.replace(f'({index}+1)%{count}',f'nextGate({index},{count})')
    if 'sqrtlut' in flags:
        # V20 uses the same square root at every visit count, so this table
        # saves the instruction on shallow nodes without changing its rounding.
        src=single(src,'B it(int forcedRow', '''struct VisitSqrt {
            F table[1024];
            VisitSqrt(){for(int i=0;i<1024;++i)table[i]=sqrtf(F(i));}
        };
        const VisitSqrt visitSqrt;
        B it(int forcedRow''')
        src=single(src,'(d?T.y:T.x)*sqrtf(X.n);',
                   '(d?T.y:T.x)*(unsigned(X.n)<1024?visitSqrt.table[X.n]:sqrtf(X.n));')
    if 'unroll' in flags:
        src=single(src,'#pragma GCC optimize("O3")','#pragma GCC optimize("O3","unroll-loops")')
    if 'inlineforward' in flags:
        src=single(src,'void forward(NC F*x,','__attribute__((always_inline)) void forward(NC F*x,')
    if 'contact' in flags:
        # Carry the exact first collision into the full simulation so a
        # contact-heavy child does not redo the initial six-pair search.
        begin=src.index('bool step_phys(){')
        lo=src.index('double first=t;int bi=-1,bj=-1;',begin)
        hi=src.index('if(bi<0)break;',lo)
        scan=src[lo:hi]
        helper='''struct Contact{double time;int firstPod,secondPod;};
        Contact firstContact(double t)const{'''+scan+'''
            return{first,bi,bj};
        }
        '''
        src=src[:lo]+'''Contact pair=cached.time<0?firstContact(t):cached;
            cached.time=-1;double first=pair.time;int bi=pair.firstPod,bj=pair.secondPod;
            '''+src[hi:]
        src=single(src,'bool step_phys(){',helper+'bool step_phys(Contact cached={-1,-1,-1}){')
        start=src.index('Q(i,4)Q(j,i){V2 d=pv(q[i])-pv(q[j])',src.index('AI B stp('))
        stop=src.index('g.turn++;g.ev_coll=0;',start)
        src=src[:start]+'''auto pair=g.firstContact(1.);
            if(pair.firstPod>=0)R g.step_phys(pair);
            '''+src[stop:]
    if 'steering' in flags:
        # A tree node has one immutable world and role order during a decision.
        # Heavily visited nodes often expand multiple joint actions with the
        # same individual pod control. Reuse its exact angle and thrust.
        src=single(src,'AI B stp(C G&g0,G&g,C Y*o,I a0,I a1){','''struct SteeringMemo{
            const G* world;U epoch;unsigned mask[4];D heading[4][8];I power[4][8];
        };
        SteeringMemo steeringMemo[512];
        U steeringEpoch;
        AI B stp(C G&g0,G&g,C Y*o,I a0,I a1,I oldVisits=0){''')
        src=single(src,'J*q=g.PD;Z(t)Z2{I i=o[2*t+k],a=t?a1:a0;D n;I h=v5_pr8_step(TR,g0,i,o[2-2*t],!k,k?a&7:a>>3,n);', '''J*q=g.PD;
        SteeringMemo* memo=nullptr;
        if(oldVisits>=8){
            U key=(U)&g0;
            memo=&steeringMemo[((key>>6)^(key>>16))&511];
            if(memo->world!=&g0||memo->epoch!=steeringEpoch){
                memo->world=&g0;memo->epoch=steeringEpoch;
                for(unsigned& flags:memo->mask)flags=0;
            }
        }
        Z(t)Z2{
            I i=o[2*t+k],a=t?a1:a0,action=k?a&7:a>>3;D n;I h;
            if(memo&&(memo->mask[i]&(1u<<action))){
                n=memo->heading[i][action];h=memo->power[i][action];
            }else{
                h=v5_pr8_step(TR,g0,i,o[2-2*t],!k,action,n);
                if(memo){memo->heading[i][action]=n;memo->power[i][action]=h;memo->mask[i]|=1u<<action;}
            }''')
        src=single(src,'stp(X.g,Z.g,X.o,a,b)', 'stp(X.g,Z.g,X.o,a,b,X.n)')
        src=single(src,'T0=ns();if(n==1)', 'T0=ns();++steeringEpoch;if(n==1)')
    if 'post' in flags:
        src=module(HERE.parent/'command_model/build.py','performance_commands').fast_post(src)
    if 'zeros' in flags:
        # Skipping an all-zero activation block preserves every original dot product.
        src=single(src,'for(I i=0;i<L.n;i+=16){vK v0=', '''for(I i=0;i<L.n;i+=16){
        __m128i input=_mm_loadu_si128((const __m128i*)(q.u+i));
        if(_mm_testz_si128(input,input)){P+=128*N;continue;}
        vK v0=''')
        src=single(src,'}else{v8(L.n){vK v0=', '''}else{v8(L.n){
        __m128i input=_mm_loadu_si128((const __m128i*)(q.s+i));
        if(_mm_testz_si128(input,input)){P+=64*N;continue;}
        vK v0=''')
    if 'journal' in flags:
        # Retained nodes keep their original world and evaluation. Save the
        # mutable action metadata densely in visitation order. Outside the
        # root, edges written by the response search always change from -1.
        src=single(src,'phaseCount, phaseStamp,','phaseCount, phaseStamp, phaseWrites,')
        src=single(src,'inline void saveNode(int x) {',
                   'static_assert(KM*KM+CN<=KC);\ninline void saveNode(int x) {')
        src=single(src,'''    QU[phaseCount++]=x;
    P2[x]=PL[x];
    const N& n=PL[x];
    if (n.id>=0) memcpy(K2+n.id,KD+n.id,n.k[0]*n.k[1]*sizeof(int));''','''    N& backup=P2[phaseCount];
    QU[phaseCount++]=x;
    const N& n=PL[x];
    backup.n=n.n;backup.id=n.id;
    for(int side=0;side<2;++side){
        backup.k[side]=n.k[side];
        memcpy(backup.c[side],n.c[side],n.k[side]*sizeof(A));
    }
    if(!x && n.id>=0)memcpy(K2,KD+n.id,n.k[0]*n.k[1]*sizeof(int));''')
        src=single(src,'phaseEdges=KU;phaseCount=0;', 'phaseEdges=KU;phaseCount=phaseWrites=0;')
        src=single(src,'''        const N& n=P2[x];
        PL[x]=n;
        if (n.id>=0) memcpy(KD+n.id,K2+n.id,n.k[0]*n.k[1]*sizeof(int));
    }
    UN=phaseSize;''','''        const N& n=P2[i];
        N& dest=PL[x];
        dest.n=n.n;dest.id=n.id;
        for(int side=0;side<2;++side){
            dest.k[side]=n.k[side];
            memcpy(dest.c[side],n.c[side],n.k[side]*sizeof(A));
        }
        if(!x && n.id>=0)memcpy(KD+n.id,K2,n.k[0]*n.k[1]*sizeof(int));
    }
    for(int i=0;i<phaseWrites;++i)KD[K2[KM*KM+i]]=-1;
    UN=phaseSize;''')
        src=single(src,'if(UN>=CN)R 0;KD[s]=ex(','''if(UN>=CN)R 0;
        if(phaseSize && x && s<phaseEdges)K2[KM*KM+phaseWrites++]=s;
        KD[s]=ex(''')
    if 'cache' in flags:
        # The hash selects a slot. The complete input and available output heads
        # must match before reusing any result. All input features are IEEE floats.
        start='void forward(NC F*x,F*lo,F*va=0)NC{'
        src=single(src,start,start+'''struct CacheLine{alignas(32)F input[224],policy[30],value;U h,mask;};
            static CacheLine slots[2048];U h=0;
            for(int id:{2,13,47,71,106,123,147,193}){U u;memcpy(&u,x+id,4);h=_mm_crc32_u32(h,u);}
            CacheLine&line=slots[h&2047];U want=(lo?1:0)|(va?2:0);
            bool same=line.mask&&line.h==h&&!memcmp(line.input,x,sizeof line.input);
            if(same&&(line.mask&want)==want){if(lo)memcpy(lo,line.policy,sizeof line.policy);
                if(va)*va=line.value;return;}
            if(!same){memcpy(line.input,x,sizeof line.input);line.h=h;line.mask=0;}
            ''')
        src=single(src,'*va=fl&1?tanhf(s):s;}}bool load(',
                   '*va=fl&1?tanhf(s):s;}if(lo)memcpy(line.policy,lo,sizeof line.policy);if(va)line.value=*va;line.mask|=want;}bool load(')
    if 'tile64' in flags or 'tile16' in flags:
        if 'fixed' in flags or {'tile64','tile16'}<=flags:
            raise ValueError('The NN tile shape must have one definition')
        if 'tile64' in flags:
            src=single(src,'NR r>=32?32:r>=16?16:8;','NR r>=64?64:r>=32?32:r>=16?16:8;')
            src=single(src,'I o=0;for(;o+32<=L.p;o+=32)vS(4);',
                       'I o=0;for(;o+64<=L.p;o+=64)vS(8);if(o+32<=L.p)vS(4),o+=32;')
        else:
            src=single(src,'NR r>=32?32:r>=16?16:8;','NR r>=16?16:8;')
            src=single(src,'for(;o+32<=L.p;o+=32)vS(4);if(o+16<=L.p)vS(2),o+=16;',
                       'for(;o+16<=L.p;o+=16)vS(2);')
    if 'weight16' in flags:
        # Signed-16 activations use signed-8 weights. Widen immutable weights once
        # at load, keeping the original lane arrangement, accumulation order and scales.
        src=single(src,'F*b,*k,*r;C*c;','F*b,*k,*r;C*c;S*wide;')
        src=single(src,'}else{v8(L.n){vK v0=', '}else{NC S*wide=L.wide+(Z)o*L.n;v8(L.n){vK v0=')
        for off in (0,16,32,48):
            old='vE(P'+(f'+{off}' if off else '')+')'
            new='vD(wide'+(f'+{off}' if off else '')+')'
            src=single(src,old,new)
        src=single(src,'P+=64;}}vN vx=', 'wide+=64;}}vN vx=')
        src=single(src,'}if(x!=R0)ok=0;', '''}if(z.m){Z length=(Z)z.p*z.n;
            z.wide=(S*)al(length*sizeof(S));for(Z j=0;j<length;++j)z.wide[j]=z.c[j];}
            if(x!=R0)ok=0;''')
    if 'fixed' in flags:
        src=single(src,'template<I N,bool A,bool U8>__attribute__',
                   'template<I N,bool A,bool U8,I stride=0>__attribute__')
        start=src.index('void pn(NC L0&L,')
        end=src.index('template<bool A,bool U8>static',start)
        body=src[start:end].replace('L.n','(stride?stride:L.n)')
        src=src[:start]+body+src[end:]
        src=single(src,'void lw(NC L0&L,NC Q0&q,F*y){I o=0;', '''void lw(NC L0&L,NC Q0&q,F*y){
          if constexpr(U8){
            if(L.n==160&&L.p==224){for(I j=0;j<224;j+=32)pn<4,A,U8,160>(L,j,q,y);return;}
            if(L.n==112&&L.p==160){for(I j=0;j<160;j+=32)pn<4,A,U8,112>(L,j,q,y);return;}
          }else{
            if(L.n==224&&L.p==160){for(I j=0;j<160;j+=32)pn<4,A,U8,224>(L,j,q,y);return;}
            if(L.n==160&&(L.p==32||L.p==48)){pn<4,A,U8,160>(L,0,q,y);
              if(L.p==48)pn<2,A,U8,160>(L,32,q,y);return;}
          }I o=0;''')
    if 'geometry' in flags:
        # A single process owns one race and sets these once from the input map.
        # Every tree node and observation hypothesis uses the same layout.
        src=single(src,'struct Game{int n=0,laps=3,total=0,maxt=200,max_turns=MAX_TURNS;int cx[MAXCP]={},cy[MAXCP]={};',
                   'struct Game{static __inline__ int n=0,laps=3,total=0,maxt=200,max_turns=MAX_TURNS;static __inline__ int cx[MAXCP]={},cy[MAXCP]={};')
    if 'compact' in flags:
        # U8 input is in [0,255]. Recombine two intermediate 16-bit sums before
        # widening only for proven layers of this exact frozen rANS stream.
        guide=weight_bounds(src)['layers']
        safe=[e['layer'] for e in guide if e['residual'] and e['intermediate_abs_max'][0]<=32767]
        if not safe:raise ValueError('No residual layer fits narrower accumulation')
        src=single(src,'F*b,*k,*r;C*c;','F*b,*k,*r;C*c;bool narrow;')
        src=single(src,'z.m=!u8;', 'z.m=!u8;z.narrow='+ '||'.join('l=='+str(i) for i in safe)+';')
        if 'fixed' in flags:
            src=single(src,'bool U8,I stride=0>__attribute__','bool U8,I stride=0,bool Compact=false>__attribute__')
            src=re.sub(r'pn<(\d+),A,U8,(\d+)>',r'pn<\1,A,U8,\2,Compact>',src)
        else:
            src=single(src,'bool U8>__attribute__','bool U8,I stride=0,bool Compact=false>__attribute__')
        src=single(src,'template<bool A,bool U8>static','template<bool A,bool U8,bool Compact=false>static')
        src=single(src,'#define vS(j) pn<j,A,U8>','#define vS(j) pn<j,A,U8,0,Compact>')
        src=single(src,'if(!L.m)lw<A,1>(L,q,y);',
                   'if(!L.m){if(L.narrow)lw<A,1,true>(L,q,y);else lw<A,1,false>(L,q,y);}')
        src=single(src,'a[k]=vA(a[k],vA(vW(s0,o1),vW(s1,o1)));',
                   'if constexpr(Compact)a[k]=vA(a[k],vW(v2(s0,s1),o1));else a[k]=vA(a[k],vA(vW(s0,o1),vW(s1,o1)));')
    if 'math' in flags:
        # The bot never examines errno; IEEE results and exception modes remain GCC defaults.
        src='#pragma GCC optimize("no-math-errno")\n'+src
        old='inline double short_angle(double a0,double a1){double da=std::fmod(a1-a0,TWO_PI);return std::fmod(2*da,TWO_PI)-da;}'
        new='''inline double modTurn(double x){double a=std::fabs(x);if(a<TWO_PI)return x;
                if(a<2*TWO_PI)return std::copysign(a-TWO_PI,x);return std::fmod(x,TWO_PI);}
                inline double short_angle(double a0,double a1){double da=modTurn(a1-a0);return modTurn(2*da)-da;}'''
        src=single(src,old,new)
        src=single(src,'std::fmod(std::fmod(ar,TWO_PI)+TWO_PI,TWO_PI)','modTurn(modTurn(ar)+TWO_PI)')
    if 'sparse' in flags:
        src='#include <cstddef>\n'+src
        src=single(src,'P2[u]=PL[c];P2[u].id=-1;', '''N&dst=P2[u];const N&src=PL[c];
            memcpy(&dst,&src,offsetof(N,c));for(int side=0;side<2;++side)
                memcpy(dst.c[side],src.c[side],sizeof(A)*src.k[side]);dst.id=-1;''')
        src=single(src,'F W[KM*KM]={},e=0;', 'F W[KM*KM],e=0;')
    if 'select' in flags:
        start=src.index('AI I pk(C N&X,I p,F q){')
        original_end=src.index('R b;}',start)+len('R b;}')
        src=src[:start]+'''AI I pk(C N&X,I p,F q){
            const A*c=X.c[p];I count=X.k[p],best=0,i=0;
            F f=(p?-X.v:X.v)-T.f,highest=-1e30f,values[KM];
            __m128 qs=_mm_set1_ps(q),fs=_mm_set1_ps(f),one=_mm_set1_ps(1);
            for(;i+4<=count;i+=4){
                __m128 a=_mm_castsi128_ps(_mm_loadu_si128((const __m128i*)(c+i)));
                __m128 b=_mm_castsi128_ps(_mm_loadu_si128((const __m128i*)(c+i+1)));
                __m128 n=_mm_castsi128_ps(_mm_loadu_si128((const __m128i*)(c+i+2)));
                __m128 spare=_mm_castsi128_ps(_mm_loadu_si128((const __m128i*)(c+i+3)));
                _MM_TRANSPOSE4_PS(a,b,n,spare);
                __m128i ints=_mm_castps_si128(n);
                __m128 nf=_mm_cvtepi32_ps(ints),nz=_mm_castsi128_ps(_mm_cmpgt_epi32(ints,_mm_setzero_si128()));
                __m128 visited=_mm_add_ps(_mm_div_ps(b,_mm_max_ps(nf,one)),_mm_div_ps(_mm_mul_ps(qs,a),
                    _mm_cvtepi32_ps(_mm_add_epi32(ints,_mm_set1_epi32(1)))));
                _mm_storeu_ps(values+i,_mm_blendv_ps(_mm_fmadd_ps(qs,a,fs),visited,nz));
            }
            for(;i<count;++i)values[i]=c[i].N?c[i].W/c[i].N+q*c[i].P/(1+c[i].N):f+q*c[i].P;
            for(i=0;i<count;++i)if(values[i]>highest)highest=values[i],best=i;return best;
        }'''+src[original_end:]
    return src


def pack(family,src,spar=None):
    if family=='v102':return pack_lines(shorten(src))
    if family=='f2b':
        builder=module(HERE.parent/'forecast/build.py','forecast_performance_packer')
        # Reuse the candidate's token dictionary and exact production packer.
        # The injection happens at its first packing operation, after source generation.
        new='\n'.join(l.strip() for l in src.split('\n') if not l.strip().startswith('//'))
        builder.shorten=lambda _:shorten(new)
        return builder.build(spar.read_bytes(),forecast_ms=44.,total_ms=62.,version=3)[0]
    return module(HERE.parent/'continuous/build.py','pulse_performance_packer').pack_submission(src)[0]
