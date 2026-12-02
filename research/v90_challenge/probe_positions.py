"""Extract legal network input positions from complete four-pod development races."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "local"))
from replay import replay


def positions(referee, path):
    game = json.loads(path.read_bytes())
    coords = next(s[4:].split() for s in game["game_options"].splitlines() if s.startswith("map="))
    actions = [[f["stdout"].splitlines() for f in game["frames"] if f.get("agent") == seat and "stdout" in f]
               for seat in (0,1)]
    raw = []
    result = replay(referee,path,observe_turn=lambda t,state: raw.append(state))
    if not result["same_duration"] or not result["same_winner"]:
        raise ValueError("Replay disagrees with fixture")
    clock, shield, boost, passes, previous = [100,100], [0]*4, [1]*4, [0]*4, [1]*4
    snapshots = []
    for t,state in enumerate(raw):
        for seat in (0,1):
            advanced = False
            for index in (2*seat,2*seat+1):
                if state[index][5] != previous[index]:
                    passes[index] += 1
                    previous[index] = state[index][5]
                    advanced = True
            if t:
                clock[seat] = 100 if advanced else clock[seat]-1
        if t%3 == 0:
            values = [t,*clock]
            for i,pod in enumerate(state):
                values += [*pod,passes[i],shield[i],boost[i]]
            snapshots.append(" ".join(map(str,values)))
        for i in range(4):
            power = actions[i//2][t][i%2].split()[2]
            shield[i] = 3 if power=="SHIELD" else max(0,shield[i]-1)
            if power=="BOOST": boost[i]=0
    return [f"{len(coords)//2} 3"," ".join(coords),str(len(snapshots)),*snapshots]


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("referee",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("replays",type=Path)
    args=parser.parse_args()
    rows=[]
    for path in sorted(args.replays.glob("*.json"))[:8]:
        rows.extend(positions(args.referee.resolve(), path))
    args.output.write_text("\n".join(rows)+"\n",encoding="ascii")
