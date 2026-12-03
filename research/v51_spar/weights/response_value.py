"""Use a fitted value correction to rerank root replies while keeping search values native."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from timing import single


def add_readout(source, fit):
    bias,eta,*weights=fit['delta_q13']
    if len(weights)!=48:
        raise ValueError('The response value projection requires 48 coefficients')
    scale='8192.f'
    row=','.join(f'{v}/{scale}' if v else '0' for v in weights)
    helper=f'''nn::Net NET;
    F trainedShift(const F* features){{
        alignas(64) static const F residual[]={{{row}}};
        return {bias}/{scale}+({eta}/{scale})*features[NET.ei]
            +nn::vd(NET.ap[2],residual,48);
    }}
    '''
    source=single(source,'nn::Net NET;',helper)
    source=single(source,'F r,v;I n,id;','F r,v,trainedOffset;I n,id;')
    source=single(source,'F ev(N&X,I d){C G&g=X.g;','F ev(N&X,I d){X.trainedOffset=0;C G&g=X.g;')
    source=single(source,'FW(f,0,&X.v);X.v=-X.v;',
                  'FW(f,0,&X.v);X.trainedOffset=trainedShift(f);X.v=-X.v;')
    source=single(source,'FW(f,l,&X.v);}if(mn',
                  'FW(f,l,&X.v);X.trainedOffset=-trainedShift(f);}if(mn')
    source=single(source,'C I*t=g.TM;X.v=.98f', 'C I*t=g.TM;X.trainedOffset=0;X.v=.98f')
    return single(source,'    return float((T.g*sum-node.r*samples+2.0f*prior)/(samples+2));','''    // Update the one-ply value using tanh addition. The tree's backed-up
    // scores and opponent prediction retain the same scale.
    float base=-node.v;
    float offset=tanhf(std::clamp(node.trainedOffset,-.75f,.75f));
    float adjustment=std::clamp((base+offset)/(1+base*offset)-base,-.18f,.18f);
    return float((T.g*sum-node.r*samples+2.0f*prior)/(samples+2))+.55f*adjustment;''')
