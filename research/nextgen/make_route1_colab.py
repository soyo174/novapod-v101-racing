"""Bundle the same in-process V110 self-play for a Linux Colab runtime."""
import argparse
from base64 import b64encode
from io import BytesIO
import json
from pathlib import Path
import zipfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

LOADER = r'''/*
#cgo linux LDFLAGS: -ldl
#include <stdint.h>
#include <stdlib.h>
#include <dlfcn.h>
static int reset_bot(void *f, int laps, int n, const int32_t *map) {
    return ((int (*)(int, int, const int32_t *))f)(laps, n, map);
}
static int play_bot(void *f, const int32_t *state, int32_t *moves) {
    return ((int (*)(const int32_t *, int32_t *))f)(state, moves);
}
static void end_bot(void *f) { ((void (*)(void))f)(); }
*/
import "C"
'''

ACTOR = r'''type strategy struct { reset, turn, end unsafe.Pointer }
var modules = map[string]*strategy{}

func module(name string) (*strategy, error) {
    if mod := modules[name]; mod != nil { return mod, nil }
    if len(name) != 65 || name[0] != 'm' { return nil, fmt.Errorf("invalid library id") }
    if _, err := hex.DecodeString(name[1:]); err != nil { return nil, err }
    exe, err := os.Executable()
    if err != nil { return nil, err }
    path := C.CString(filepath.Join(filepath.Dir(exe), name+".so"))
    defer C.free(unsafe.Pointer(path))
    dll := C.dlopen(path, C.RTLD_NOW|C.RTLD_LOCAL)
    if dll == nil { return nil, fmt.Errorf("load %s: %s", name, C.GoString(C.dlerror())) }
    get := func(symbol string) unsafe.Pointer {
        key := C.CString(symbol)
        defer C.free(unsafe.Pointer(key))
        return C.dlsym(dll, key)
    }
    mod := &strategy{get("bot_reset"), get("bot_turn"), get("bot_end")}
    if mod.reset == nil || mod.turn == nil || mod.end == nil { return nil, fmt.Errorf("missing strategy entry point") }
    modules[name] = mod
    return mod, nil
}

func (s *strategy) start(coords []int32) error {
    rc := C.reset_bot(s.reset, 3, C.int(len(coords)/2), (*C.int32_t)(unsafe.Pointer(&coords[0])))
    runtime.KeepAlive(coords)
    if rc != 0 { return fmt.Errorf("bot_reset returned %d", int(rc)) }
    return nil
}
type decision struct { commands teamCommands; duration time.Duration; rc uintptr }
func (s *strategy) choose(obs *observation, d *decision) {
    start := time.Now()
    d.rc = uintptr(C.play_bot(s.turn, (*C.int32_t)(unsafe.Pointer(&obs[0])), (*C.int32_t)(unsafe.Pointer(&d.commands[0][0]))))
    d.duration = time.Since(start)
    runtime.KeepAlive(obs)
    runtime.KeepAlive(d)
}
'''

SETUP = '''import hashlib, io, json, os, pathlib, shutil, subprocess, sys, zipfile
work = pathlib.Path('/content/novapod-route1')
work.mkdir(exist_ok=True)
zipfile.ZipFile(io.BytesIO(base64.b64decode(BUNDLE))).extractall(work)
if not shutil.which('go'):
    subprocess.run(['apt-get', 'update', '-qq'], check=True)
    subprocess.run(['apt-get', 'install', '-y', '-qq', 'golang-go'], check=True)
actors = work / 'actors'
env = {**os.environ, 'CGO_ENABLED':'1'}
subprocess.run(['go','build','-trimpath','-o',str(actors/'worker'),'rules.go','bridge.go','host_linux.go'],
               cwd=work/'referee',env=env,check=True)
subprocess.run(['go','build','-trimpath','-o',str(work/'referee-cli'),'referee.go'],cwd=work/'referee',env=env,check=True)
metadata = json.loads((actors/'actors.json').read_text())
for slot, actor in enumerate(metadata['modules']):
    dll = actors/f'actor-{slot}.so'
    src = actors/f'search-{slot}.cpp'
    subprocess.run(['g++','-std=gnu++17','-O3','-DNDEBUG','-shared','-fPIC','-s',
                    '-D__declspec(x)=__attribute__((visibility("default")))',str(src),'-o',str(dll)],check=True)
    actor['module'] = 'm' + hashlib.sha256(dll.read_bytes()).hexdigest()
    dll.replace(actors/(actor['module']+'.so'))
metadata['worker'] = hashlib.sha256((actors/'worker').read_bytes()).hexdigest()
(actors/'actors.json').write_text(json.dumps(metadata))
sys.path.insert(0, str(work/'research/nextgen'))
from route1_collect import cpu_budget
workers = cpu_budget()
print(f'Colab CPU quota: {workers}; using {workers} parallel in-process games.',flush=True)
'''

COLLECT = '''import time

archive_dir = pathlib.Path('/content/NovaPodRoute1')
archive_dir.mkdir(exist_ok=True)
args = [sys.executable, '-u', str(work/'research/nextgen/route1_collect.py'),
        '--out', str(work), '--referee', str(work/'referee-cli'), '--jobs', str(workers)]
for lower in range(start, end, batch):
    upper = min(lower + batch, end)
    started = time.monotonic()
    cmd = args + ['--start', str(lower), '--games', str(upper)]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1) as collector:
        for line in collector.stdout:
            print(line, end='', flush=True)
        if collector.wait():
            raise subprocess.CalledProcessError(collector.returncode, cmd)
    path = archive_dir / f'games-{lower:05d}-{upper:05d}.zip'
    partial = path.with_suffix('.part')
    with zipfile.ZipFile(partial, 'w', compression=zipfile.ZIP_STORED) as archive:
        for game in (work/'games').glob('*.npz'):
            if lower <= int(game.name.split('-')[0]) < upper:
                archive.write(game, game.name)
    partial.replace(path)
    elapsed = time.monotonic() - started
    print(f'Colab {upper-start}/{end-start} | {60*(upper-lower)/elapsed:.1f} games/min in latest batch | {path.name}', flush=True)
'''


def package(root):
    windows = (root / "bin/nextgen/resident/host_windows.go").read_text("utf-8")
    pos = windows.index('import (')
    source = windows[:pos] + LOADER + windows[pos:]
    source = source.replace('\t"syscall"\n', "")
    a = source.index("type strategy struct")
    b = source.index("func publicState", a)
    source = source[:a] + ACTOR + source[b:]
    source = source.replace("defer bots[i].end.Call()", "defer C.end_bot(bots[i].end)")
    data = BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("referee/host_linux.go", source)
        for filename in ("bridge.go", "rules.go"):
            z.write(root / "bin/nextgen/resident" / filename, "referee/" + filename)
        z.write(root / "local/referee/referee.go", "referee/referee.go")
        for filename in ("search-0.cpp", "search-1.cpp", "actors.json"):
            z.write(root / "bin/nextgen/route1/actors" / filename, "actors/" + filename)
        for file in ("research/nextgen/route1_collect.py", "research/v105_pipeline/eval_seeds_base25.json",
                     "research/v105_pipeline/eval_seeds_holdout20.json"):
            z.write(root / file, file)
    return data.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--start", type=int, default=4800)
    parser.add_argument("--end", type=int, default=5340)
    args = parser.parse_args()
    if not 0 <= args.start < args.end:
        parser.error("Expected a nonempty half-open game range")
    binary = package(ROOT)
    args.output.with_suffix(".zip").write_bytes(binary)
    setup = 'import base64\nBUNDLE = "' + b64encode(binary).decode("ascii") + '"\n' + SETUP
    cells = [{"cell_type": "markdown", "metadata": {}, "source": ["# NovaPod Route 1 self-play\n",
              f"This worker collects game indices {args.start:,}–{args.end-1:,}. "
              "Download completed archives from `/content/NovaPodRoute1` before disconnecting.\n"]}]
    collect = f"start, end, batch = {args.start}, {args.end}, 60\n" + COLLECT
    for code in (setup, collect):
        cells.append(dict(cell_type="code", metadata={}, execution_count=None, outputs=[], source=code.splitlines(True)))
    args.output.write_text(json.dumps(dict(cells=cells, nbformat=4, nbformat_minor=0,
                                          metadata={"kernelspec": {"name": "python3", "display_name": "Python 3"}}), indent=1), "utf-8")
    print(args.output, len(binary), "bytes of inputs")


if __name__ == "__main__":
    main()
