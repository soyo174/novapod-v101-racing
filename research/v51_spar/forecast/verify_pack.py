"""Check that the submission dictionary preserves GCC's C++ token stream."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess

import build
from donor_kernel import TOKEN


def digest_preprocessed(compiler,code):
    run=subprocess.run([compiler,'-std=c++17','-E','-P','-x','c++','-'],
                       input=code.encode(),capture_output=True,check=True)
    data=run.stdout.decode('utf8')
    # Standard headers are complete at this point for both forms.
    if 'namespace nn{' in data:data=data[data.index('namespace nn{'):]
    return sha256('\x00'.join(TOKEN.findall(data)).encode()).hexdigest()


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('compiler')
    ap.add_argument('original',type=Path)
    ap.add_argument('submission',type=Path)
    ap.add_argument('--version',type=int,default=1)
    ap.add_argument('--forecast-ms',type=float,default=41)
    ap.add_argument('--total-ms',type=float,default=60)
    args=ap.parse_args()
    raw=[]
    pack=build.compress_common
    def capture(code,full=False,protect_calls=False,stages=None):
        if full:
            aligned=code.replace('#include <math.h>\n','').replace(
                '#include <new>\n','#include <new>\n#include <math.h>\n')
        else:aligned=code
        raw.append(aligned)
        return pack(code,full,protect_calls,stages)
    build.compress_common=capture
    source,_=build.build(args.original.read_bytes(),args.forecast_ms,args.total_ms,args.version)
    if source.encode()!=args.submission.read_bytes():raise ValueError('Frozen submission differs')
    before=digest_preprocessed(args.compiler,raw[0] if raw else source)
    after=digest_preprocessed(args.compiler,source)
    if before!=after:raise ValueError(f'Token stream differs {before} {after}')
    print('Identical post-preprocessor tokens',before)
