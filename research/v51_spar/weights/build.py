"""Render the frozen response-phase readout as a standalone CodinGame submission."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
GOLDEN = ROOT/'versions/novapod_v102_response.cpp'
sys.path.insert(0,str(HERE.parent))
from arena_probe import shorten
from timing import pack_lines, single


def literal(value):
    value=struct.unpack('<f',struct.pack('<f',value))[0]
    text=format(value,'.9g')
    return (text if '.' in text or 'e' in text else text+'.0')+'f'


def candidate(coeff):
    code=GOLDEN.read_text('utf8')
    bias,eta,*row=map(literal,coeff)
    if len(row)!=48:raise ValueError('Expected the frozen V51a 48-dimensional scalar projection')
    helper='''void switchReadout(bool response){
        static float* base=NET.v2;static float bias=NET.vb,eta=NET.ae;
        alignas(64) static float adjusted[]={ROW};
        NET.v2=response?adjusted:base;NET.vb=response?BIAS:bias;NET.ae=response?ETA:eta;
    }
    '''.replace('ROW',','.join(row)).replace('BIAS',bias).replace('ETA',eta)
    code=single(code,'void counterSearch(',helper+'void counterSearch(')
    code=single(code,'bool clear=','switchReadout(true);bool clear=')
    code=single(code,'int best=other;','switchReadout(false);int best=other;')
    code=pack_lines(shorten(code))
    if len(code.encode('utf-16-le'))//2>100000:raise ValueError('Candidate exceeds source limit')
    return code


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path)
    p.add_argument('--fit',type=Path,default=HERE/'readout.json')
    a=p.parse_args()
    settings=json.loads(a.fit.read_bytes())
    raw=candidate(settings['selected_coefficients']).encode('utf8')
    if settings.get('source') and sha256(raw).hexdigest()!=settings['source']:
        raise ValueError('The regenerated source differs from the frozen candidate')
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_bytes(raw)
    print(a.output,len(raw.decode().encode('utf-16-le'))//2,sha256(raw).hexdigest())
