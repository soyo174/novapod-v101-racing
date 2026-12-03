"""Build a test-only Pulse/V51a controller pair, choosing the role by physical starting slots."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

from build import build, pack_submission, single


def dual(original, seat):
    spar=original.decode('utf8').replace('\r\n','\n')
    pulse=build(original,pack=False)
    begin=spar.index('D bud(I n){')
    end=spar.index('#ifndef SB_NO_MAIN',begin)
    budget=spar[begin:end].rstrip()
    if not budget.endswith('}}'):
        raise ValueError('Unexpected original budget function')
    pulse=single(pulse,'struct RootPair',budget[:-1]+'\nstruct RootPair')

    begin=spar.index('sy(n);')+len('sy(n);')
    end=spar.index('PM[0]=m[0];PM[1]=m[1];LV=v;',begin)
    original_search=single(spar[begin:end],'F v=0;M m[2],e[2]={};','F v=0;')
    # Both bots receive their own two pods first. The inner seat's two
    # slots are separated by 1000, the outer seat's by 3000.
    dispatch='''sy(n);M m[2],e[2]={};static bool usePulse;
    if(n==1){
        double dx=Z0[0][0]-Z0[1][0],dy=Z0[0][1]-Z0[1][1];
        usePulse=(dx*dx+dy*dy<4000000)==USE_INNER;
    }
    if(usePulse){counterSearch(n,m,e);if(!choseWide)po(CU,m,e);}
    else {ORIGINAL_SEARCH
        LV=v;
    }
    PM[0]=m[0];PM[1]=m[1];'''.replace('USE_INNER',str(int(seat==0))).replace('ORIGINAL_SEARCH',original_search)
    start=pulse.index('sy(n);M m[2],e[2];')
    stop=pulse.index('Z2{J&q=m[k];',start)
    pulse=pulse[:start]+dispatch+pulse[stop:]
    start=pulse.index('h==TS?puts("SHIELD")')
    pulse=pulse[:start]+'''if(h==TS)printf("SHIELD");else if(h==TB)printf("BOOST");else printf("%d",h);
    if(n==1)printf(usePulse?" Pulse":" V51a");puts("");}fflush(stdout);}}
#endif
'''
    return pack_submission(pulse)[0]


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('spar',type=Path)
    ap.add_argument('out',type=Path)
    ap.add_argument('--seat',required=True,type=int,choices=(0,1))
    a=ap.parse_args()
    if a.out.resolve()==a.spar.resolve():
        ap.error('A separate output is required')
    src=dual(a.spar.read_bytes(),a.seat)
    size=len(src.encode('utf-16-le'))//2
    if size>100000:
        ap.error(f'Platform limit exceeded: {size}')
    a.out.write_bytes(src.encode('utf8'))
    print(size,sha256(a.out.read_bytes()).hexdigest(),a.out.name)
