"""Resident V69 comparison on the five recorded courses against Yizhi1026."""
import argparse
import json
import os
import re
import subprocess
import zipfile
from pathlib import Path

import clock_audit as audit
from v69_runtime import HERE, ROOT, WORK, ENV, GCC, GO, EVIDENCE, digest, dump, referee_sources
import v69_arena as arena

BASE = audit.CANDIDATE
REVISED = BASE.with_name("novapod_gen7b_mpc8_physics_budget.cpp")
PACED = BASE.with_name("novapod_gen7b_mpc_adaptive.cpp")
ANGLE = BASE.with_name("novapod_gen7b_mpc8_angle.cpp")
V69 = Path(os.environ.get("MPR_V69", ROOT / "baselines/v69.cpp"))
V69_HASH = "2618e54be8af8e7415e7ec28176dbeafaa7bc8c0e49035a2db3c0780ea1d28e5"
HOST = ROOT / "research/v90_challenge/resident/host_windows.go"
DEST = WORK / "v69_physics_budget"
REPORT = HERE.parents[1] / "results/gen7b18_v69_physics_budget.json"


def courses():
    ladder = json.loads((REPORT.parent / "gen7b18_aligned_clock_ladder.json").read_bytes())
    rows = ladder["submissions"]["41943531"]["direct_games"]
    result = {}
    for row in rows:
        assert row["opponent"] == 6984224
        coords = list(map(int, row["map"].split()))
        seed = int(row["seed"])
        assert result.setdefault(seed, coords) == coords
    assert len(result) == 5
    return result


def checked_compile(args, directory):
    p = subprocess.run(args, cwd=directory, env=ENV, capture_output=True)
    if p.returncode:
        raise RuntimeError(p.stderr.decode("utf8", "replace")[-2600:])


def make_bot(path, label, dest, share):
    # Preserve the release's preprocessor/include order for our two variants.
    if label == "v69":
        assert digest(path) == V69_HASH
        expanded = arena.flatten(path)
        code = arena.native_turn(expanded, "v69")
        # Change the time unit of the native timestamp itself. This also scales
        # V69's between-input pacing detector and leaves its own budgets intact.
        code = audit.one(code, "return(U)t.tv_sec*1000000000ULL+(U)t.tv_nsec ;",
            f"static const U base=(U)t.tv_sec*1000000000ULL+(U)t.tv_nsec;return 1+(U)((((U)t.tv_sec*1000000000ULL+(U)t.tv_nsec)-base)/{share});")
    else:
        code = arena.native_turn(audit.expand(path), "mpc")
        code = audit.one(code, "D ь(U t=ヲ ){return(ン()-t)*1e-6 ;}",
                              f"D ь(U t=ヲ){{return(ン()-t)*1e-6/{share};}}")
    cpp = dest / (label + "_resident.cpp")
    cpp.write_text(code, encoding="utf8", newline="\n")
    # Compile with each source's optimization pragmas as submitted.
    flags = ["-std=gnu++17", "-w", "-DNDEBUG", "-static-libgcc", "-static-libstdc++",
             "-finput-charset=UTF-8", "-fexec-charset=UTF-8"]
    checked_compile([GCC, *flags, "-shared", cpp, "-o", dest/(label+".dll")], dest)


def prepare(tier, labels):
    dest = DEST / tier
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "replays").mkdir(exist_ok=True)
    paths = {"ladder": BASE, "revised": REVISED, "paced": PACED, "angle": ANGLE, "v69": V69}
    manifest = dest / "build.json"
    release = json.loads(manifest.read_bytes()) if manifest.exists() else {}
    for label in labels:
        if (dest / "games.jsonl").exists() and label in release:
            assert release[label]["source"] == digest(paths[label])
    maps = courses()
    host = HOST.read_text("utf8")
    host = audit.one(host,"FinalPasses, Passes100 [4]int","FinalTimers [2]int\n FinalPasses, Passes100 [4]int")
    host = audit.one(host,"r.StateSHA=hex.EncodeToString","r.FinalTimers=playerTimeout\n r.StateSHA=hex.EncodeToString")
    host, n = re.subn(r"valid := map\[string\]bool\{[^}]*\}",
        'valid := map[string]bool{"ladder":true,"revised":true,"paced":true,"angle":true,"v69":true}', host)
    assert n == 1
    literal = ",".join(str(seed) + ":gameMap{" + ",".join(
        f"point{{{x},{y}}}" for x, y in zip(xy[::2], xy[1::2], strict=True)) + "}"
        for seed, xy in maps.items())
    host = audit.one(host, "course := generateMap(req.Seed,false)",
        "course,ok:=map[int64]gameMap{" + literal + '}[req.Seed];if !ok{return r,fmt.Errorf("unknown recorded course")}')
    host = audit.one(host, "limit:=75*time.Millisecond", "limit:=500*time.Millisecond")
    host = audit.one(host, "if tick==0 {limit=time.Second}", "if tick==0 {limit=2500*time.Millisecond}")
    (dest / "host_windows.go").write_text(host, encoding="utf8")
    referee_sources(dest)
    checked_compile([GO, "build", "-trimpath", "-o", "worker.exe",
        "rules.go", "bridge.go", "host_windows.go"], dest)
    for label in labels:
        make_bot(paths[label], label, dest, audit.TIERS[tier])
    for label in labels:
        pair = {"source":digest(paths[label]), "dll":digest(dest/(label+".dll"))}
        release[label] = pair
    dump(manifest, release)


def play(tier, labels):
    dest = DEST / tier
    maps = courses()
    release = json.loads((dest/"build.json").read_bytes())
    for label in {*labels,"v69"}:
        assert digest(dest/(label+".dll")) == release[label]["dll"]
    log = dest / "games.jsonl"
    rows = [json.loads(l) for l in log.read_bytes().splitlines()] if log.exists() else []
    for label in labels:
        arena.batch(label, [(label, label, "v69", seed, seat) for seed in maps for seat in (0,1)], rows, dest)
    assert all(r["map"] == maps[r["seed"]] for r in rows)
    return rows


def summarize():
    report = {"deployed_submission":41943531, "sources":dict(ladder=digest(BASE),
        revised=digest(REVISED), paced=digest(PACED) if PACED.exists() else None,
        angle=digest(ANGLE) if ANGLE.exists() else None,v69=V69_HASH), "workers":4, "courses":courses(),
        "method":"Local resident bots and referee. Original checkpoint coordinates from five Yizhi1026 layouts. V69 is live in both arms. Clock shares scale native elapsed time, they do not identify a current ladder machine.", "tiers":{}}
    for tier in ("slow_proxy", "fast_proxy"):
        dest = DEST / tier
        rows = [json.loads(l) for l in (dest / "games.jsonl").read_bytes().splitlines()]
        labels = sorted({r["candidate"] for r in rows})
        assert "ladder" in labels and "revised" in labels and len(rows) == 10*len(labels)
        grouped = {lab:[r for r in rows if r["candidate"] == lab] for lab in labels}
        def paired(left,right):
            return arena.paired([sum(r["points"] for r in grouped[left] if r["seed"] == seed)
                   -sum(r["points"] for r in grouped[right] if r["seed"] == seed) for seed in courses()])
        report["tiers"][tier] = {"share":audit.TIERS[tier], "results":{lab:arena.table(v) for lab,v in grouped.items()},
            "paired_maps":{a+"_vs_"+b:paired(a,b) for a,b in (("revised","ladder"),("paced","revised"),("paced","ladder"),("angle","revised"),("angle","ladder")) if a in grouped and b in grouped},
            "independent_replay_check":arena.verify(rows,lambda name:(dest/"replays"/name).read_bytes()),
            "matches":[{k:r[k] for k in ("seed","seat","candidate","points","reason","own_cp","own_output","other_output","turns","state_sha256")} for r in rows]}
    dump(REPORT, report)
    print(str(REPORT), flush=True)


def verify_archive():
    """Re-score all archived commands without building or playing any bots."""
    expected=json.loads(REPORT.read_bytes())
    with zipfile.ZipFile(EVIDENCE) as archive:
        for tier,results in expected["tiers"].items():
            rows=[json.loads(line) for line in archive.read(f"{tier}/games.jsonl").splitlines()]
            key=lambda row:(row["candidate"],row["seed"],row["seat"])
            games={key(row):row for row in results["matches"]}
            required={(bot,seed,seat) for bot in ("ladder","revised","paced","angle")
                      for seed in courses() for seat in (0,1)}
            assert len(rows)==40 and set(games)=={key(r) for r in rows}==required
            for row in rows:
                assert row["map"]==expected["courses"][str(row["seed"])]
                assert all(row[k]==v for k,v in games[key(row)].items())
            verdicts=arena.verify(rows,lambda name:archive.read(f"{tier}/replays/{name}"))
            assert verdicts==results["independent_replay_check"]
            print(tier,verdicts,flush=True)


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=("build","play","report","verify-archive"))
    parser.add_argument("tier",nargs="?",choices=("slow_proxy","fast_proxy"))
    parser.add_argument("labels",nargs="*")
    args=parser.parse_args()
    if args.action in ("build","play") and (not args.tier or not args.labels):
        parser.error("build/play require a tier and at least one bot label")
    if args.action=="build": prepare(args.tier,args.labels)
    elif args.action=="play": play(args.tier,args.labels)
    elif args.action=="report": summarize()
    else: verify_archive()
