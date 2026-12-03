"""Local diagnostic for the original solver with its true past movements."""
from argparse import ArgumentParser
from pathlib import Path
from build import single,SPAR,sha256

if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('spar',type=Path)
    ap.add_argument('output',type=Path)
    a=ap.parse_args()
    raw=a.spar.read_bytes()
    if sha256(raw).hexdigest()!=SPAR:raise ValueError('Unexpected original')
    code=raw.decode().replace('\r\n','\n')
    code=single(code,'po(CU,m,e);PM[0]=m[0];','''po(CU,m,e);
    fprintf(stderr,"audit %d 1",n);
    for(M&move:m)fprintf(stderr," %.0f %.0f %d",move.tx,move.ty,move.thrust);
    fputc('\\n',stderr);
    PM[0]=m[0];''')
    code=single(code,'fflush(stdout);','''fflush(stdout);
    for(M &actual : PM)if(scanf("%lf%lf%d",&actual.tx,&actual.ty,&actual.thrust)!=3)return 0;''')
    a.output.write_bytes(code.encode())
