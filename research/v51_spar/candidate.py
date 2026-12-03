"""Build a simultaneous-move best response using the supplied V51a policy/value model."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from timing import pack_lines, single

HERE = Path(__file__).resolve().parent
SPAR = 'f9f22246adf3ac39f861a4a0f96f9c447bce42798ebd9b1340a8ae0e4dd126b3'


def build(original, share):
    if sha256(original).hexdigest() != SPAR:
        raise ValueError('Unexpected sparring source')
    code = original.decode('utf8').replace('\r\n', '\n')
    code = single(code, 'B it(){', 'B it(int forcedRow=-1){')
    code = single(code, 'i=pk(X,0,q),j=pk(X,1,q)', 'i=(!d&&forcedRow>=0)?forcedRow:pk(X,0,q),j=pk(X,1,q)')
    helper = (HERE / 'response.inc').read_text('utf8').replace('PREDICT_SHARE', str(share))
    helper = helper.replace('EXTEND_ROOT', '')
    # Insert before the final namespace brace. Drop the unused default budget function.
    start = code.index('D bud(I n){')
    end = code.index('#ifndef SB_NO_MAIN', start)
    code = code[:start] + helper + '\n}\n' + code[end:]
    start = code.index('sy(n);I a=0,')
    end = code.index('Z2{J&q=m[k];', start)
    code = code[:start] + 'sy(n);M m[2],e[2];counterSearch(n,m,e);po(CU,m,e);PM[0]=m[0];PM[1]=m[1];' + code[end:]
    code = code[:code.index('if(!SB_QUIET)fprintf')] + '}}\n#endif\n'
    # The packing utility preserves literal bytes and preprocessing lines.
    code = '\n'.join(l for l in code.split('\n') if not l.strip().startswith('//'))
    code = pack_lines(code)
    units = len(code.encode('utf-16-le'))//2
    return code, units


if __name__ == '__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('spar', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--share', type=float, default=.46)
    args = p.parse_args()
    if not 0<args.share<1 or args.spar.resolve()==args.output.resolve():
        p.error('Choose a separate output and a prediction share between zero and one')
    source, units = build(args.spar.read_bytes(), args.share)
    if units > 100000:
        p.error(f'{units} UTF-16 units exceeds the submission limit')
    args.output.write_bytes(source.encode())
    print(args.output.name, units, sha256(args.output.read_bytes()).hexdigest())
