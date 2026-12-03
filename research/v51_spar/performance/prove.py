"""Bound the AVX2 intermediate sums for every packed weight lane of a frozen model."""
from functools import lru_cache
import hashlib
import math
import re


RANGES=[(161,172),(174,1563),(1565,8202),(8208,8231),(8239,8287),
        (8304,55295),(57344,64975),(65008,65278),(65280,65519)]


@lru_cache(maxsize=3)
def weight_bounds(src):
    blob=re.search(r'NN_WEIGHTS\s*\[\]\s*=\s*"(~[^"\n]+)"',src)
    if not blob:raise ValueError('Could not find embedded weights')
    blob=blob[1]
    table={c:i for i,c in enumerate(c for a,b in RANGES for c in range(a,b+1))}
    numbers=[table[ord(c)] for c in blob[1:]]
    version,precision,flags,blocks,ni,width,df,policy,value,eta=numbers[:10]
    if version!=5:raise ValueError('Unknown packed network')
    shapes=[(ni,width)]+[(width,df*2),(df,width)]*blocks+[(width,policy),(width,value)]
    floats=sum(2*o for _,o in shapes)+value+2
    p=10+3*math.ceil(precision*floats/47)
    evidence=[]
    for layer,(ins,outs) in enumerate(shapes):
        low=numbers[p]-16384;n=numbers[p+1];p+=2
        freq=numbers[p:p+n];p+=n
        symbols=[];cdf=[]
        for k,f in enumerate(freq):cdf.append(len(symbols));symbols.extend([k]*f)
        if len(symbols)!=4096:raise ValueError('Invalid rANS table')
        x=numbers[p]*63248+numbers[p+1];p+=2
        residual=0<layer<=2*blocks and max(abs(low),abs(low+n-1))<=31
        bounds=[0]*4
        for o in range(outs):
            weights=[]
            for i in range(ins):
                slot=x&4095;s=symbols[slot];x=freq[s]*(x>>12)+slot-cdf[s]
                if x<61440:x=x*63248+numbers[p];p+=1
                weights.append(low+s)
            if residual:
                # Each maddubs lane combines a pair. A 16-input packing step
                # contributes four such pairs. Test independent extrema for every lane.
                for nsteps in range(1,5):
                    for first in range(0,ins,nsteps*16):
                        window=weights[first:first+nsteps*16]
                        for lane in (0,2):
                            vals=[w for j,w in enumerate(window) if j%4 in (lane,lane+1)]
                            upper=sum(max(w,0) for w in vals);lower=sum(min(w,0) for w in vals)
                            bounds[nsteps-1]=max(bounds[nsteps-1],255*max(upper,-lower))
        if x!=61440:raise ValueError('Invalid rANS terminator')
        evidence.append(dict(layer=layer,residual=residual,encoded_min=low,encoded_max=low+n-1,
                             intermediate_abs_max=bounds))
    if p!=len(numbers):raise ValueError('Incomplete rANS decode')
    return dict(model_sha256=hashlib.sha256(blob.encode()).hexdigest(),layers=evidence)
