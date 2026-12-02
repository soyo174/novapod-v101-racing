"""Verify the native inference transplant and the single manual value gain on identical feature vectors."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import numpy as np

from calibrate_weights import outputs, score_values
from paired_gate import write
from transplant import value_gain
from weight_codec import original_weights


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ('folder','native_probe','gain_probe','donor','output'):p.add_argument(arg,type=Path)
    args=p.parse_args(); work=args.folder
    for name,exe in [('compatible_same_inputs',args.native_probe),('gain_on_same_inputs',args.gain_probe)]:
        subprocess.run([str(exe.resolve()),'features',str(work/'transfer.features'),str(work/f'{name}.out')],check=True)
    blob=(work/'compatible_same_inputs.out').read_bytes()
    if blob!=(work/'donor_same_inputs.out').read_bytes(): raise ValueError('The port differs from the native donor model')
    native=outputs(work/'compatible_same_inputs.out'); tuned=outputs(work/'gain_on_same_inputs.out')
    expected=np.tanh(1.25*np.arctanh(np.clip(native[:,32].astype(np.float64),-1+1e-12,1-1e-12)))
    error=float(np.max(np.abs(expected-tuned[:,32])))
    if not np.array_equal(native[:,:32],tuned[:,:32]) or error>=1e-5:
        raise ValueError('The modification changed the policy or did not implement its stated value gain')
    raw=original_weights(args.donor.read_text(encoding='utf8')); changed=value_gain(raw,1.25)
    if raw[:152256]!=changed[:152256] or raw[152392:]!=changed[152392:]: raise ValueError('Changed unrelated weights')
    affected=np.count_nonzero(np.frombuffer(raw[152256:152392],dtype='<f4')!=np.frombuffer(changed[152256:152392],dtype='<f4'))
    games=json.loads((work/'labels.json').read_bytes())
    trials={str(k):score_values(native[:,32],games,k) for k in (.75,.9,1.,1.10,1.25)}
    report=dict(positions=len(native),outputs=int(native.size),native_identical_to_donor=True,
                native_output_sha256=sha256(blob).hexdigest(),adjusted_policies_bitwise_identical=True,
                adjusted_weights=int(affected),adjusted_nonvalue_bytes_identical=True,
                adjusted_value_projection_max_abs_error=error,native_calibration_by_gain=trials)
    write(args.output,report);print(json.dumps(report,indent=2))


if __name__=='__main__': main()
