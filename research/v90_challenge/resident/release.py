"""Freeze exactly one verified standalone submission after the 25-map comparison finishes."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from build import BIN, DEFAULT_GCC, FLAGS, HERE
sys.path.insert(0, str(HERE.parent))
from paired_gate import ROOT, digest, score, write
from terminal_regression import transcript
from weight_study import ARMS

OUT = HERE.parent/'resident_results'
FINAL = ROOT/'versions/novapod_submit_v101_candidate.cpp'
TIE_ORDER = ('v90_control','native','direct','gain125')


def read(path):
    return json.loads(path.read_bytes())


def rank():
    comparison = read(OUT/'comparison.json')
    study = read(OUT/'study.json')
    parity = read(OUT/'competition_parity.json')
    fixtures = [tuple(f) for f in study['fixtures']]
    if len(set(fixtures)) != 50 or len({s for s,seat in fixtures}) != 25:
        raise ValueError('Expected fifty distinct two-seat fixtures on 25 maps')
    if set(fixtures) != {(s,seat) for s,_ in fixtures for seat in (0,1)}:
        raise ValueError('Both starting seats must have been tested')
    ranking = []
    for arm in TIE_ORDER:
        folder = OUT/arm
        audit = read(folder/'audit.json')
        rows = read(folder/'matches.json')
        scored = score(rows, fixtures)
        if (not scored['complete'] or scored!=comparison['arms'][arm]['result'] or scored!=audit['games']
                or digest(folder/'replays.zip')!=audit['replay_zip_sha256']
                or audit['four_pod_replays_verified']!=sum(r['end']=='referee' for r in rows)
                or parity['arms'][arm]['games']!=sum(r['end']=='referee' and r['execution_mode']=='resident' for r in rows)):
            raise ValueError(f'Incomplete or unverified results for {arm}')
        by_seat = [s['race_win'] for s in scored['by_seat']]
        faults=dict(own_only=0,opponent_only=0,both=0,unknown=0)
        for r in rows:
            if r['end']=='referee':
                continue
            offenders=set(r.get('offending_seats',[r.get('offending_seat')]))
            if offenders=={0,1}:
                faults['both']+=1
            elif offenders=={r['seat']}:
                faults['own_only']+=1
            elif offenders=={1-r['seat']}:
                faults['opponent_only']+=1
            else:
                faults['unknown']+=1
        own_faults=faults['own_only']+faults['both']
        ranking.append(dict(arm=arm, race_wins=scored['race_wins'], own_faults=own_faults,
                            race_losses=sum(s['race_loss'] for s in scored['by_seat']),
                            race_draws=sum(s['draw'] for s in scored['by_seat']),
                            program_faults=faults,wins_by_seat=by_seat, weaker_seat_wins=min(by_seat)))
    ranking.sort(key=lambda r:(-r['race_wins'],r['own_faults'],-r['weaker_seat_wins'],TIE_ORDER.index(r['arm'])))
    return study, ranking


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gcc',type=Path,default=shutil.which('g++') or DEFAULT_GCC)
    args = parser.parse_args()
    study, ranking = rank()
    name = ranking[0]['arm']
    source = ROOT/'versions'/ARMS[name][0]
    expected = study['arms'][name]['source']
    data = source.read_bytes()
    units = len(data.decode('utf8').encode('utf-16-le'))//2
    if units>100000 or digest(source)!=expected or FINAL.exists() and digest(FINAL)!=expected:
        raise ValueError('Source identity, existing release or character budget mismatch')
    env = dict(os.environ,PATH=str(args.gcc.parent)+os.pathsep+os.environ['PATH'])
    fixture = transcript(BIN.parent/'referee.exe')
    # Exercise the standalone release through its text protocol before publishing its final name.
    with TemporaryDirectory(dir=BIN) as temporary:
        path=Path(temporary)
        src=path/FINAL.name
        exe=path/'v101_candidate.exe'
        src.write_bytes(data)
        subprocess.run([args.gcc,*FLAGS,src,'-o',exe],check=True,env=env)
        p=subprocess.run([exe],input=fixture,capture_output=True,timeout=40,check=True)
        lines=p.stdout.decode('ascii').splitlines()
        if len(lines)!=270:
            raise ValueError(f'Expected 270 valid commands; got {len(lines)}')
        for line in lines:
            x,y,power=line.split()
            if not all(-(2**31)<=int(v)<2**31 for v in (x,y)):
                raise ValueError(f'Invalid coordinates {x} {y}')
            if power not in ('SHIELD','BOOST') and not (power.isdecimal() and 0<=int(power)<=200):
                raise ValueError(f'Invalid power {power}')
        executable_hash=digest(exe)
        exe.replace(BIN/'v101_candidate.exe')
    tmp=FINAL.with_suffix('.tmp')
    tmp.write_bytes(data)
    tmp.replace(FINAL)
    report=dict(release='V101', arm=name, source=FINAL.relative_to(ROOT).as_posix(),
                original_tested_source=source.relative_to(ROOT).as_posix(), sha256=digest(FINAL),
                utf16_units=units, compiled_exe_sha256=executable_hash,
                compiler=subprocess.check_output([args.gcc,'-dumpfullversion'],env=env,text=True).strip(),
                flags=FLAGS, same_bytes_as_match_source=FINAL.read_bytes()==data,
                selection_order=['max genuine race wins out of 50','fewest own program faults',
                                 'max wins in weaker starting seat','stable tie order: '+', '.join(TIE_ORDER)],
                ranking=ranking, match_evidence_sha256=digest(OUT/'comparison.json'),
                referee_sha256=study['arms'][name]['referee'],
                standalone_check=dict(turns=135,valid_pod_commands=len(lines),
                                      input_sha256=sha256(fixture).hexdigest(),returncode=p.returncode))
    if not report['same_bytes_as_match_source'] or report['sha256']!=expected:
        raise ValueError('Published source differs from tested source')
    write(OUT/'release.json',report)
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
