"""Build a clean opponent-tree forecast with conditional root best responses."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import re
import string
import sys
from collections import Counter
from itertools import chain

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from arena_probe import WORD, shorten
from candidate import SPAR
from timing import pack_lines, single
from donor_kernel import TOKEN, separator


def strip_line_comments(code):
    # Preserve slashes in model literals and output strings when joining code lines.
    pieces=re.compile(r'''"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|(?P<comment>//[^\n]*)''')
    return pieces.sub(lambda match:'' if match['comment'] is not None else match[0],code)


def compress_common(code, full=False, protect_calls=False, stages=None):
    if full:
        code=code.replace('#include <math.h>\n','')
        code=code.replace('#include <new>\n','#include <new>\n#include <math.h>\n')
    boundary='#include <immintrin.h>\n#endif\n' if full else '#include <math.h>\n'
    if full:
        start=code.index(boundary)+len(boundary)
        prefix,suffix=code[:start],code[start:]
    else:
        prefix,suffix=code.split(boundary)
    lines=[line if line.startswith('#') or len(line)>12000 else TOKEN.findall(line)
           for line in suffix.split('\n')]
    aliases=set(WORD.findall(code))
    slots=(chr(0x6900+i) for i in range(1200)) if full else (
        a+b for a in string.ascii_uppercase for b in string.ascii_lowercase if a+b not in aliases)
    defs=[]
    # Replace lexically complete stretches, keeping every preprocessor argument
    # delimiter in place. Identifiers in user-defined expressions still expand.
    stop={';','{','}'}
    span=18 if stages else 11
    minimum=2 if stages else 4
    def packed(tokens):
        return tokens[0]+''.join(
            (' ' if full and len(a)>1 and a.endswith('.') and b[0].isidentifier() else separator(a,b))+b
            for a,b in zip(tokens,tokens[1:]))
    def serialize():
        if not stages:
            return '\n'.join(row if isinstance(row,str) else packed(row) if row else '' for row in lines)
        blocks=[]
        pending=[]
        for row in lines:
            if isinstance(row,str):
                if pending:
                    blocks.append(packed(pending))
                    pending.clear()
                blocks.append(row)
            else:
                pending.extend(row)
        if pending:
            blocks.append(packed(pending))
        return '\n'.join(blocks)
    for stage in range(stages or (120 if full else 50)):
        counts=Counter()
        for line in lines:
            if isinstance(line,str):continue
            for i,tok in enumerate(line):
                if tok in stop or tok[:1] in ('"',"'"):continue
                if protect_calls and tok=='(':continue
                depth=0
                for end in range(i+1,min(i+span,len(line))+1):
                    token=line[end-1]
                    if token in stop or token[:1] in ('"',"'") or token==',' and not depth:break
                    depth+=int(token=='(')-int(token==')')
                    if depth<0:break
                    if not depth:counts[tuple(line[i:end])]+=1
        ranked=[]
        for seq,n in counts.items():
            if n<minimum:continue
            text=packed(seq); gain=n*(len(text)-(1 if full else 2))-len(text)-12
            if gain>(2 if full else 8):ranked.append((gain,seq))
        ranked.sort(reverse=True)
        rules={}
        for _,seq in ranked[:3]:
            name=next(slots)
            rules[seq]=name
            defs.append('#define '+name+' '+packed(seq))
        if not rules:break
        for j,line in enumerate(lines):
            if isinstance(line,str):continue
            out=[];i=0
            while i<len(line):
                for n in range(min(span,len(line)-i),0,-1):
                    rep=rules.get(tuple(line[i:i+n]))
                    if rep:break
                if rep:out.append(rep);i+=n
                else:out.append(line[i]);i+=1
            lines[j]=out
        suffix=serialize()
        result=prefix+('' if full else '#include <math.h>\n')+'\n'.join(defs)+'\n'+suffix
        if len(result.encode('utf-16-le'))//2<=99500:return result
    return result


def build(original, forecast_ms=41, total_ms=60, version=1, audit=False, expanded=False,
          dual_seat=None, perf=False, transform=None, packing_stages=None):
    if sha256(original).hexdigest() != SPAR:
        raise ValueError('Unexpected original source')
    code = original.decode().replace('\r\n', '\n')
    original_text=code
    helper = (HERE / 'search.inc').read_text('utf8')
    helper = helper.replace('FORECAST_MS', str(forecast_ms)).replace('TOTAL_MS', str(total_ms))
    if version>=2:
        helper=(HERE / 'view.inc').read_text('utf8')+'\n'+helper
        helper=single(helper,'UN=KU=previousRows=0;',
                      'UN=KU=previousRows=oldCount=rivalBeliefCount=0;')
        helper=single(helper,'    updateAccuracy();','''    updateAccuracy();
    rivalView(turn);
    int emergency=-1, suggestions[2]={-1,-1};
    if(turn>1 && CU.timer[0]<19) {
        int a; M replies[2]; float v=0, previous=LV;
        LV=theirLastValue;
        if(r16(a,suggestions,v,replies))emergency=a;
        LV=previous;
    }''')
        helper=single(helper,'int match=turn>1?mt():-1;',
                      'int match=turn>1 && emergency<0?mt():-1;')
        helper=single(helper,'    double forecastEnd=', '''    for(int a : {suggestions[0],suggestions[1],emergency})if(a>=0) {
        int i=0;
        while(i<PL->k[0]&&PL->c[0][i].a!=a)++i;
        if(i<KM) {
            if(i==PL->k[0]) PL->c[0][PL->k[0]++]={.15f,0,0,a};
            else PL->c[0][i].P=max(.15f,PL->c[0][i].P);
        }
    }
    double forecastEnd=''')
        helper=single(helper,'    int rows[4]={first},nr=1;', '''    if(emergency>=0)for(int row=0;row<rowCount;++row)
        if(PL->c[0][row].a==emergency)first=row;
    theirLastValue=PL->v;
    int rows[4]={first},nr=1;''')
        helper=single(helper,'for(int i=1;i<nr;++i) weight[i]*=',
                      'if(emergency>=0&&nr>1)weight[0]=.95f;\n    for(int i=1;i<nr;++i) weight[i]*=')
        helper=single(helper,'    previousWorld=CU;','    retainForecastCommands(expectedOwn);\n    previousWorld=CU;')
        helper=single(helper,'    da(CU,PL->o,1,chosen,own);','    da(observedBefore,PL->o,1,chosen,own);')
        helper=single(helper,'    restoreForecast();','    restoreForecast();\n    CU=observedBefore;')
    phase = (HERE / 'phase.inc').read_text('utf8')
    if version>=3:
        code=single(code,'KM=T.a+6','KM=T.a+10')
        code=single(code,'void da(C G&g,','M wideMoves[12][2]; bool choseWide;\nvoid da(C G&g,')
        code=single(code,'I t,I a,M*m){Z2',
                    'I t,I a,M*m){if(t==1&&a>=64){m[0]=wideMoves[a-64][0];m[1]=wideMoves[a-64][1];return;}Z2')
        code=single(code,'I a0,I a1){g=g0;','I a0,I a1){g=g0;if(a1>=64){M moves[4];da(g0,o,0,a0,moves);da(g0,o,1,a1,moves+2);return g.step(moves);}')
        phase=single(phase,'void restoreForecast() {',(HERE/'opening.inc').read_text('utf8')+'''
void restoreForecast() {
    if(detached) {
        swap(PL,P2);swap(KD,K2);
        UN=originalNodes;KU=originalEdges;detached=false;
        return;
    }''')
        widening_source=(HERE.parent/'continuous/root.inc').read_bytes()
        if sha256(widening_source).hexdigest()!='0936f1b28b1859fc423ec490cd4c34357b27c8d8c6b4b51eb4d926772f7116df':
            raise ValueError('The frozen Pulse action generator changed')
        widening=widening_source.decode().replace('\r\n','\n')
        widening=widening[:widening.index('    int visits=1;')]+'}\n'
        widening=single(widening,'bool certain, int before[KM]','bool certain')
        widening=single(widening,'world.turn?5.5:70.','world.turn?3.8:58.')
        widening=single(widening,'    da(world,root.o,0,root.c[0][predicted].a,replies[0]);\n    da(world,root.o,0,root.c[0][alternate].a,replies[1]);',
                         '''    for(int j=0;j<2;++j) {
        replies[0][j]=correctedCommand[root.c[0][predicted].a][j];
        replies[1][j]=correctedCommand[root.c[0][alternate].a][j];
    }''')
        widening=single(widening,'root.c[1][old+added]={.26f,0,0,64+added};',
                         'root.c[1][old+added]={.02f,p.score,1,64+added};')
        helper=widening+'\n'+helper
        helper=single(helper,'    int rescueAction,hint','    choseWide=false;\n    int rescueAction,hint')
        helper=single(helper,'    phaseSize=UN;phaseEdges=KU;phaseCount=0;++phaseStamp;\n    saveNode(0);',
                      '    responseRoot(rows,nr);')
        helper=single(helper,'    float totalValue=0;', '''    widenRoot(first,rows[nr>1?1:0],defaultColumn,sharp>.67f);
    columnCount=PL->k[1];
    float totalValue=0;''')
        helper=single(helper,'    int chosen=PL->c[1][best].a;',
                      '    int chosen=PL->c[1][best].a;choseWide=chosen>=64;')
    code = single(code, 'AI I ex(C N&X', phase + '\nAI I ex(C N&X')
    response_flag='(phaseSize||detached)' if version>=3 else 'phaseSize'
    code = single(code, 'Z.tm=stp(X.g,Z.g,X.o,a,b);',
                  'Z.tm='+response_flag+' && &X==PL && useCorrected[a]?'
                  'stepCorrected(X,Z.g,a,b):stp(X.g,Z.g,X.o,a,b);')
    code = single(code, 'B it(){', 'B it(int forcedRow=-1,int forcedColumn=-1){')
    code = single(code, 'N&X=PL[x];if(d==128', 'N&X=PL[x];saveNode(x);if(d==128')
    code = single(code, 'i=pk(X,0,q),j=pk(X,1,q)',
                  'i=(!d&&forcedRow>=0)?forcedRow:pk(X,0,q),'
                  'j=(!d&&forcedColumn>=0)?forcedColumn:pk(X,1,q)')
    start = code.index('D bud(I n){')
    end = code.index('#ifndef SB_NO_MAIN', start)
    code = code[:start] + helper + '\n}\n' + code[end:]
    start = code.index('sy(n);I a=0,')
    end = code.index('Z2{J&q=m[k];',start)
    code = code[:start] + ('sy(n);M m[2],e[2];counterSearch(n,m,e);po(CU,m,e);'
                            'PM[0]=m[0];PM[1]=m[1];') + code[end:]
    if version>=3:code=single(code,'counterSearch(n,m,e);po(CU,m,e);','counterSearch(n,m,e);if(!choseWide)po(CU,m,e);')
    code = code[:code.index('if(!SB_QUIET)fprintf')] + '}}\n#endif\n'
    if dual_seat is not None:
        if audit:raise ValueError('Arena and offline replay probes are separate')
        lo=original_text.index('D bud(I n){');hi=original_text.index('#ifndef SB_NO_MAIN',lo)
        budget=original_text[lo:hi].rstrip()
        if not budget.endswith('}}'):raise ValueError('Original budget layout changed')
        code=single(code,'void counterSearch(int turn,',budget[:-1]+'\nvoid counterSearch(int turn,')
        lo=original_text.index('sy(n);')+len('sy(n);')
        hi=original_text.index('PM[0]=m[0];PM[1]=m[1];LV=v;',lo)
        old_search=single(original_text[lo:hi],'F v=0;M m[2],e[2]={};','F v=0;')
        own_post='if(!choseWide)po(CU,m,e);' if version>=3 else 'po(CU,m,e);'
        action=('sy(n);M m[2],e[2]={};static B useForecast;'
                'if(n==1){D dx=Z0[0][0]-Z0[1][0],dy=Z0[0][1]-Z0[1][1];'
                'useForecast=(dx*dx+dy*dy<4e6)=='+str(int(dual_seat==0))+';}'
                'if(useForecast){counterSearch(n,m,e);'+own_post+'}'
                'else{'+old_search+'\nLV=v;}PM[0]=m[0];PM[1]=m[1];')
        lo=code.index('sy(n);M m[2],e[2];');hi=code.index('Z2{J&q=m[k];',lo)
        code=code[:lo]+action+code[hi:]
        lo=code.index('h==TS?puts("SHIELD")')
        label='F2B' if version>=3 else 'F'+str(version)
        code=code[:lo]+'''if(h==TS)printf("SHIELD");else if(h==TB)printf("BOOST");else printf("%d",h);
        if(n==1)printf(useForecast?" LABEL":" V51a");puts("");}fflush(stdout);}}
        #endif
        '''.replace('LABEL',label)
    if audit:
        counts=('detached?originalNodes:phaseSize,detached?originalEdges:phaseEdges'
                if version>=3 else 'phaseSize,phaseEdges')
        code=single(code,'    restoreForecast();','    if(turn==1)fprintf(stderr,"opening %d %d %d %d %.2f\\n",'+counts+',UN,KU,ms());\n    restoreForecast();')
        if version>=3:
            code=single(code,'    widenRoot(first,','    int initialWidth=columnCount;\n    widenRoot(first,')
            code=single(code,'    restoreForecast();','''    fprintf(stderr,"events %d %d %d %d\\n",turn,int(detached),int(choseWide),columnCount-initialWidth);
    restoreForecast();''')
        code=single(code,'    restoreForecast();','''    fprintf(stderr,"audit %d %d",turn,nr);
        for(int i=0;i<nr;++i) {
            M* pair=correctedCommand[PL->c[0][rows[i]].a];
            for(int j=0;j<2;++j) fprintf(stderr," %.0f %.0f %d",pair[j].tx,pair[j].ty,pair[j].thrust);
        }
        fprintf(stderr,"\\n");
        restoreForecast();''')
        code=single(code,'fflush(stdout);','''fflush(stdout);
        for(M &actual : PM)if(scanf("%lf%lf%d",&actual.tx,&actual.ty,&actual.thrust)!=3)return 0;''')
    if perf:
        if dual_seat is not None or audit:raise ValueError('Separate measurement controller required')
        code=single(code,'U T0;','U T0;int pit,pnd,pfi,pfn,pun,pku,run,rku,pru,pwd;')
        code=single(code,'I i=UN++;','++pnd;I i=UN++;')
        code=single(code,'X.n++;}R 1;}void po','X.n++;}++pit;R 1;}void po')
        code=single(code,'T0=ns();if(n==1)','T0=ns();pit=pnd=pfi=pfn=pun=pku=run=rku=pru=pwd=0;if(n==1)')
        code=single(code,'if(match>0) kp(match);','if(match>0) pru=kp(match);')
        code=single(code,'    int defaultColumn=0;','    pfi=pit;pfn=pnd;pun=UN;pku=KU;\n    int defaultColumn=0;')
        code=single(code,'    restoreForecast();','    run=UN;rku=KU;'+('pwd=choseWide;' if version>=3 else '')+'\n    restoreForecast();')
        code=single(code,'fflush(stdout);','''fflush(stdout);
        fprintf(stderr,"perf %d %d %d %d %.0f %d %d",n-1,pfi,pit-pfi,pnd,ms()*1000.,pru,pwd);
        for(J& row:Z0)for(I v:row)fprintf(stderr," %d",v);
        fprintf(stderr,"\\nqueue %d %d %d %d %d %d %d\\n",n-1,pfn,pnd-pfn,pun,pku,run,rku);
        #ifdef REPLAY_COMMANDS
        for(M& past:PM)if(scanf("%lf%lf%d",&past.tx,&past.ty,&past.thrust)!=3)return 0;
        #endif
        ''')
    if transform is not None:
        code=transform(code)
    if expanded:return code,len(code.encode('utf-16-le'))//2
    if packing_stages:
        code=strip_line_comments(code)
    code = '\n'.join(line.strip() for line in code.split('\n') if not line.strip().startswith('//'))
    code = pack_lines(shorten(code))
    # Shorten only symbols introduced by these two included, reviewable files.
    private = set(re.findall(r'\b[A-Za-z]\w*\b', helper + phase, re.ASCII))
    private -= set(re.findall(r'\b[A-Za-z]\w*\b', original.decode(), re.ASCII))
    private -= {'int','long','float','double','bool','static','const','void',
                'char','alignas','decltype','return','continue','true','false',
                'memcmp','memcpy','fabs','logf','fminf','abs','sqrtf','expf',
                'atan2','clamp','min','max','std','round','swap','nullptr','for','while','else','copy_n','fill'}
    symbols = {m.group() for m in WORD.finditer(code)}
    private.update(name for name in symbols if re.fullmatch('z[A-Za-z]{2}',name))
    short = chain((a+b for a in 'uywtqhj' for b in string.ascii_letters),
                  ('u'+a+b for a in string.ascii_letters for b in string.ascii_letters))
    choices = (chr(0x5100+i) for i in range(1500)) if version>=2 else (
        name for name in short if name not in symbols)
    mapping = {name:next(choices) for name in sorted(private) if name in symbols and len(name)>2}
    if version>=3 or dual_seat is not None:
        short_private={tok for tok in symbols if re.fullmatch(r'[A-Za-z][A-Za-z0-9]',tok) and tok not in ('if','do','or')}
        short_private.update('stp pod scd total Pod turn done thr Game winner step thrust disc laps py_sq deg ncoll dvx dvy tdv DRAW finish dc_raw or0 r1d r2d b2i mpr MAX_COLL MAX_TURNS OBS_DIM_V5 ETA_OBS_IDX_V5 pass_t MAXCP wideMoves RootPair widenRoot choseWide forcedCol forward qub bounce'.split())
        for name in sorted(short_private):
            if name in symbols and name not in mapping:mapping[name]=next(choices)
    lexer=TOKEN if version>=3 or dual_seat is not None else WORD
    code = lexer.sub(lambda m:mapping.get(m.group(),m.group()), code)
    if len(code.encode('utf-16-le'))//2>100000 and not audit:
        code=(compress_common(code,True,True,packing_stages) if version>=3 and (dual_seat is not None or perf or packing_stages)
              else compress_common(code,version>=2,stages=packing_stages))
    units = len(code.encode('utf-16-le'))//2
    if units>100000 and not audit:
        raise ValueError(f'Over length limit: {units}')
    return code, units


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('original', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--forecast-ms',type=float,default=41)
    parser.add_argument('--total-ms',type=float,default=60)
    parser.add_argument('--version',type=int,choices=(1,2,3),default=1)
    parser.add_argument('--audit',action='store_true',help='Local replay only, reads executed own commands and logs rival forecasts')
    parser.add_argument('--expanded',action='store_true',help='Local source with original helper names, before submission packing')
    parser.add_argument('--dual-seat',type=int,choices=(0,1),help='Local generation of a marked two-controller arena probe')
    parser.add_argument('--perf',action='store_true',help='Separate measurement controller with per-turn stderr search/arena counters')
    args=parser.parse_args()
    text, units=build(args.original.read_bytes(),args.forecast_ms,args.total_ms,args.version,args.audit,args.expanded,args.dual_seat,args.perf)
    args.output.write_bytes(text.encode())
    print(args.output.name,units,sha256(args.output.read_bytes()).hexdigest())
