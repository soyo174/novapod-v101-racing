"""Repository inputs, C++/Go tools and offline replay access for the V69 study."""
import gzip
import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WORK = Path(os.environ.get("MPR_WORK", ROOT/"bin/gen7b_mpc_packing/continuous_gate_ab")).resolve()
EVIDENCE = HERE.parents[1]/"data/v69_evidence.zip"
REFEREE = ROOT/"local/referee/referee.go"
GCC = os.environ.get("MPR_CXX") or shutil.which("g++") or "g++"
GO = os.environ.get("MPR_GO") or shutil.which("go") or "go"
ENV = {**os.environ, "PATH":str(Path(GCC).parent)+os.pathsep+os.environ.get("PATH","")}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump(path, data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


def archived_game(game_id):
    with zipfile.ZipFile(EVIDENCE) as archive:
        packed=archive.read(f"official/{int(game_id)}.json.gz")
    return json.loads(gzip.decompress(packed))


@lru_cache(maxsize=1)
def judge():
    # Key the executable by the exact referee source and publish it atomically.
    WORK.mkdir(exist_ok=True,parents=True)
    binary=WORK/("referee_"+digest(REFEREE)[:16]+".exe")
    if not binary.exists():
        with tempfile.TemporaryDirectory(dir=WORK) as temp:
            built=Path(temp)/"referee.exe"
            subprocess.run([GO,"build","-trimpath","-o",built,REFEREE],check=True,env=ENV)
            if not binary.exists():
                built.replace(binary)
    return binary


def state_history(tape):
    moves=tape["Moves"]
    # One extra command exposes the observation after the final recorded turn.
    lines=["###Validate",str(len(tape["Map"])),*(f"{x} {y}" for x,y in tape["Map"])]
    lines.extend(cmd for frame in [*moves,moves[-1]] for cmd in frame)
    data=subprocess.run([judge()],input=("\n".join(lines)+"\n").encode(),capture_output=True,
        check=True,timeout=20).stdout.splitlines()
    mark=f"###Output {tape['Seat']} ".encode()
    history=[[list(map(int,pod.split())) for pod in data[i-4:i-2]]
             for i,line in enumerate(data) if line.startswith(mark)]
    assert history
    return history,data


def referee_sources(dest):
    text=REFEREE.read_text(encoding="utf8")
    assert text.count("func main() {")==1
    (dest/"rules.go").write_text(text.replace("func main() {","func legacyMain() {"),
                                 encoding="utf8",newline="\n")
    shutil.copyfile(HERE/"v69_bridge.go",dest/"bridge.go")
