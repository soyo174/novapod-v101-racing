"""Build a Windows in-process arena from the frozen standalone C++ bots and Go referee."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from weight_study import ARMS
from paired_gate import ROOT, digest, write

BIN = ROOT / 'bin/v90challenge/resident'
DEFAULT_GCC = Path(os.environ.get('CXX', 'g++'))
DEFAULT_GO = Path(os.environ.get('GO', 'go'))
FLAGS = ['-std=c++17', '-O3', '-mavx2', '-mfma', '-DNDEBUG',
         '-finput-charset=UTF-8', '-fexec-charset=UTF-8']


def wrapper(source, compiler):
    code = source.read_text(encoding='utf8')
    lines = code.split('\n')
    stripped = '\n'.join(s.split('"', 1)[0] + '"";' if len(s) > 16000 else s
                         for s in lines if not s.startswith('#include '))
    expanded = subprocess.run([compiler, '-E', '-P', '-DNDEBUG', '-std=c++17', '-x', 'c++', '-'],
                              input=stripped.encode(), capture_output=True, check=True).stdout.decode()
    main = re.split(r'int\s+main\s*\(\s*\)\s*{', expanded)[-1]
    start = re.search(r'if\s*\(\s*!ok\s*\)\s*break\s*;', main)
    end = re.search(r'obs\s*\.\s*\w+\s*=\s*out\s*;', main)
    if not start or not end or start.end() >= end.end():
        raise ValueError(f'Cannot locate original decision block in {source}')
    body = main[start.end():end.end()]
    namespace = re.search(r'using namespace (\w+)', main)[1]
    net = re.search(r'static (\w+) net\s*;', main)[1]
    search = re.search(r'static (\w+) mc\s*;', main)[1]
    observer, record, array = re.search(r'(\w+)::(\w+) (\w+)\s*\[4\]', main).groups()
    capacity = re.search(r'tr\.n\s*>\s*(\w+)', main)[1]
    rounding = re.search(r'static_cast<long long>\s*\(\s*(\w+)\(out\[i\]\.target', main)[1]
    undef = '\n'.join('#undef ' + name for name in re.findall(r'^#define\s+(\w+)', code, re.M))
    template = (HERE / 'bot.in.cpp').read_text()
    names = dict(INCLUDE=source.as_posix(), UNDEF=undef, NAMESPACE=namespace, NET=net,
                 SEARCH=search, OBSERVER=observer, RECORD=record, INPUT=array, CAP=capacity,
                 ROUND=rounding, BODY=body)
    return re.sub(r'@(\w+)@', lambda m: names[m[1]], template), sha256(body.encode()).hexdigest()


def bridge(source):
    code = source.read_text(encoding='utf8')
    if code.count('func main() {') != 1:
        raise ValueError('Unrecognized referee entry point')
    (BIN / 'rules.go').write_text(code.replace('func main() {', 'func legacyMain() {'), encoding='utf8')
    setup = code.split('//setup global checkpoints', 1)[1].split('outputSetup(currentMap, 2, laps)', 1)[0]
    stats = code.split('frame.pairs = transferPairs', 1)[1].split('for i, pod := range g {', 1)[1]
    stats = 'for i, pod := range g {' + stats.split('if winner := checkpointTimeoutWinner(playerTimeout, paceSeat)', 1)[0]
    (BIN / 'bridge.go').write_text('package main\nfunc startRace(currentMap gameMap) game {\n'
        'globalCp = globalCp[:0]\nplayerTimeout = [2]int{100,100}\nendPasses = [4]int{}\n'
        'firstHundred = struct {turns int; passed [4]int; idle,maxIdle [2]int}{}\n'
        + setup + '\nreturn g\n}\nfunc countProgress(g game, turnCount int) {\n' + stats + '\n}\n', encoding='utf8')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--gcc', type=Path, default=shutil.which('g++') or DEFAULT_GCC)
    p.add_argument('--go', type=Path, default=shutil.which('go') or DEFAULT_GO)
    p.add_argument('--opponent', type=Path, default=ROOT / 'baselines/novapod_submit_v100_c055_safe.cpp')
    p.add_argument('--check-clocks', action='store_true', help='Also build the deterministic CLI/DLL equivalence fixtures.')
    args = p.parse_args()
    BIN.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PATH=str(args.gcc.parent) + os.pathsep + os.environ['PATH'])
    sources = {name: ROOT / 'versions' / src for name, (src, _) in ARMS.items()}
    sources['v100'] = args.opponent.resolve()
    frozen = json.loads((HERE.parent / 'weight_study_results/study.json').read_bytes())['arms']
    ref = ROOT / 'local/referee/referee.go'
    historical = json.loads((HERE.parent / 'v100_first50/frozen.json').read_bytes())
    if digest(ref) != historical['referee_source']:
        raise ValueError('Referee source differs from the frozen races')
    bridge(ref)
    shutil.copyfile(HERE / 'host_windows.go', BIN / 'host_windows.go')
    subprocess.run([args.go, 'build', '-trimpath', '-o', 'worker.exe', 'rules.go', 'bridge.go',
                    'host_windows.go'], cwd=BIN, env=env, check=True)
    def build(item):
        name, source = item
        expected = frozen[name]['source'] if name in ARMS else historical['files']['target_source']
        if digest(source) != expected:
            raise ValueError(f'Changed strategy source: {source}')
        wrapped, body_hash = wrapper(source, args.gcc)
        cpp = BIN / (name + '.cpp')
        cpp.write_text(wrapped, encoding='utf8')
        dll = BIN / (name + '.dll')
        base = [args.gcc, *FLAGS, '-static-libgcc', '-static-libstdc++']
        def compile_to(flags, src, output):
            result = subprocess.run([*base, *flags, src, '-o', output], env=env, capture_output=True)
            if result.returncode:
                log = BIN / (output.stem + '.log')
                log.write_bytes(result.stderr)
                raise ValueError(f'Compilation failed: {log}\n{result.stderr.decode(errors="replace")[:1100]}')
        compile_to(['-shared'], cpp, dll)
        if args.check_clocks:
            clock = ['-include', str(HERE / 'fixture_clock.hpp')]
            compile_to([*clock, '-shared'], cpp, BIN / (name + '_check.dll'))
            compile_to(clock, source, BIN / (name + '_check.exe'))
        print(f'Built {name}', flush=True)
        return name, dict(source=expected, dll=digest(dll), decision_block=body_hash)
    with ThreadPoolExecutor(2) as pool:
        strategies = dict(pool.map(build, sources.items()))
    manifest = dict(strategies=strategies, worker=digest(BIN/'worker.exe'), referee_source=digest(ref),
                    reference_referee=digest(BIN.parent/'referee.exe'), flags=FLAGS,
                    compiler=subprocess.check_output([args.gcc, '-dumpfullversion'], env=env, text=True).strip(),
                    go=subprocess.check_output([args.go, 'version'], text=True).strip())
    write(BIN / 'build.json', manifest)


if __name__ == '__main__':
    main()
