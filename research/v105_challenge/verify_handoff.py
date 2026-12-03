"""Check the 41888853 research handoff offline, including the submitted and experimental sources."""
import csv
import hashlib
import json
from pathlib import Path
import zipfile

from build_candidate import ROOT
from build_reply_risk import BASE, BASE_HASH, build as reply_risk
from build_rescue_share import build as rescue_share
from build_simultaneous_search import build as simultaneous
from build_time_budget import build as time_candidate


def require(condition, message):
    if not condition:
        raise ValueError(message)


def main():
    here = Path(__file__).resolve().parent
    expected = {
        BASE: time_candidate().encode("utf8"),
        ROOT/"experiments/novapod_v105_reply_risk.cpp": reply_risk(),
        ROOT/"experiments/novapod_v105_rescue_share.cpp": rescue_share(),
        ROOT/"experiments/novapod_v105_simultaneous.cpp": simultaneous(),
        ROOT/"experiments/novapod_v105_policy_rollouts.cpp": simultaneous(True),
    }
    for source, rebuilt in expected.items():
        require(rebuilt == source.read_bytes(), f"Rebuild mismatch: {source}")
        require(len(rebuilt.decode().encode("utf-16-le"))//2 <= 100000, f"Too large: {source}")
    require(hashlib.sha256(BASE.read_bytes()).hexdigest()==BASE_HASH, "Deployed source hash mismatch")
    spec = json.loads((here/"archive_41888853.json").read_bytes())
    archive = ROOT/spec["archive"]
    require(hashlib.sha256(archive.read_bytes()).hexdigest()==spec["sha256"], "Archive digest mismatch")
    with zipfile.ZipFile(archive) as z:
        names=z.namelist()
        require(z.testzip() is None and len(names)==len(set(names))==sum(spec["entries"].values()),
                "Archive CRC, names or entry count mismatch")
        receipt=json.loads(z.read("bin/v105_research/time_budget/submission_time_candidate.json"))
        require(receipt["submission_id"]==41888853 and receipt["source_sha256"]==BASE_HASH, "Receipt mismatch")
        forks=[json.loads(line) for line in z.read("bin/v105_research/third_gate_forks_full.jsonl").splitlines()]
        require(len(forks)==88 and sum(len(g["turns"]) for g in forks)==264, "Incomplete fork panel")
        for name, games, wins, replays in (
                ("41888853_vs_v20_avx2_50",50,26,50),("reply_risk_vs_v20_avx2_50",50,22,49),
                ("lookahead_vs_41888853_12",12,0,12),("rollouts_vs_41888853_12",12,0,12)):
            report=json.loads((here/(name+".json")).read_bytes())["matches"]
            require(len(report)==games and sum(bool(r["won"]) for r in report)==wins, "Score mismatch: "+name)
            require(len({(r["seed"],r["seat"]) for r in report})==games, "Duplicate game: "+name)
            require(sum(n.startswith(f"bin/replays/{name}/") for n in names)==replays, "Replay count: "+name)
        games={}
        for name in names:
            if not name.startswith("bin/v105_research/") or not Path(name).stem.isdigit():continue
            raw=json.loads(z.read(name)); game=raw.get("log",raw)
            games[game["game_id"]]=game
        require(all(g["game"] in games for g in forks), "A source replay for the fork panel is missing")
    rows=json.loads((here/"top10_41888853.json").read_bytes())["matches"]
    require(len(rows)==270 and sum(r["outcome"]=="L" for r in rows)==150,"Top-ten snapshot mismatch")
    with (here/"top10_paired_value.csv").open() as f:
        gate=[r for r in csv.DictReader(f) if r["gate"]=="3"]
    require(len(gate)==44 and sum(float(r["win_value"])<=float(r["loss_value"]) for r in gate)==17,
            "Paired value panel mismatch")
    reactive=[json.loads(s) for s in (here/"third_gate_reactive.jsonl").read_text().splitlines()]
    require(len(reactive)==28 and all(set(r["outcomes"])=={"selected","witness"} for r in reactive),
            "Reactive fork panel mismatch")
    print("OK: 5 exact source rebuilds, submission 41888853, archive and match records, 264 forks, 28 reactive pairs.")


if __name__=="__main__":
    main()
