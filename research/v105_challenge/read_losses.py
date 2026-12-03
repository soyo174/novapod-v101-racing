"""Summarize a finished ladder submission using its archived commands."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'local'))
from replay import replay


def inspect(referee, path, battle):
    result = json.loads(path.read_bytes())
    game = result.get('log', result)
    seat = next(a['index'] for a in game['agents'] if a.get('me'))
    tips = [t['text'] for t in game.get('tooltips', [])]
    checkpoint = '$%d did not reach the next checkpoint in time' % seat in tips
    remaining = 99
    previous = None
    near_turns = 0
    def observe(turn, pods):
        nonlocal previous, remaining, near_turns
        pair = tuple(p[5] for p in pods[2*seat:2*seat+2])
        if previous is not None:
            remaining = 100 if pair != previous else max(0, remaining-1)
            near_turns += remaining < 26
        previous = pair
    summary = replay(referee, path, observe_turn=observe)
    return dict(game_id=battle['game_id'], seat=seat, scores=game['scores'], tooltips=tips,
                official_checkpoint_expiration=checkpoint, official_turns=summary['online_turns'],
                referee_matches_duration_and_winner=summary['same_winner'] and summary['same_duration'],
                reconstructed_rescue_threshold_turns=near_turns)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('archive', type=Path)
    ap.add_argument('referee', type=Path)
    ap.add_argument('out', type=Path)
    args = ap.parse_args()
    battles = json.loads((args.archive / 'battles.json').read_bytes())
    rows = [inspect(args.referee.resolve(), args.archive / (k+'.json'), b)
            for k,b in sorted(battles.items()) if b['done'] and b['my_position'] == 1]
    verified = [r for r in rows if r['referee_matches_duration_and_winner']]
    report = dict(submission_id=41886440, archived_battles=len(battles), losses=len(rows),
                  checkpoint_expirations=sum(r['official_checkpoint_expiration'] for r in rows),
                  seat_losses=dict(Counter(r['seat'] for r in rows)),
                  replay_duration_and_winner_matches=len(verified),
                  games_with_observed_rescue_threshold=sum(r['reconstructed_rescue_threshold_turns']>0 for r in verified),
                  rescue_threshold_turns=sum(r['reconstructed_rescue_threshold_turns'] for r in verified),
                  rows=rows)
    args.out.write_bytes((json.dumps(report,indent=2)+'\n').encode())
    print({k:v for k,v in report.items() if k!='rows'})


if __name__ == '__main__':
    main()
