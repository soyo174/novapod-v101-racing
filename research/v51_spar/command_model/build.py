"""Build variants that avoid discarded physics work or model the final emitted command."""
import argparse
from hashlib import sha256
from importlib.util import module_from_spec,spec_from_file_location
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
spec=spec_from_file_location('forecast_strategy',HERE.parent/'forecast/build.py')
forecast=module_from_spec(spec)
spec.loader.exec_module(forecast)
from timing import single


def fast_post(source, active=None):
    # Without a shield, the initial simulation affects only the gate-adjustment
    # branch. Its four other guards depend solely on the pre-turn state.
    start=source.index('void po(C G&g0,')
    end=source.index('#if SB_RESCUE',start)
    body=source[start:end]
    body=single(body,'{G s=g0;', '''{
    I d[4];
    B hasShield=o[0].TH==TS||o[1].TH==TS;
    if(!hasShield){
        if(!g0.turn)R;
        v5_order(TR,g0,0,d);
        C P&p=g0.PD[*d];C M&m=o[*d];
        if((m.TH<=0&&m.TH!=TB)||p.scd||N2(CP[p.NX]-pv(p))>24025e2)R;
    }
    G s=g0;''')
    body=single(body,'I d[4];if(o[0].TH==TS||o[1].TH==TS){','if(hasShield){')
    body=single(body,'if(!g0.turn)R;v5_order(TR,g0,0,d);','if(!g0.turn)R;if(hasShield)v5_order(TR,g0,0,d);')
    prefix=source[:start]
    if active:
        prefix=''.join((prefix,'\nbool ',active,';\n'))
        body=single(body,'if(!hasShield){',f'if(!hasShield&&{active}){{')
        body=single(body,'if(hasShield)v5_order',f'if(hasShield||!{active})v5_order')
    return prefix+body+source[end:]


def emitted_root(source):
    source=single(source,'bool useCorrected[64];','bool useCorrected[64], adjustedOwn[64]; M actualOwn[64][2];')
    source=single(source,'''M moves[4]={correctedCommand[row][0],correctedCommand[row][1]};
    da(root.g,root.o,1,column,moves+2);''','''M moves[4];
    if(useCorrected[row]){moves[0]=correctedCommand[row][0];moves[1]=correctedCommand[row][1];}
    else da(root.g,root.o,0,row,moves);
    if(column<64 && adjustedOwn[column]){moves[2]=actualOwn[column][0];moves[3]=actualOwn[column][1];}
    else da(root.g,root.o,1,column,moves+2);''')
    source=single(source,'&& &X==PL && useCorrected[a]?',
                  '&& &X==PL && (useCorrected[a] || (b<64 && adjustedOwn[b]))?')
    source=single(source,'    responseRoot(rows,nr);','    responseRoot(rows,nr);\n    memset(useCorrected,0,sizeof useCorrected);')
    source=single(source,'    widenRoot(first,', (HERE/'emitted.inc').read_text('utf8')+'\n    widenRoot(first,')
    return source


def calibrated_ranks(source):
    source=single(source,'float recovery=.7f, theirLastValue;', '''float recovery=.7f, theirLastValue;
    float rankHistory[2][4]={}; int priorRanks[4], rankCount, priorContact;''')
    source=single(source,'        if(best>=0&&bestError<2.4) {','''        if(oldCount && best>=0 && bestError<2.4){
            float* histogram=rankHistory[priorContact];
            for(int i=0;i<4;++i) histogram[i]*=.98f;
            for(int i=0;i<rankCount;++i) if(priorRanks[i]==best) histogram[i]+=1;
        }
        if(best>=0&&bestError<2.4) {''')
    return single(source,'    M expectedOwn[2];','''    double nearest=1e30;
    for(int i=0;i<2;++i)for(int j=2;j<4;++j)
        nearest=min(nearest,N2(pv(CU.pod[i])-pv(CU.pod[j])));
    priorContact=nearest<4000000.;
    rankCount=nr;
    float totalSeen=0;
    for(int i=0;i<nr;++i){
        priorRanks[i]=PL->c[0][rows[i]].a;
        totalSeen+=rankHistory[priorContact][i];
    }
    if(emergency<0)for(int i=0;i<nr;++i)
        weight[i]=(12*weight[i]+rankHistory[priorContact][i])/(12+totalSeen);
    M expectedOwn[2];''')


def conservative_response(source):
    # When the opponent's recent actions are hard to recover, give plausible
    # alternatives more weight and prefer replies with fewer large downside risks.
    source=single(source,'    while(ms()<forecastEnd) {','''    if(turn>8&&emergency<0)
        forecastEnd*=1.f-.30f*std::clamp((.63f-accuracy)/.39f,0.f,1.f);
    while(ms()<forecastEnd) {''')
    source=single(source,'    M expectedOwn[2];','''    float ambiguity=emergency<0?std::clamp((.66f-accuracy)*1.1f,0.f,.36f):0.f;
    for(int i=0;i<nr;++i)weight[i]=(1-ambiguity)*weight[i]+ambiguity/nr;
    M expectedOwn[2];''')
    source=single(source,'    auto measure=[&](int col) {\n        float q=0;',
                  '    auto measure=[&](int col) {\n        float q=0,worst=10;')
    source=single(source,'            q+=weight[i]*cell;', '''            q+=weight[i]*cell;
            worst=min(worst,cell);''')
    return single(source,'        return estimate[col]=q;','        return estimate[col]=q+ambiguity*.45f*(worst-q);')


def response_game(source, method):
    if method=='softmin':
        source=single(source,'        float q=0,worst=10;',
                      '        float q=0,worst=10,replies[4];')
        source=single(source,'            worst=min(worst,cell);',
                      '            worst=min(worst,replies[i]=cell);')
        return single(source,'        return estimate[col]=q+ambiguity*.45f*(worst-q);','''        float temperature=.26f-.35f*ambiguity,mass=0;
        for(int i=0;i<nr;++i)mass+=weight[i]*fe((worst-replies[i])/temperature);
        float risk=worst-temperature*logf(mass);
        return estimate[col]=q+min(.9f,2.5f*ambiguity)*(risk-q);''')

    source=single(source,'    auto measure=[&](int col) {\n        float q=0,worst=10;', '''    float payoffMatrix[4][KM];
    auto measure=[&](int col) {''')
    source=single(source,'''            q+=weight[i]*cell;
            worst=min(worst,cell);''','''            payoffMatrix[i][col]=cell;''')
    source=single(source,'''        return estimate[col]=q+ambiguity*.45f*(worst-q);
    };
    for(int j=0;j<columnCount;++j)measure(j);''', '''    };
    auto rankReplies=[&] {
        for(int c=0;c<nActive;++c)measure(active[c]);
        float opponent[4];
        copy_n(weight,nr,opponent);
        // At each elimination, fit a mixed reply on the surviving actions.
        // A hotter opponent response retains more of the forecast prior.
        float temperature=.26f-.35f*ambiguity;
        auto columnScores=[&] {
            float highest=-1e30f;
            for(int c=0;c<nActive;++c) {
                int col=active[c];
                float value=0;
                for(int i=0;i<nr;++i)value+=opponent[i]*payoffMatrix[i][col];
                highest=max(highest,estimate[col]=value);
            }
            return highest;
        };
        if(nr>1&&nActive>1)for(int step=0;step<24;++step) {
            float highest=columnScores(), expected[4]={},total=0;
            for(int c=0;c<nActive;++c) {
                int col=active[c];
                float own=fe((estimate[col]-highest)*8.f);
                for(int i=0;i<nr;++i)expected[i]+=own*payoffMatrix[i][col];
                total+=own;
            }
            float low=*min_element(expected,expected+nr),prob[4],mass=0;
            for(int i=0;i<nr;++i)mass+=(prob[i]=weight[i]*fe((low-expected[i])/(total*temperature)));
            float change=0;
            for(int i=0;i<nr;++i) {
                float delta=prob[i]/mass-opponent[i];
                opponent[i]+=.18f*delta;
                change=max(change,fabsf(delta));
            }
            if(change<.0005f)break;
        }
        columnScores();
    };
    rankReplies();''')
    source=single(source,'            for(int c=0;c<nActive;++c) measure(active[c]);','            rankReplies();')
    return single(source,'    for(int c=0;c<nActive;++c) measure(active[c]);','    rankReplies();')


def simultaneous_search(source):
    # Search in our own perspective with the same value model and time budget.
    # The saved tree therefore stays in the same perspective on later turns.
    search=source.index('void counterSearch(int turn,')
    begin=source.index('    exchangeTeams(CU);',search)
    end=source.index('\n}\n',begin)
    return source[:begin]+'''    int match=turn>1?mt():-1;
    if(match>0)kp(match);
    else {
        UN=1;KU=0;*PL={};PL->g=CU;PL->n=1;PL->id=-1;
        ev(*PL,0);
    }
    double end=turn==1?765.:61.;
    while(ms()<end) {
        bool ok=true;
        for(int i=0;i<8;++i)if(!it()){ok=false;break;}
        if(!ok)break;
    }
    int other=0;
    int action=dc(other);
    da(CU,PL->o,0,PL->c[0][action].a,own);
    da(CU,PL->o,1,PL->c[1][other].a,theirs);
    LV=PL->v;'''+source[end:]


def confidence_gate(source):
    return single(source,
                  '    for(int j=0;j<columnCount;++j) {\n        int action=PL->c[1][j].a;',
                  '''    // Outside the opening, trust the corrective simulation when
    // the recent opponent forecast or its reconstructed actions fit.
    if(turn<12 || accuracy>=.54f || (accuracy>=.43f && recovery>=.86f))
    for(int j=0;j<columnCount;++j) {
        int action=PL->c[1][j].a;''')


def trim_test_metadata(source):
    for name in ('NN_WEIGHTS_N_CHARS','NN_WEIGHTS_HASH_CHARS','NN_WEIGHTS_HASH_W','NN_WEIGHTS_TAG'):
        if source.count(name)==1:
            source=re.sub(r'^#define '+name+r' [^\n]*\n','',source,flags=re.MULTILINE)
    if source.count('SB_QUIET')==2:
        source=single(source,'#ifndef SB_QUIET\n#define SB_QUIET 0\n#endif\n','')
    return source


def freeze_platform_clock(source):
    # The private benchmark uses the release clock defaults for both roles.
    # Drop the local override paths from its combined translation unit.
    source=single(source,'D EB=-1,EB1=-1;','')
    source=single(source,'J g=[](C char*k){J e=getenv(k);R e?atof(e):-1.;};'
                  'EB=g("MPR_BUDGET");EB1=g("MPR_BUDGET1");','')
    source=single(source,'if(n==1)R EB1>0?EB1:680;if(EB>0)R EB;','if(n==1)R 680;')
    source=single(source,'D b1=EB>0?EB:47,rb=b1>25?9:b1*.22;','')
    source=single(source,'K0|=SB_ITLIM?X1>=900:ms()>=rb','K0|=ms()>=9')
    source=single(source,'if(!SB_ITLIM&&!(h&63)','if(!(h&63)')
    source=single(source,'I l=n==1?SB_ITLIM1:SB_ITLIM;D b=bud(n);while((l?i<l:ms()<b)&&it()){'
                  'i++;if(!l){Q(k,7){if(!it())goto dn;i++;}}}',
                  'D b=bud(n);while(ms()<b&&it()){i++;Q(k,7){if(!it())goto dn;i++;}}')
    source=single(source,'#ifndef SB_ITLIM\n#define SB_ITLIM 0\n#endif\n','')
    return single(source,'#ifndef SB_ITLIM1\n#define SB_ITLIM1 SB_ITLIM\n#endif\n','')


def response_temperature(source, temperature):
    source=single(source,'void bp(N&X,I d,C F l[30]){','bool responsePriors;\nvoid bp(N&X,I d,C F l[30]){')
    source=single(source,'F f=1/T.t;Y m[2][2][8];lg(X.g,X.o,m);',
                  f'F f=1/T.t,replyTemp=responsePriors?1.f/{temperature}f:f;Y m[2][2][8];lg(X.g,X.o,m);')
    source=single(source,'l+14,m[1],f,X.c[1]);','l+14,m[1],replyTemp,X.c[1]);')
    source=single(source,'l+14*t,m[t],f,X.c[t]);','l+14*t,m[t],t?replyTemp:f,X.c[t]);')
    source=single(source,'    responseRoot(rows,nr);','    responseRoot(rows,nr);responsePriors=true;')
    return single(source,'    restoreForecast();','    responsePriors=false;restoreForecast();')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('spar',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--emitted',action='store_true')
    p.add_argument('--calibrate-ranks',action='store_true')
    p.add_argument('--robust',action='store_true')
    p.add_argument('--journal',action='store_true')
    p.add_argument('--runtime',choices=('compact_math','steering_compact_math','contact_compact_math',
                                         'sqrtlut','sqrtlut_compact_math'))
    p.add_argument('--readout',type=Path,help='Apply frozen response value corrections')
    p.add_argument('--response-temp',type=float,help='Change the own-policy temperature during the reply search')
    p.add_argument('--rescue-window',type=int,help='Try the checkpoint rescue at this many turns remaining')
    p.add_argument('--reply-game',choices=('qre','softmin','simultaneous'),
                   help='Choose a root response solver or simultaneous search')
    p.add_argument('--confidence-gate',action='store_true')
    p.add_argument('--expanded',action='store_true')
    p.add_argument('--dual-seat',type=int,choices=(0,1))
    p.add_argument('--perf',action='store_true',help='Emit per-turn workload counters for a private test')
    args=p.parse_args()
    if args.confidence_gate and not args.emitted:
        p.error('--confidence-gate requires --emitted')
    if args.reply_game and not args.robust:
        p.error('--reply-game requires --robust')
    if args.reply_game=='simultaneous' and (args.perf or args.response_temp is not None):
        p.error('The simultaneous search has no forecast or forced response phase')
    def transform(text):
        dual=args.dual_seat is not None
        text=fast_post(text,'candidateOutput' if dual else None)
        if args.calibrate_ranks:
            text=calibrated_ranks(text)
        if args.robust:
            text=conservative_response(text)
        if args.reply_game in ('qre','softmin'):
            text=response_game(text,args.reply_game)
        if args.emitted:
            text=emitted_root(text)
            if args.confidence_gate:
                text=confidence_gate(text)
        if args.response_temp is not None:
            if args.response_temp<=0:
                p.error('Response temperature must be positive')
            text=response_temperature(text,args.response_temp)
        if args.rescue_window is not None:
            text=single(text,'CU.timer[0]<19 && r16(rescueAction',
                        f'CU.timer[0]<={args.rescue_window} && r16(rescueAction')
        if args.reply_game=='simultaneous':
            text=simultaneous_search(text)
        if args.readout:
            sys.path.insert(0,str(HERE.parent/'weights'))
            from response_value import add_readout
            fit=json.loads(args.readout.read_bytes())
            if not dual and not args.perf and sha256(text.encode()).hexdigest()!=fit['backbone_sha256']:
                raise ValueError('Readout was trained for a different backbone')
            text=add_readout(text,fit)
        if args.journal or args.runtime:
            sys.path.insert(0,str(HERE.parent/'performance'))
            from transform import transform as optimize
            flags=set(args.runtime.split('_')) if args.runtime else set()
            if args.journal:
                flags.add('journal')
            text=optimize(text,flags)
            if dual and args.runtime:
                # The opposite role retains the original kernels in official tests.
                text=freeze_platform_clock(text)
                text=single(text,'bool candidateOutput;\n','')
                text=single(text,'namespace nn{','bool candidateOutput;\nnamespace nn{')
                if 'compact' in flags:
                    text=single(text,'if(L.narrow)lw<A,1,true>',
                                'if(candidateOutput&&L.narrow)lw<A,1,true>')
                if 'math' in flags:
                    text=single(text,'inline double modTurn(double x){double a=',
                                'inline double modTurn(double x){if(!candidateOutput)return std::fmod(x,TWO_PI);double a=')
                if 'sqrtlut' in flags:
                    text=single(text,'(unsigned(X.n)<1024?visitSqrt.table[X.n]',
                                '(candidateOutput&&unsigned(X.n)<1024?visitSqrt.table[X.n]')
                if 'steering' in flags:
                    text=single(text,'if(oldVisits>=8){','if(candidateOutput&&oldVisits>=8){')
                if 'contact' in flags:
                    text=single(text,'''auto pair=g.firstContact(1.);
            if(pair.firstPod>=0)R g.step_phys(pair);''','''if(candidateOutput){
            auto pair=g.firstContact(1.);
            if(pair.firstPod>=0)R g.step_phys(pair);
        }else Q(i,4)Q(j,i){
            V2 d=pv(q[i])-pv(q[j]),v=vv(q[i])-vv(q[j]);
            D c=N2(d)-64e4,b=DT(d,v),a=N2(v),s=b*b-a*c;
            if(c<=0||(b<0&&s>=0&&-b-sqrt(s)<=a))R g.step_phys();
        }''')
        if dual:
            text=trim_test_metadata(text)
            text=single(text,'if(useForecast){counterSearch','candidateOutput=useForecast;if(useForecast){counterSearch')
            text=single(text,'" F2B"','" Emit"')
        return text
    stages=360 if (args.dual_seat is not None and args.runtime) or args.reply_game else 240
    src,units=forecast.build(args.spar.read_bytes(),45,61,3,expanded=args.expanded,
                             dual_seat=args.dual_seat,perf=args.perf,transform=transform,packing_stages=stages)
    args.output.write_bytes(src.encode())
    print(units,flush=True)


if __name__=='__main__':
    main()
