"""Build a test-only two-seat source for CodinGame's 'me' opponent option."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
import string
from candidate import HERE, SPAR
from timing import pack_lines, single

WORD = re.compile(r'''"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|[A-Za-z_]\w*''', re.ASCII)


def shorten(source):
    # Only rename identifiers defined by these two controllers. Preserve all literals.
    body = [m.group() for m in WORD.finditer(source) if m.group()[0].isalpha()]
    count = Counter(body)
    private = set(re.findall(r'\b(?:v5_\w+|V5_\w+|OBS_DIM_V5|ETA_OBS_IDX_V5)\b', source))
    private.update('exchangeTeams counterSearch rescueAction forcedRow pass_turn pass_t ev_cp ev_coll step_phys cp_seg rank_cmp best_pod limit_winner set_heading heading_deg short_angle py_atan2 seg_hits entry_s MAXCP MAX_ROT TWO_PI THR_SHIELD THR_BOOST PY_PI DEG2RAD PodGeomV5 TrackV5 primary alternate useResponse clear firstTurn'.split())
    private.update('shield passed boost sums maxt timer next max_turns aligned_width sbProbeSide'.split())
    aliases = ('z'+a+b for a in string.ascii_letters for b in string.ascii_letters)
    available = (a for a in aliases if a not in count)
    mapping = {name:next(available) for name in sorted(private) if name in count and len(name)>3}
    return WORD.sub(lambda m:mapping.get(m.group(),m.group()), source)


def dual(original, inner):
    if sha256(original).hexdigest()!=SPAR:
        raise ValueError('Unexpected sparring source')
    code=original.decode('utf8').replace('\r\n','\n')
    code=single(code,'U T0;','U T0;int pit,pnd;')
    code=single(code,'I i=UN++;','++pnd;I i=UN++;')
    code=single(code,'X.n++;}R 1;}void po','X.n++;}++pit;R 1;}void po')
    code=single(code,'T0=ns();if(n==1)','T0=ns();pit=pnd=0;if(n==1)')
    code=single(code,'B it(){','B it(int forcedRow=-1){')
    code=single(code,'i=pk(X,0,q),j=pk(X,1,q)','i=(!d&&forcedRow>=0)?forcedRow:pk(X,0,q),j=pk(X,1,q)')
    helper=(HERE/'response.inc').read_text('utf8').replace('PREDICT_SHARE','.46').replace('EXTEND_ROOT','')
    code=single(code,'D bud(I n){','\n'+helper+'\nD bud(I n){')
    # The narrower pair of starting slots belongs to physical seat zero.
    prefix='''static bool useResponse;
    if(n==1) {
        double dx=Z0[0][0]-Z0[1][0],dy=Z0[0][1]-Z0[1][1];
        useResponse=(dx*dx+dy*dy<4000000)==INNER;
    }
    if(useResponse) counterSearch(n,m,e);
    else {
    '''.replace('INNER',str(int(inner)))
    code=single(code,'F v=0;M m[2],e[2]={};','F v=0;M m[2],e[2]={};\n'+prefix)
    code=single(code,'da(CU,PL->o,0,a,m);po(CU,m,e);','da(CU,PL->o,0,a,m);}\npo(CU,m,e);')
    start=code.index('h==TS?puts("SHIELD")')
    code=code[:start]+'''if(h==TS)printf("SHIELD");else if(h==TB)printf("BOOST");else printf("%d",h);
    if(n==1)printf(useResponse?" V102":" V51a");puts("");}fflush(stdout);
    fprintf(stderr,"perf %d %d 0 %d %.0f 0 0",n-1,pit,pnd,1000*ms());
    for(J&row:Z0)for(I x:row)fprintf(stderr," %d",x);fputc('\\n',stderr);
    #ifdef REPLAY_COMMANDS
    for(J&p:PM)if(scanf("%lf%lf%d",&p.tx,&p.ty,&p.thrust)!=3)R 0;
    #endif
    }}
    #endif
    '''
    code='\n'.join(l.strip() for l in code.split('\n') if not l.strip().startswith('//'))
    return pack_lines(shorten(code))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('spar',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--seat',type=int,choices=(0,1),required=True)
    args=p.parse_args()
    text=dual(args.spar.read_bytes(),args.seat==0)
    units=len(text.encode('utf-16-le'))//2
    if units>100000:
        p.error(f'Dual source exceeds the platform limit: {units}')
    args.output.write_bytes(text.encode())
    print(args.output.name,units)
