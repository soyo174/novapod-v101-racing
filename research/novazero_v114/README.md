# NovaZero V113 – V115b Reproducibility & Gen-8 Training Package

Complete self-contained code, weights (including full-precision float32 `.pt`, 18-bit self-play weights, and 16-bit `<100K` packed weights), manifests, benchmark logs, and portable self-play / GPU training / quantization / submission scripts for reproducing **NovaPod V115b (`#41942642`) — CodinGame Global `#2 / 237,540` (Legend `#2 / 2,459`, score `53.21`)** and continuing the **Gen-8** flywheel toward Global `#1`.

See [../../HANDOFF_V114.md](../../HANDOFF_V114.md) (especially Sections 8–9) for the full technical report, finalized ladder results, and step-by-step Gen-8 continuation commands.

## Directory Layout
- `env-manifest.json` — Exact OS, Python, PyTorch, CUDA, GPU, CPU, Zig compiler, and CG VM compiler specs.
- `data-manifest.json` — Complete SHA-256, sample count, byte size, fp16 record layout (`550 × fp16`), anti-overfitting guarantees, and exact regeneration commands for self-play shards (`Gen-1` through `Gen-7`, `215,000` games, `15.29M` samples).
- `submissions-manifest.json` — Exact UTF-16 lengths, SHA-256 hashes, CG VM status, and ladder submission IDs for `V111`..`V115b` in `../../versions/`.
- `requirements-novazero.txt` — Python dependencies for GPU training and packing.
- `src/` — Standalone unminified C++17 sources:
  - `novazero_sp_v114.cpp` — 10-thread L2-resident AVX2 self-play engine (official 500-turn limit + `min(t)<=55` deadlock enrichment).
  - `novapod_v113_1_raw.cpp`, `novapod_v114_raw.cpp` — Unminified bot sources with `MPR_BUDGET`/`MPR_BUDGET1` support for local benchmarking.
- `scripts/` — Portable builders, GPU trainers, quantization packer, end-to-end Gen-8 runner, and CG VM verifier:
  - `run_gen8_pipeline.py` — **One-command end-to-end Gen-8+ flywheel runner** (compile `novazero_sp_v114` -> self-play -> audit -> GPU train -> quantize & pack `<100K` -> GCC 20-turn timing -> optional CG VM verify/submit).
  - `train_novazero_g7.py` — Main PyTorch GPU trainer with multi-shard mixing, 4-way zero-sum symmetry, QAT, `lt_vz` deadlock monitoring, and `.pt` + 18-bit `.txt` export.
  - `pack_v115b_quantize.py` — Portable float32 `.pt` -> `<100K` UTF-16 quantization grid search & submission packer.
  - `build_novazero_sp_v114.py` / `build_novazero_sp_v113.py` — Builders for the 500-turn and 340-turn self-play engines.
  - `build_novazero_arena.py`, `build_novazero_cmcgs.py`, `train_novazero.py`, `pack_v114.py`, `pack_v114_1_fix.py`, `pack_mpc_quantized.py`, `verify_cg_vm.py`.
- `weights/` — Gen-1 through **Gen-7b** (`Legend #2 / 53.21`) weights, metrics JSONs, plus full float32 `nz_g7b_clean_nb3.pt` and submitted 16-bit `nz_g7b_l0=71_i15_p15_v47_b16_weights.txt`.
- `results/` — Raw `holdout20` blind duel JSON logs and ladder receipts.
