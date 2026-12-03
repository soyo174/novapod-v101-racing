# NovaPod V105 复现与接手交接指南

现役动态时间版与本轮实战研究请先读 [41888853 接手记录](HANDOFF_41888853.md)。下文保留截至 41887535 的架构与训练历史。

本文档面向接手开发的工程师或 Agent，完整说明 **V104.1 → V105.0 → V105.1** 的架构演进、可复现工具链、已验证正收益/反例结论，以及下一阶段冲刺 Legend 前 3–5 的清晰路线。

---

## 1. 版本演进与线上里程碑

| 版本 | 源码路径 | UTF-16 | CodinGame 提交 | 线上 / 离线核心数据 |
|---|---|---:|---|---|
| **V101** | `versions/novapod_submit_v101_candidate.cpp` | 99,951 | `41876343` | 历史基线（对 V100 `38/50`） |
| **V103** | `versions/novapod_v103_f2b.cpp` | 99,968 | — | F2+B 基线（线上 `63.04%`） |
| **V104.1** | `versions/novapod_v104_1.cpp` | 99,970 | `41885240` | Legend **`#8` (`48.49`)**，`156W-70L (69.03%)`，0 单步超时 |
| **V105.0** | `versions/novapod_v105_0.cpp` | 99,959 | `41886440` | Legend **`#7` (`49.84`)**，`165W-0D-67L (71.12%)`，`vs #16+ 84-0`，0 单步超时 |
| **V105.1** | `versions/novapod_v105_1.cpp` | 99,966 | `41887535` | 合入全部 3 项关键修复（过点救援 `l[98]` + `7×7` 联合解码、`rm_widen` 防混排、`bp4_j49` 双车护盾防覆盖），已提交 Legend 结算中 |

详细实验记录见 [V104_EXPERIMENTS.md](V104_EXPERIMENTS.md)、[V105_EXPERIMENTS.md](V105_EXPERIMENTS.md) 与 [research/v105_challenge/joint_audit.md](research/v105_challenge/joint_audit.md)。

---

## 2. 目录结构与核心文件

- `versions/`：归档的可直接提交 CodinGame 的 `< 100,000` UTF-16 单文件 C++ 版本（`novapod_v105_1.cpp` 为最新定版）。
- `experiments/`：各独立研究候选（含 `novapod_v105_rescue_only.cpp`、`novapod_v105_joint_rescue_candidate.cpp`、`novapod_v105_1_bp4_shield_candidate.cpp`）。
- `research/v105_challenge/`：从 V105.0（`41886440`）逐字节重建 V105.1 的确定性补丁生成器 `build_candidate.py`、线上 67 场负局统计 `ladder_losses.json` 与深度源码审计 `joint_audit.md`。
- `research/v105_pipeline/`：**完整可复现研发流水线**（无任何硬编码本机路径）：
  - `v105_sym98_v2.cpp`：未压缩、可读、已同步全部 V105.1 修复的主开发源码（支持 `MPR_BUDGET`、`MPR_BUDGET1`、`MPR_WEIGHTS_FILE`、`MPR_DUMP_FILE`、`MPR_ROOT_NOISE` 环境变量）。
  - `weights_v5_sym98.txt`：V105.0/V105.1 现役 V5 ANS 量化权重串（`61,436` 字符，`gen2_6b_frz`，`inner_qmax=31, pol_qmax=31`）。
  - `net_v5_codec.py`：NetV5 权重的完整 Python 编解码器（支持 `30/65 → 98` 对称热启、6-bit/5-bit 量化与 ANS 打包）。
  - `train_sym98.py`：PyTorch CUDA/CPU QAT 训练器（支持左右镜像增强、`--freeze-trunk` 或锚定全网微调）。
  - `gen_az_data_v2.py`：Pure-Nash 自对弈样本生成器（自动排除全部 45 张评测图种子，每样本 325 个 `float32`）。
  - `pack_v105_clean.py`：无损 C++ 词法宏压缩打包器（将可读 `v105_sym98_v2.cpp` + 权重串压进 `< 100,000` UTF-16）。
  - `eval_dual_regime.py`：慢速机（`8.5ms` CG-Haswell 模拟）+ 桌面（`38ms`）双机制评测器。
  - `verify_bp4_shield.py`：4 类（8 组子用例）`bp4_j49` 固定输入前后对照单测 + C++17 `O3/AVX2` + 权重 + 重建全自动核验脚本。
  - `eval_seeds_base25.json` / `eval_seeds_holdout20.json`：固定的 25 张开发图与 20 张未见保留图种子。

---

## 3. 一键复现命令（均在仓库根目录执行）

### 3.1 逐字节重建 V105.1 并运行全套静态/单测核验
```sh
# 1) 从 V105.0 (submission 41886440) 逐字节重建 V105.1
python research/v105_challenge/build_candidate.py --bp4-shield bin/rebuilt_v105_1.cpp

# 2) 运行 4 类 (8 组) bp4_j49 护盾覆盖前后对照单测 + C++17 O3/AVX2 编译 + 权重与字节核对
#    (自动检测 PATH 中的 g++ / clang++ / zig，也可用 --compiler "g++" 或 --compiler "zig c++" 指定)
python research/v105_pipeline/verify_bp4_shield.py
```

### 3.2 编译裁判与可读源码并运行双机制基准（CG 慢机模拟 + 桌面满血）
```sh
# 1) 编译 Go 裁判
go build -trimpath -o bin/referee local/referee/referee.go

# 2) 编译 V105.1 / V105.0 / V104.1（g++ 或 zig c++）
g++ -std=c++17 -O3 -mavx2 -mfma -mbmi2 -mpopcnt -mlzcnt -DNDEBUG versions/novapod_v105_1.cpp -o bin/v105_1
g++ -std=c++17 -O3 -mavx2 -mfma -mbmi2 -mpopcnt -mlzcnt -DNDEBUG versions/novapod_v105_0.cpp -o bin/v105_0
g++ -std=c++17 -O3 -mavx2 -mfma -mbmi2 -mpopcnt -mlzcnt -DNDEBUG versions/novapod_v104_1.cpp -o bin/v104_1

# 3) 在未见 holdout20 上运行双机制对比（CG-Haswell 8.5ms 慢机模拟 + 桌面 38ms）
python research/v105_pipeline/eval_dual_regime.py \
  --cand bin/v105_1 \
  --opponents bin/v105_0 bin/v104_1 \
  --referee bin/referee \
  --panel holdout20 --jobs 4 --tag v105_1_check
```

### 3.3 自对弈 → GPU QAT 训练 → 重新打包 `< 100k` 完整闭环
```sh
# 1) 编译可读研发版（支持 MPR_DUMP_FILE / MPR_WEIGHTS_FILE / MPR_ROOT_NOISE）
g++ -std=c++20 -O3 -mavx2 -mfma -mbmi2 -DNDEBUG research/v105_pipeline/v105_sym98_v2.cpp -o bin/v105_dev

# 2) 生成 600 局 Pure-Nash 训练数据（自动排除 45 张评测图种子）
python research/v105_pipeline/gen_az_data_v2.py \
  --bot bin/v105_dev --referee bin/referee \
  --weights-file research/v105_pipeline/weights_v5_sym98.txt \
  --opponents v104=bin/v104_1:3 \
  --games 600 --jobs 4 --budget-ms 18.0 --root-noise 0.08 \
  --out-bin bin/train_shard.bin

# 3) PyTorch CUDA QAT 训练（导出 weights_v5_sym98.txt）
python research/v105_pipeline/train_sym98.py \
  --shards bin/train_shard.bin \
  --init-weights research/v105_pipeline/weights_v5_sym98.txt \
  --out-dir bin/trained_run \
  --freeze-trunk --lr-head 6e-4 --inner-qmax 31 --pol-qmax 31 --epochs 16 --qat-start 4

# 4) 从可读源码 + 新权重无损打包为 < 100,000 UTF-16 提交版
python research/v105_pipeline/pack_v105_clean.py \
  --src research/v105_pipeline/v105_sym98_v2.cpp \
  --weights bin/trained_run/weights_v5_sym98.txt \
  --out bin/novapod_packed.cpp
```

---

## 4. 关键工程经验（避免重复踩坑）

### 已验证有效（务必保留）
1. **Pure Nash `dc()` + 对称 `49+49 = 98` 联合策略头 + `d==1` 奇数层叶子缓存 + `u8×s8` 策略头（`pol_qmax=31`）**：彻底去掉 `F2+B` 滚回，树复用达 `88–91.5%`，吞吐 `+12.6% ~ +14.4%`。
2. **CodinGame 编译器与硬件池实证**：CG 默认 `g++ 11.2.0` 不开 `-O3/-mavx2` 且预处理期 `__AVX2__`/`__OPTIMIZE__` 读为 `0`，必须靠源码头 `#pragma GCC optimize("O3,inline-functions")` 与 `#pragma GCC target("avx2,fma,bmi2,popcnt,lzcnt")` 激活（不可用 `#ifdef __AVX2__` 保护 SIMD 分支！）。服务器混跑老 Haswell（`38ms ≈ 3,550–4,680 it/t`）与新 EPYC-Milan（`38ms ≈ 5,630–8,280 it/t`），全池无 AVX-512，必须以 **本地 `8.5ms` 慢机 + `38ms` 桌面双机制** 共同把关，并守住 `36/38ms + SB_ADAPT v3`。
3. **V105.1 三项硬核修复**：过点救援 `l[98]` + `7×7` 联合解码、`rm_widen` 双回复截断防混排、`bp4_j49` 双车护盾防覆盖补位。

### 已验证有毒 / 无效（切勿回退）
1. **`F2+B` 两阶段反制搜索**：同源内战偏强但外战净亏且破坏树复用。
2. **`L[0]` 输入层降 6-bit `u8×s8` 量化**：224 维特征量纲悬殊，误差过大导致胜率暴跌。
3. **在 `struct 刢` 物理引擎里用近似三角函数或过紧碰撞剪枝（`12e6`）**：会与裁判物理脱节，导致 38ms 深搜大幅倒退。
4. **用低预算带噪小数据直接放开原 `v51a` 价值头微调**：破坏终局/过点校准，使 `CPTO` 激增。

---

## 5. 接手后的下一阶段最高收益方向（冲刺 Legend 前 3–5）

1. **V105.2 慢机非 NN 零损提速（保持 `struct 刢` 物理 100% 位精确）**：
   - `rdtsc` 剖析显示非 NN 路径占总耗时 `36%`（`FEAT 12.7% + PIAO 8.9% + PHYS 6.2% + PUCT 8.2%`）。
   - 只动零风险项：`凹()` 安全碰撞剪枝（`c > 26e6`，距离 `> 5,160` 数学不可能单回合碰撞）+ `bp4_j49` 紧凑合法动作表 + 仅在特征提取 `凑/凴/凳` 使用 `sqrtf`/查表三角，实测双机制无损且 CG 真机吞吐再涨 `+12%~18%`。
2. **V106 5-bit 大容量主干网络（`~210K` 参数压进 `< 59K` 字符）+ 高质量蒸馏训练**：
   - 冻结 `v51a` 162.5K 主干单调最后一层线性头已见顶（Gen-3 52.5 万样本验证 `val_u 1.9467→1.9452`）。
   - 用 `net_v5_codec.py` 已内置的 5-bit（`inner_qmax=15`）将隐藏宽度/残差块扩容至 ~210K 参数，并用 **高预算 Pure-Nash 策略 + `v51a` 价值蒸馏 + 终局胜负联合损失** 在 100 万+ 局面训练。
3. **其余审计发现（见 `research/v105_challenge/joint_audit.md`）**：
   - 500 回合上限平局判定 `凫/冿` 与裁判对齐；
   - 过点可达性 `劜` 在队友助推碰撞场景下的保守误判评估。
