"""Generate isolated, unmeasured follow-ups to V101. This command only writes C++ source."""
import argparse
from hashlib import sha256
from pathlib import Path
import shutil
import struct
from augmented_matrix import guarded
from build_candidate import TARGET, replace_once
from donor_kernel import native_network
from release_source import compact
from ship_candidate import repack
from transplant import DONOR, MODEL, value_gain
from weight_codec import original_weights


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('base',type=Path)
    p.add_argument('donor',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--compiler',default=shutil.which('g++') or 'g++')
    p.add_argument('--cover-third',action='store_true',
                   help='Force one third-ranked reply per 20 MCTS iterations; keep the last slot free.')
    p.add_argument('--keep-partial',action='store_true',
                   help='Commit fully scored proposals when the widening phase exhausts its time.')
    p.add_argument('--original-eta-weight',action='store_true',
                   help='Restore only the direct ETA coefficient to its original V100 value.')
    args=p.parse_args()
    if not any((args.cover_third,args.keep_partial,args.original_eta_weight)):
        p.error('Choose at least one change.')
    if args.output.exists() or args.output.resolve() in {args.base.resolve(),args.donor.resolve()}:
        p.error('Choose a new output file so the measured V101 stays byte-identical.')
    base,donor=args.base.read_bytes(),args.donor.read_bytes()
    if sha256(base).hexdigest()!=TARGET or sha256(donor).hexdigest()!=DONOR:
        p.error('Unexpected input sources.')
    raw=original_weights(donor.decode('utf8'))
    if sha256(raw).hexdigest()!=MODEL:
        p.error('Unexpected donor model.')
    weights=bytearray(value_gain(raw,1.25))
    if args.original_eta_weight:
        # 32 learned output coefficients followed by a bias and the standardized ETA skip.
        eta_offset=152256+33*struct.calcsize('<f')
        weights[eta_offset:eta_offset+4]=raw[eta_offset:eta_offset+4]
    body=guarded(base)
    if args.cover_third:
        body=replace_once(body,'slot<(certain?18:15)?first:slot<19?second:third',
                          'slot<(certain?17:15)?first:slot<18?second:third')
    if args.keep_partial:
        # The deadline check is at the beginning of an action pair. Already stored
        # proposals include both rival replies. The existing !added guard handles zero.
        body=replace_once(body,'if (std::chrono::steady_clock::now() >= deadline) return false;',
                          'if (std::chrono::steady_clock::now() >= deadline) break;')
    source,_=repack(body,base.decode('utf8'),bytes(weights))
    source=compact(native_network(source,donor,args.compiler))
    units=len(source.encode('utf-16-le'))//2
    if units>100000:
        p.error(f'Source uses {units} UTF-16 units.')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_bytes(source.encode('utf8'))
    print(f'{args.output.name}  {units} UTF-16 units  {sha256(source.encode()).hexdigest()}')


if __name__=='__main__':
    main()
