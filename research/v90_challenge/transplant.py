"""Put the exact quantized V100 model into the validated V90 joint-response controller."""
import argparse
from hashlib import sha256
from pathlib import Path
import math
import struct

from augmented_matrix import guarded
from build_candidate import TARGET
from release_source import compact
from ship_candidate import repack
from weight_codec import original_weights

DONOR = 'a3e9d909425559c393a657d9915f71e7d478ce7f0f120637cc7d6932838ef99e'
MODEL = '78ecccf11748ba5f0f264293ea02d445ae001edf3d4ee02bf6ac2ab9ab119254'


def value_gain(raw, gain):
    # The serialized tail is value projection (32 floats, bias, skip), then
    # the packed policy matrix and its 32 float biases. Both heads share the trunk.
    if not math.isfinite(gain) or gain <= 0:
        raise ValueError('Value gain must be finite and positive')
    policy_bytes = (32 * 160 // 32) * (32 + 2) + 32 * 4
    start = len(raw) - policy_bytes - 34 * 4
    if start != 152256: raise ValueError('Unexpected value projection layout')
    old = struct.unpack_from('<34f', raw, start)
    values = struct.pack('<34f', *(v * gain for v in old))
    return raw[:start] + values + raw[start+len(values):]


def build(base, donor, output, transform=None, native_compiler=None):
    if output.resolve() in {base.resolve(), donor.resolve()}:
        raise ValueError('Write the challenger to a separate path')
    original, new = base.read_bytes(), donor.read_bytes()
    if sha256(original).hexdigest() != TARGET or sha256(new).hexdigest() != DONOR:
        raise ValueError('Original source identity differs')
    raw = original_weights(new.decode('utf8'))
    if len(raw) != 157960 or sha256(raw).hexdigest() != MODEL:
        raise ValueError('Unexpected decoded V100 network')
    if transform is not None:
        raw = transform(raw)
    source, weight_sha = repack(guarded(original), original.decode('utf8'), raw)
    if native_compiler is not None:
        from donor_kernel import native_network
        source = native_network(source, new, native_compiler)
    result = compact(source)
    output.write_bytes(result.encode('utf8'))
    print('model', weight_sha, 'UTF-16 units', len(result.encode('utf-16-le'))//2,
          'source', sha256(output.read_bytes()).hexdigest())


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ('base', 'donor', 'output'):
        p.add_argument(arg, type=Path)
    p.add_argument('--value-gain', type=float, default=1.0,
                   help='Multiply the 32 final value weights, their bias, and the progress skip by one scalar')
    p.add_argument('--native-compiler', help='Use this C++ preprocessor to transplant the V100 int8 inference implementation')
    args = p.parse_args()
    build(args.base, args.donor, args.output,
          None if args.value_gain == 1 else lambda raw: value_gain(raw, args.value_gain), args.native_compiler)
