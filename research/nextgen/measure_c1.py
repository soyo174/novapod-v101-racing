"""Compare serial and four-way integer inference on reconstructed V105.1 ladder inputs."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
from tempfile import TemporaryDirectory

from build_c1 import BASE, DIGEST, HERE, ROOT, build

sys.path.insert(0, str(ROOT / "research/v105_challenge"))
from bench_time_budget import fixture

# Earliest verified V105.1 loss by game ID against each of four archived opponents.
GAMES = (934004483, 934010833, 934002697, 934008382)
FLAGS = ["-std=c++17", "-O3", "-static", "-s", "-finput-charset=UTF-8", "-fexec-charset=UTF-8"]
CLOCK = """
#include <chrono>
namespace std::chrono {
struct C1ReplayClock {
    static auto now() {
        static long long calls;
        return steady_clock::time_point(microseconds(25 * ++calls));
    }
};
}
#define steady_clock C1ReplayClock
"""


def record_outputs(source):
    # Apply each observed command after printing candidate decisions so both
    # bots reconstruct the next state using what was actually played.
    end = source.rindex("fflush(stdout 椢}")
    return CLOCK + source[:end] + """
        fflush(stdout);
        for (auto& command : 剉)
            if (scanf("%lf%lf%d", &command.卅, &command.卆, &command.匽) != 3) return 3;
    }}
    """


def original_replay(folder, game):
    for path in sorted(folder.rglob(f"{game}.json")):
        raw = json.loads(path.read_bytes())
        log = raw.get("log", raw)
        if log.get("game_id") == game and any(a.get("me") and a["agent_id"] == 6951636 for a in log["agents"]):
            return path
    raise ValueError(f"Missing original ladder replay for V105.1 game {game}")


def run(args):
    compiler = args.compiler.resolve()
    referee = args.referee.resolve()
    env = {**os.environ, "PATH": str(compiler.parent) + os.pathsep + os.environ["PATH"],
           "MPR_BUDGET": "8.5", "MPR_BUDGET1": "130"}
    candidate = build()
    probe = candidate.split("M m 椡,e 椡;", 1)[0] + (HERE / "probe_c1.cpp").read_text("utf8")
    results = {}
    samples = {0: [], 1: []}
    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        programs = {}
        for name, source in (("bench", probe), ("baseline", record_outputs(BASE.read_text("utf8"))),
                             ("candidate", record_outputs(candidate))):
            cpp = tmp / (name + ".cpp")
            cpp.write_bytes(source.encode("utf8"))
            programs[name] = cpp.with_suffix(".exe")
            subprocess.run([compiler, *FLAGS, cpp, "-o", programs[name]], env=env, check=True)
        for game in GAMES:
            path = original_replay(args.replays, game)
            feed, turns = fixture(referee, path, args.turns)
            def replay_bot(name):
                return subprocess.run([programs[name]], input=feed.encode(), capture_output=True,
                                      env=env, check=True, timeout=120).stdout
            rows = [tuple(map(int, line.split())) for line in replay_bot("bench").splitlines()]
            keys = {(t, head, rep) for t, head, rep, a, b in rows if a > 0 and b > 0}
            if keys != {(t, h, r) for t in range(1, turns + 1) for h in (0, 1) for r in range(4)} or len(rows) != len(keys):
                raise ValueError(f"Incomplete timing trace for {game}")
            moves = replay_bot("baseline")
            if moves != replay_bot("candidate") or len(moves.splitlines()) != 2 * turns:
                raise ValueError(f"Changed fixed-clock commands for {game}")
            summary = {}
            for head in (0, 1):
                pairs = [(a / 16, b / 16) for _, h, _, a, b in rows if h == head]
                samples[head].extend(pairs)
                summary[str(head)] = timing(pairs)
            results[str(game)] = dict(turns=turns, matched_commands=turns * 2, timing=summary,
                                      archive_sha256=sha256(path.read_bytes()).hexdigest())
    return dict(baseline_sha256=DIGEST, candidate_sha256=sha256(candidate.encode()).hexdigest(),
                candidate_utf16=len(candidate.encode("utf-16-le")) // 2,
                compiler=subprocess.check_output([compiler, "-dumpfullversion"],text=True).strip(),
                cpu=os.environ.get("PROCESSOR_IDENTIFIER"), flags=FLAGS,
                timing_unit="nanoseconds per four inputs", timed_batches_per_block=16,
                alternating_blocks_per_position=4, fixed_clock_step_us=25, budget_ms=[130, 8.5],
                timings={"value": timing(samples[0]), "policy_and_value": timing(samples[1])}, games=results)


def timing(pairs):
    baseline, batch = zip(*pairs)
    return dict(paired_blocks=len(pairs), serial_median_ns=statistics.median(baseline),
                batch_median_ns=statistics.median(batch),
                median_paired_speedup=round(statistics.median(a / b for a, b in pairs), 4))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "referee", "output"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--replays", type=Path, default=ROOT / "bin/v105_research")
    cli.add_argument("--turns", type=int, default=64)
    args = cli.parse_args()
    if args.turns < 1:
        cli.error("--turns must be positive")
    report = run(args)
    args.output.write_text(json.dumps(report, indent=2) + "\n", "utf8", newline="\n")
    print(report["timings"])
