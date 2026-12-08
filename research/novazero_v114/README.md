# NovaZero V113 / V114 Reproducibility Package

Complete self-contained code, weights, manifests, benchmark logs, and build/training/packing scripts for reproducing **NovaPod V113** (CodinGame Legend `#3 / 51.44`) and **NovaPod V114** (`Gen-6 nb=3` + all 12 code-review fixes; `85.0%` vs sealed `V20.0`, `85.0%` vs `sb_v65`, `65.0%` vs `V113`, `60.0%` vs `sb_v66`).

See [../../HANDOFF_V114.md](../../HANDOFF_V114.md) for the full technical report, results tables, and step-by-step commands.

The [Gen7b / V69 handoff](V69_HANDOFF.md) includes the five-course, 80-game comparison, the 18-bit bot sources, replay telemetry, original action streams and offline reproduction commands.

## Directory Layout
- `env-manifest.json` — Exact OS, Python, PyTorch, CUDA, GPU, CPU, Zig compiler, and CG VM compiler specs.
- `data-manifest.json` — Complete SHA-256, sample count, byte size, fp16 record layout (`550 × fp16`), anti-overfitting guarantees, and exact regeneration commands for all 6 self-play shards (`175,000` games, `10,722,466` samples).
- `submissions-manifest.json` — Exact UTF-16 lengths, SHA-256 hashes, CG VM status, and ladder submission IDs for `V111`..`V114` in `../../versions/`.
- `requirements-novazero.txt` — Python dependencies for GPU training and packing.
- `src/` — Standalone unminified C++17 sources (`novapod_v113_1_raw.cpp`, `novapod_v114_raw.cpp`) with `MPR_BUDGET`/`MPR_BUDGET1` support for local benchmarking.
- `scripts/` — Portable builders, trainer, UTF-16 minifier/packer, and CG VM verifier:
  - `build_novazero_sp_v113.py` — Builds 10-thread L2-resident AVX2 `V113`-search self-play engine (`~31K` games/hr at `fast=256 / deep=1024`).
  - `build_novazero_arena.py` — Builds 10-thread equal-eval head-to-head arena.
  - `build_novazero_cmcgs.py` — Builds Path B `CMCGS v3` 4-step continuous trajectory CEM arena.
  - `train_novazero.py` — PyTorch GPU trainer with 4-way zero-sum symmetry and QAT.
  - `pack_v114.py` — Auto-renaming + greedy multi-token `#define` UTF-16 minifier (`< 100,000` UTF-16).
  - `verify_cg_vm.py` — Local smoke test + real CodinGame GCC 11.2.0 VM `vs default` test (reads token from `~/.config/codingame/token`, never logs credentials or nicknames).
- `weights/` — Gen-1 through Gen-6 `nb=3` (`3×160×112`, `98-pol sym98`) quantized weight files and training metrics JSONs.
- `results/` — Raw 40-game `holdout20` blind duel JSON logs and aggregated `summary_v113_v114.json`.
