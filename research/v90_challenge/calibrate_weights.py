"""Audit the donor and transfer on matched inputs, and select one bounded value-scale adjustment on development games."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import numpy as np

from paired_gate import write
from weight_codec import group_weights, original_weights


def raw_checks(donor):
    raw = original_weights(donor.read_text(encoding='utf8'))
    groups = group_weights(raw)
    floats = np.column_stack([np.frombuffer(g,dtype='u1') for g in groups[:4]]).copy().view('<f4').ravel()
    scales = np.column_stack([np.frombuffer(g,dtype='u1') for g in groups[4:6]]).copy().view('<f2').ravel()
    if (not np.isfinite(floats).all() or not np.isfinite(scales).all() or np.min(scales)<0 or
            max(groups[6])>62 or max(groups[7])>126): raise ValueError('Invalid quantized model field')
    return dict(model_sha256=sha256(raw).hexdigest(), float_parameters=len(floats), finite_floats=True,
                block_scales=len(scales), finite_scales=True, scale_range=[float(scales.min()),float(scales.max())],
                six_bit_codes=[min(groups[6]),max(groups[6])], seven_bit_codes=[min(groups[7]),max(groups[7])])


def outputs(path):
    data = np.fromfile(path, dtype='<f4').reshape(-1, 33)
    if not np.isfinite(data).all(): raise ValueError('Nonfinite inference output')
    return data


def difference(first, second):
    delta = np.abs(first.astype(np.float64)-second)
    return dict(max_absolute=float(delta.max()), mean_absolute=float(delta.mean()),
                rms=float(np.sqrt(np.mean(delta**2))), different=int(np.count_nonzero(delta)))


def score_values(values, games, gain):
    values = np.clip(values.astype(np.float64), -1+1e-7, 1-1e-7)
    probs = (1+np.tanh(gain*np.arctanh(values)))/2
    # Give each game equal weight, and include the two contemporaneous team perspectives.
    metrics = {'selection': [], 'validation': []}
    for game in games:
        start, size = game['start'], game['size']
        p = np.clip(probs[start:start+size], 1e-8, 1-1e-8)
        y = np.full(size,.5) if game['winner']==-1 else (np.arange(size)%2 == game['winner']).astype(float)
        metrics[game['split']].append([-np.mean(y*np.log(p)+(1-y)*np.log1p(-p)), np.mean((y-p)**2)])
    return {k:dict(log_loss=float(np.mean(v,axis=0)[0]), brier=float(np.mean(v,axis=0)[1]), games=len(v))
            for k,v in metrics.items()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ('folder', 'donor_source', 'original_probe', 'donor_probe', 'transfer_probe', 'report'):
        p.add_argument(arg, type=Path)
    args = p.parse_args(); work = args.folder
    games = json.loads((work/'labels.json').read_bytes())
    for name, exe in [('base',args.original_probe),('donor',args.donor_probe),('transfer',args.transfer_probe)]:
        with (work/'worlds.txt').open('rb') as states:
            subprocess.run([str(exe.resolve()), 'worlds', str(work/f'{name}.features'), str(work/f'{name}.out')],
                           stdin=states, check=True)
    subprocess.run([str(args.donor_probe.resolve()), 'features', str(work/'transfer.features'),
                    str(work/'donor_same_inputs.out')], check=True)
    base, donor, transfer, same = [outputs(work/f'{name}.out') for name in ('base','donor','transfer','donor_same_inputs')]
    if len(transfer) != sum(g['size'] for g in games): raise ValueError('Probe/label count mismatch')
    features = [np.fromfile(work/f'{n}.features',dtype='<f4').reshape(-1,208) for n in ('donor','transfer','base')]
    if not np.array_equal(features[1],features[2]): raise ValueError('The transfer changed the incumbent feature extractor')
    # Five hand-picked gains spanning +/-25%. Only the first split chooses the one on-track trial.
    gains = [.75, .90, 1.0, 1.10, 1.25]
    trials = {str(g):score_values(transfer[:,-1],games,g) for g in gains}
    best = min(gains, key=lambda g: trials[str(g)]['selection']['log_loss'])
    adjustment = min([g for g in gains if g!=1.0], key=lambda g: trials[str(g)]['selection']['log_loss'])
    report = dict(raw=raw_checks(args.donor_source), maps=len({g['seed'] for g in games}), games=len(games),
                  positions=len(transfer), identical_input_logits=difference(same[:,:32],transfer[:,:32]),
                  identical_input_value=difference(same[:,32],transfer[:,32]),
                  identical_input_pod_argmax_rate=float(np.mean(same[:,:32].reshape(-1,8).argmax(1)==transfer[:,:32].reshape(-1,8).argmax(1))),
                  native_vs_transfer_feature=difference(features[0],features[1]),
                  native_vs_transfer_policy=difference(donor[:,:32],transfer[:,:32]),
                  native_vs_transfer_value=difference(donor[:,32],transfer[:,32]),
                  native_vs_transfer_pod_argmax_rate=float(np.mean(donor[:,:32].reshape(-1,8).argmax(1)==transfer[:,:32].reshape(-1,8).argmax(1))),
                  incumbent_calibration=score_values(base[:,-1],games,1.0), gains=trials,
                  best_selection_gain=best, nonneutral_trial_gain=adjustment)
    write(args.report,report);print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
