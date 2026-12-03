"""Evaluate the response subtree from our own network perspective at selected depths."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from arena_probe import shorten
from timing import pack_lines, single

V102=HERE.parents[2]/'versions/novapod_v102_response.cpp'


def build(mode):
    code=V102.read_text('utf8')
    code=single(code,'F ev(N&X,I d){','bool replyPhase=false;F ev(N&X,I d){')
    code=single(code,'int rescueAction,hint','replyPhase=false;int rescueAction,hint')
    code=single(code,'bool clear=','replyPhase=true;bool clear=')
    marker='}else if(d&1){xf(g,1,f,o);'
    body=(HERE/'own_policy.inc').read_text('utf8')
    body='\n'.join(l for l in body.split('\n') if not l.strip().startswith('//'))
    active='replyPhase&&(d&1)' if mode=='odd' else 'replyPhase'
    code=single(code,marker,'}else if('+active+'){'+body+marker)
    code=single(code,'if(!(d&1))bp(X,d,l);','if(!(d&1)||replyPhase)bp(X,d,l);')
    result=pack_lines(shorten(code))
    units=len(result.encode('utf-16-le'))//2
    if units>100000:
        raise ValueError(f'Candidate is too large: {units}')
    return result


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['odd','all'])
    p.add_argument('out',type=Path)
    a=p.parse_args()
    s=build(a.mode)
    a.out.write_bytes(s.encode())
    print(a.mode,len(s.encode('utf-16-le'))//2,sha256(s.encode()).hexdigest())
