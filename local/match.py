"""Run two native Legend executables on independent seeds, swapping starting seats."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, nullcontext
import json
from pathlib import Path
from queue import Empty, Queue
import re
from secrets import SystemRandom
import subprocess
import sys
from threading import Thread
from time import perf_counter


def spawn(executable, stack, stderr=subprocess.DEVNULL):
    proc = subprocess.Popen([str(executable)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=stderr, bufsize=0, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    def cleanup():
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        proc.stdin.close()
        proc.stdout.close()
    stack.callback(cleanup)
    return proc


def read_bot(stream, output):
    try:
        while True:
            line = stream.readline(4096)
            output.put((perf_counter(),line))
            if not line:
                return
    except (OSError, ValueError):
        return


def receive(output,deadline):
    while True:
        try:
            arrived,line=output.get(timeout=max(0.,deadline-perf_counter()))
        except Empty:
            if perf_counter()<deadline:
                continue
            raise
        if arrived>deadline:
            raise Empty
        return arrived,line


def play(referee, candidate, opponent, seed, seat, turn_ms, replay_dir=None, turn_slots=None,
         pace_course=None, capture_candidate_trace=False):
    with ExitStack() as stack:
        ref = spawn(referee, stack)
        trace = stack.enter_context((replay_dir/f"{seed}-{seat}.trace").open("wb")) if capture_candidate_trace else subprocess.DEVNULL
        bots = [spawn(exe,stack,trace if i==seat else subprocess.DEVNULL)
                for i,exe in enumerate((opponent,candidate) if seat else (candidate,opponent))]
        queues = [Queue(),Queue()]
        for bot,q in zip(bots,queues):
            Thread(target=read_bot,args=(bot.stdout,q),daemon=True).start()
        if pace_course:
            coords, target_turn = pace_course
            setup = [f"###PaceRace {1-seat} {target_turn}", "###Validate", str(len(coords))]
            setup.extend(f"{x} {y}" for x,y in coords)
            ref.stdin.write(("\n".join(setup)+"\n").encode())
        else:
            ref.stdin.write(f"###Seed {seed}\n###Start 2\n".encode())
        turns = [0,0]
        slowest = [0.,0.]
        frames=[]
        for i,bot in enumerate(bots):
            if ref.stdout.readline().split() != [b"###Input",str(i).encode()]:
                raise RuntimeError("invalid referee setup")
            laps, count = ref.stdout.readline(),ref.stdout.readline()
            coordinates=b"".join(ref.stdout.readline() for _ in range(int(count)))
            setup = laps + count + coordinates
            bot.stdin.write(setup)
        while True:
            header = ref.stdout.readline().split()
            if not header:
                raise RuntimeError("referee stopped without a result")
            if header[0] == b"###End":
                winner = int(header[1])
                reason = header[3].decode() if len(header) >= 4 else ""
                if replay_dir:
                    # A timed-out team is eliminated (0 points), even in a double timeout.
                    other_score = 0 if reason in ("checkpoint_timeout", "invalid_action") else 1
                    scores = [2 if j == winner else other_score for j in (0, 1)]
                    if winner < 0 and reason in ("finish", "turn_limit"):
                        scores = [2, 2]
                    ranking = [0, 1] if winner < 0 else [winner, 1-winner]
                    log={"source":"local","game_id":f"local-{seed}-{seat}",
                         "game_options":f"seed={seed}\nmap="+" ".join(coordinates.decode().split()),
                         "agents":[{"index":j,"name":(candidate if j==seat else opponent).stem,"me":j==seat} for j in (0,1)],
                         "frames":frames,"ranking":ranking,"scores":scores}
                    (replay_dir/f"{seed}-{seat}.json").write_text(json.dumps(log,separators=(',',':')),encoding="utf8")
                result = {"seed":seed,"seat":seat,"won":winner==seat,"turns":max(turns),
                        "end":"referee","max_turn_ms":[round(x,2) for x in slowest]}
                if winner < 0:
                    result["draw"] = True
                if len(header) >= 11:
                    result.update(reason=reason, measured_turns=int(header[4]),
                                  passes_by_100=list(map(int,header[5:9])),
                                  longest_team_idle_by_100=list(map(int,header[9:11])))
                if len(header) == 15:
                    result["final_passes"]=list(map(int,header[11:15]))
                return result
            if header[0] != b"###Input": raise RuntimeError(f"unexpected referee message: {header}")
            i=int(header[1])
            state=b"".join(ref.stdout.readline() for _ in range(4))
            if ref.stdout.readline().split()!=[b"###Output",str(i).encode(),b"2"]:
                raise RuntimeError("invalid referee output request")
            try:
                # Waiting for a physical core happens before the bot gets its turn input.
                slot = turn_slots.slot(bool(turns[i]),turn_ms) if hasattr(turn_slots,"slot") else turn_slots
                with slot if slot is not None else nullcontext():
                    start=perf_counter()
                    deadline=start+(1.0 if not turns[i] else turn_ms/1000)
                    bots[i].stdin.write(state)
                    arrivals=[]
                    for _ in range(2):
                        arrival=receive(queues[i],deadline)
                        if not arrival[1]:
                            raise EOFError("bot closed stdout before completing the turn")
                        arrivals.append(arrival)
                lines=[line for _,line in arrivals]
                if turns[i]: slowest[i]=max(slowest[i],1000*(arrivals[-1][0]-start))
                for line in lines:
                    fields=line.split()
                    if len(fields)<3 or not line.endswith(b"\n") or any(not re.fullmatch(rb"-?\d+",v) for v in fields[:2]):
                        raise ValueError("invalid output")
                    if fields[2] not in (b"BOOST",b"SHIELD") and not (fields[2].isdigit() and 0<=int(fields[2])<=200):
                        raise ValueError("invalid thrust")
                ref.stdin.write(lines[0]+lines[1])
                if replay_dir:
                    frames.append({"agent":i,"stdout":b"".join(lines).decode().strip()})
            except (Empty, EOFError, ValueError, OSError) as error:
                exit_code=bots[i].poll()
                if exit_code is None and isinstance(error,(EOFError,BrokenPipeError)):
                    try:
                        exit_code=bots[i].wait(timeout=.05)
                    except subprocess.TimeoutExpired:
                        pass
                if exit_code is not None:
                    reason="program_exit"
                elif isinstance(error,Empty):
                    reason="timeout"
                else:
                    reason="invalid output"
                return {"seed":seed,"seat":seat,"won":i!=seat,"turns":max(turns),"end":reason,
                        "offending_seat":i,"exit_code":exit_code,
                        "elapsed_ms":round(1000*(perf_counter()-start),2),"max_turn_ms":[round(x,2) for x in slowest]}
            turns[i]+=1


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate",type=Path)
    parser.add_argument("opponent",type=Path)
    parser.add_argument("--referee",type=Path,default=Path(__file__).resolve().parents[1]/"bin"/"legend-referee.exe")
    draw = parser.add_mutually_exclusive_group()
    draw.add_argument("--seeds", nargs="+", type=int, help="Replay these exact race seeds.")
    draw.add_argument("--random-seeds", type=int, default=4, metavar="COUNT",
                      help="Draw distinct random race seeds (default 4). Each runs in both seats.")
    parser.add_argument("--jobs",type=int,default=1)
    parser.add_argument("--turn-ms",type=int,default=75)
    parser.add_argument("--replay-dir",type=Path)
    args=parser.parse_args()
    if args.jobs<1 or args.turn_ms<1: parser.error("jobs and turn-ms must be positive")
    if args.seeds is None:
        if not 1 <= args.random_seeds < 2**31:
            parser.error("random seed count must be between 1 and 2147483647")
        seeds = SystemRandom().sample(range(1, 2**31), args.random_seeds)
    else:
        seeds = args.seeds
    print("Race seeds " + " ".join(map(str, seeds)), file=sys.stderr, flush=True)
    tasks=[(seed,seat) for seed in seeds for seat in (0,1)]
    if args.replay_dir:args.replay_dir.mkdir(parents=True,exist_ok=True)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures=[pool.submit(play,args.referee.resolve(),args.candidate.resolve(),args.opponent.resolve(),
                             seed,seat,args.turn_ms,args.replay_dir) for seed,seat in tasks]
        for future in futures: print(json.dumps(future.result()),flush=True)
