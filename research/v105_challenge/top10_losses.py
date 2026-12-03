"""Archive direct ladder opponents by nickname and compare their actual agent versions."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import time
import urllib.error
import urllib.request

from gate_comparison import measure


SUBMISSIONS = (41888853, 41887535, 41886440)
AGENTS = {6952807: 41888853, 6951636: 41887535, 6950816: 41886440}
PUZZLE = "/puzzles/mad-pod-racing"


def write(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def request(path):
    token = (Path.home() / ".config/codingame/token").read_text().strip()
    req = urllib.request.Request("https://www.codingame.com/api/v1" + path,
                                 headers={"Authorization": "Bearer " + token})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=45) as res:
                result = json.load(res)
            quota = result.get("limits", {}).get("requests", {})
            if quota.get("remaining", 100) < 6:
                time.sleep(quota.get("resets_in_seconds", 60) + 1)
            return result
        except urllib.error.HTTPError as err:
            if err.code != 429 or attempt == 3:
                raise
            time.sleep(int(err.headers.get("Retry-After", 60)) + 1)
        except (TimeoutError, urllib.error.URLError):
            if attempt == 3:
                raise
            time.sleep(2 ** (attempt + 1))


def official_reason(game, seat, reconstruction):
    messages = [t.get("text", "") for t in game.get("tooltips", [])]
    for frame in game["frames"][-8:]:
        messages.extend(frame.get(k, "") for k in ("referee", "summary"))
    text = "\n".join(messages).lower()
    for side, role in ((seat, "us"), (1-seat, "opponent")):
        prefix = f"${side} "
        if prefix + "did not reach the next checkpoint in time" in text:
            return role + "_checkpoint"
        if (prefix + "has not provided" in text or prefix + "didn't output" in text or
                any("did not provide" in msg.lower() and prefix + "will no longer be active" in msg.lower()
                    for msg in messages)):
            return role + "_output_timeout"
    if "end reached" in text:
        return "finish"
    return reconstruction["reason"] if reconstruction["verified"] else "unclassified"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("leaderboard_snapshot", type=Path)
    p.add_argument("cache", type=Path)
    p.add_argument("referee", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    leaders = json.loads(args.leaderboard_snapshot.read_bytes())["rows"][:10]
    by_name = {r["nickname"]: r for r in leaders}
    known = {}
    archived = {sid: {} for sid in SUBMISSIONS}
    for f in args.cache.parent.rglob("*.json"):
        if not f.stem.isdigit():
            continue
        raw = json.loads(f.read_bytes())
        log = raw.get("log", raw)
        if not isinstance(log, dict) or f.stem != str(log.get("game_id")):
            continue
        mine = next((a for a in log.get("agents", []) if a.get("me")), {})
        sid = AGENTS.get(mine.get("agent_id"))
        if sid is None or len(log.get("scores", [])) != 2:
            continue
        gid = log["game_id"]
        known[f.stem] = f
        scores = log["scores"]
        players = [dict(nickname=a["name"], agent_id=a["agent_id"], me=a.get("me", False),
                        position=int(scores[a["index"]] < max(scores))) for a in log["agents"]]
        archived[sid][gid] = dict(game_id=gid, done=True, players=players,
                                  my_position=next(a["position"] for a in players if a["me"]))
    rows = []
    coverage = {}
    for sid in SUBMISSIONS:
        games = archived[sid].copy()
        index = args.cache / f"ranking-{sid}.json"
        if index.exists():
            games.update({int(k): v for k, v in json.loads(index.read_bytes()).items()})
        old = args.cache.parent/"ladder/battles.json"
        if sid == 41886440 and old.exists():
            games.update({int(k): v for k, v in json.loads(old.read_bytes()).items()})
        before = ""
        while True:
            page = request(f"{PUZZLE}/battles?limit=100&submission={sid}" + before)
            assert page["submission_id"] == sid
            games.update({g["game_id"]: g for g in page["battles"]})
            if "next_before" not in page:
                break
            before = "&before=" + str(page["next_before"])
        write(index, games)
        seen = Counter()
        for gid, g in sorted(games.items()):
            theirs = next((a for a in g["players"] if not a.get("me")), {})
            name = theirs.get("nickname")
            if name not in by_name or not g["done"]:
                continue
            seen[name] += 1
            f = known.get(str(gid), args.cache / f"{gid}.json")
            if not f.exists():
                try:
                    write(f, request(f"/games/{gid}?format=json"))
                except urllib.error.HTTPError as error:
                    if error.code not in (404, 422):
                        raise
                    problem = json.load(error)
                    a, b = g["my_position"], theirs["position"]
                    rows.append(dict(game_id=gid, submission=sid, opponent=name,
                                     opponent_agent=theirs["agent_id"],
                                     current_opponent=theirs["agent_id"] == by_name[name]["agent_id"],
                                     outcome="W" if a < b else "L" if b < a else "D",
                                     verified=False, official_reason="replay_unavailable",
                                     replay_error=problem.get("code", error.code)))
                    continue
            raw = json.loads(f.read_bytes())
            game = raw.get("log", raw)
            assert game["game_id"] == gid
            m = measure(args.referee, f)
            actual = next(a for a in game["agents"] if not a.get("me"))
            assert actual["agent_id"] == theirs["agent_id"]
            m.update(submission=sid, opponent=name, opponent_agent=actual["agent_id"],
                     current_opponent=actual["agent_id"] == by_name[name]["agent_id"],
                     official_reason=official_reason(game, m["seat"], m))
            rows.append(m)
        coverage[str(sid)] = dict(listed_games=len(games), finished=sum(g["done"] for g in games.values()),
                                  finished_top10=sum(seen.values()))
        print(sid, coverage[str(sid)], flush=True)
    write(args.output, dict(observed_utc=datetime.now(timezone.utc).isoformat(),
                            leaders=leaders, coverage=coverage, matches=rows))

if __name__ == "__main__":
    main()
