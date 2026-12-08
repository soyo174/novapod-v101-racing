# NovaPod V113 / V114 阶段交接与复现文档

本轮工作完成了 **NovaZero 6 代纯零和自博弈飞轮（175,000 局 / 1,072 万样本 / >150 亿次 MCTS 推理）**、**`nb=3`（`3×160×112`, 220.5K 参数, `sym98` 联合策略头）网络升级**、**`V113` 新搜索引擎重构**以及三轮共 **16 项代码逻辑与时限审查修复**。

- **天梯里程碑**：`V113`（提交号 `#41934603`）在 CodinGame Legend 结算 **`51.44`（全球 `#3 / 237,517`，Legend `#3 / 2,455`）**；修复版 `V113.1`（`#41934982`）评估中（`68% / 50.44 / #3`）。
- **最新冻结成品**：`V114`（[versions/novapod_v114_submit.cpp](versions/novapod_v114_submit.cpp)，`99,913 / 100,000` UTF-16，已通过 CodinGame 真机 GCC 11.2.0 VM 验收）集成 **`Gen-6` 大脑** 与 **全部 16 项代码审查修复**，在 160 局 `holdout20` 等时盲测中全面大胜所有基准与陪练，全程 `0 / 160` 超时。

---

## 1. 端到端 40 局盲测成绩汇总（`holdout20`，换位 40 局，等时 `26ms / 380ms`）

> 所有训练与自博弈均严格排除 45 张官方评估种子（`eval_seeds_base25.json` + `eval_seeds_holdout20.json`），且从未在 `V20.0`、`sb_v65`、`sb_v66` 上做任何训练或过拟合调参。原始逐局记录见 [research/novazero_v114/results/summary_v113_v114.json](research/novazero_v114/results/summary_v113_v114.json)。

| 对手 | `v110`（旧搜+V105） | `v112`（旧搜+Gen5+CMCGS） | `V113-A`（新搜+Gen5） | `V113-A2`（新搜+Gen5+`norl`） | **`V114`（`Gen-6` 新引擎自博弈）** | `V114` CPTO（我:敌） |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 密封 **`V20.0`** | `55.0%` | `65.0%` | `81.2%` (`32W-1D-7L`) | — | **`85.0%` (`34W-0D-6L`, `+301 Elo`)** | **`0 : 7`** |
| **`sb_v65`** | `35.0%` | `51.2%` | `82.5%` (`33W-0D-7L`) | — | **`85.0%` (`34W-0D-6L`, `+301 Elo`)** | **`1 : 8`** |
| **`V113-A2`（Gen-5）** | — | — | — | `50.0%` | **`65.0%` (`26W-0D-14L`, `+108 Elo`)** | **`1 : 7`** |
| **`sb_v66`** | `5.0%` | `7.5%` | `42.5%` (`16W-2D-22L`) | `48.6%` 净胜（纯竞速 `57.1%`） | **`60.0%` (`24W-0D-16L`, `+70 Elo`)** | `6 : 2` |

---

## 2. 核心技术路线与演进结论

### A. 路径 A：6 代 NovaZero 纯零和自博弈飞轮（`nb=3, 220.5K, sym98`）

| 代际 | 数据集 | 局数 | 样本数（×4 对称视图） | 自博弈搜索配置 | 同引擎盲测进步 |
| --- | --- | ---: | ---: | --- | --- |
| Gen-1 | `gen1_20k.f16` | 20,000 | 1,277,413 | 旧搜 `k=10/4`, `fast=64 / deep=320` | `52.8%` vs V105.1 |
| Gen-2 | `gen2_25k_nash.f16` | 25,000 | 1,648,456 | 旧搜修正 `N>0` Nash + 随机 `pov_flip`, `96/512` | `61.7%` vs V105.1 (`70.0%` vs G1) |
| Gen-3 | `gen3_30k_nash.f16` | 30,000 | 1,890,920 | 旧搜 `128/640` | `72.2%` vs V105.1 (`73.8%` vs sb_v65 权重) |
| Gen-4 | `gen4_30k_clean.f16` | 30,000 | 1,808,597 | 引入 KataGo 单分叉零污染 CF（`hist.clear()`）, `128/640` | `77.8%` vs V105.1 (`+89 Elo` 单代飞跃) |
| Gen-5 | `gen5_35k_clean.f16` | 35,000 | 2,129,726 | 旧搜 `192/1024`, 单分叉零污染 CF | `82.5%` vs V105.1（同搜下 `71.7%` vs sb_v66 权重） |
| **Gen-6** | `gen6_35k_v113.f16` | **35,000** | **1,967,354** | **升级为 `V113` 新引擎（`k=12/8` + `dv()` + `vs(v)` + `dv1`）, `256/1024` + KataGo PCR** | **端到端 `65.0%` vs Gen-5（CPTO `1:7`），`60.0%` vs `sb_v66`，`85.0%` vs 密封 `V20.0`** |

- 完整数据集清单（含各分片字节数、样本数、SHA-256 与逐条重建命令）见 [research/novazero_v114/data-manifest.json](research/novazero_v114/data-manifest.json)。
- Gen-1 至 Gen-6 全部量化权重与指标 JSON 已直接随仓保存在 [research/novazero_v114/weights/](research/novazero_v114/weights/)。

### B. 路径 B：`CMCGS` 连续物理轨迹探索结论
- 在旧搜框架下，`CMCGS v3`（4 拍连续物理 CEM + 首拍亚度精修 + 3 臂注入 + `d=1` 连续续拍，并修复 P1 越界对手轨迹读取与 P2 过门去重）相对纯离散 MCTS 带来 `+215 Elo`（`77.5%` on `holdout20`），并打包为 [versions/novapod_v112_cmcgs_g5.cpp](versions/novapod_v112_cmcgs_g5.cpp)。
- 迁移至 `V113` 新搜索引擎（自带 25 动作连续物理加宽 `rw()` + `0.65` 根访问衰减 + `N=2` 预注入）后，在 `rw()` 之上追加 1-ply 亚度坐标精修（`v113b_polish`）40 局盲测为 `18W-22L (45.0%)`，未超过干净的 `v113a2_norl`（`48.6%`），因此生产主线定型为 `V113/V114` 引擎架构。`CMCGS` 独立实验构建脚本保留在 [research/novazero_v114/scripts/build_novazero_cmcgs.py](research/novazero_v114/scripts/build_novazero_cmcgs.py)。

### C. `V113` 搜索引擎重构与量化悬崖
1. **搜索升级（带来 `+35% / +385 Elo` 端到端跃迁）**：
   - `k_root = 12, k_int = 8`（独立根数组 `RC[2][26]` 保持内层节点紧凑）
   - `dv(g, v)` 平滑卡位超时塑形（敌艇蹲门 `< 3000` 加罚 `+20` 拍、挡线 `< 1600` 加罚 `+10` 拍，替代 `r16()`）
   - `vs(v) = 0.30 + 0.70*(1 - v²)` 方差缩放 PUCT / FPU / KL-Nash
   - 奇数层 value-only 展开 + 二次访问零和 `dv1` 折扣反传修正
   - 去掉 `rw()` 中的 `0.012f * RL` 原始 logit 惩罚（`Gen-5/6` 原始 logit 极差为 `28.0`，去掉后消除对稀有连续动作的 `-0.30` 错杀）
   - `24,000` 节点跨回合复用 `kp()` + `sym98` 全 49 维联合对手策略头（`bk<7>` 替代 `bk<8>`）
2. **量化悬崖实测结论（100,000 UTF-16 硬约束内）**：
   - 隐藏层 `inner_qmax = 7` 跌落 `-157 Elo`（`28.8%`），`l0_qmax = 47` 跌落 `-125 Elo`（`32.5%`）。
   - **最优无损配方**：保留全部 6 层隐藏层满 5-bit（`inner_qmax = 15`），结合原生单字标识符重命名 + 贪心多 token `#define` 压缩（`code_only ≈ 32.1K` UTF-16），在 `l0=79..103, inner=15, pol=15, val1=95..127, bits=16` 下可实现 `mse_z / corr` 零损失且稳居 `< 100,000` UTF-16。

### D. 三轮共 16 项代码逻辑与时限审查修复（已全部合入 `V114.1`，天梯提交 `#41935363`）
1. **整拍硬时限 + 立即发令兜底（[P1]）**：读入首个整数 `Z0[0][0]` 即刻打点 `T0`；主搜索提前于 `dl = b - 4.0ms`（`62ms` 预算下于 `58.0ms` 截止）；`dc()` 在构矩阵前及每 16 步检 `ms() >= b - 2.0ms` 立即返回；`po()` 仅在 `ms() < b - 1.0ms` 时执行否则直接发令。20 回合端到端实测均值 **`58.19ms` / 峰值 `58.27ms`**（超 `60ms` `0/19`）。
2. **近似子树复用缓存终局校验（[P1]）**：`mt()` 记录匹配误差 `ME`，仅 `ME < 1e-4 && H2 < 0` 视为精确复用；非精确复用时若 `min(tm) <= 8`、任意艇距终点 `<= 2` 门或深度-1 含终局则整树重建，且全深度 BFS 不拷贝任何缓存 `tm` 终局。
3. **双护盾假设生命周期与根部贯通（[P2]）**：`sy()` 入口即清 `H2 = -1; W2 = 0.f;` 杜绝回退泄漏；近距（`< 1600`）双护盾歧义时，`H2 / W2` 同步贯通根部 `ev(*PL, 0)`、`rw()` 1-ply 加宽及根子节点 `А()`。
4. **碰撞救门纳入 CPTO 估值（[P2]）**：`dv()` 中 `dm()` 判不可单艇到达且 `t[s] >= 1` 时，若存在其他艇位于 `900 + 750 * t[s]` 碰撞可达半径内，改用 `0.25*v + 0.75*tg` 软拉保留梯度。
5. **QRE 未搜索格严格约束（[P2]）**：`dc()` 未访问动作组合改用反对称均值 `0.5 * (qi - qj)` 并严格钳制至 `[-0.90, +0.90]`。
6. **500 回合上限同进度对齐（[P3]）**：删除 `rank_cmp()` 中多余的 `Π/Υ` 判据及冗余 `Π[4]` 数组，与官方裁判完全对齐。
7. **三审新增 4 项修复（`V114.1` / `#41935363`）**：
   - `[P1]` 普通过门子树复用：`kp()` 在非精确匹配（`!ex`）时从实测根 `CU` 重算所有复用深度-1 边，凡过门、计时、资源、终局或位置/速度分叉的边一律丢弃，且根部访问与价值统计严格按通过校验的有效边重算（彻底清零脏访问）。
   - `[P2]` 双护盾半终局保留：`struct N` 复用 1 字节对齐空隙新增活分支权重 `cw`，当 `H2 >= 0` 仅一边终局时不再冻结 `Z.tm = 1`，而是把活分支状态挂入 `Z.g` 继续深搜并按 `r + γ·sw·V` 精确反传。
   - `[P2]` `t=0` 最后一拍碰撞救门：`dv()` 覆盖 `t[s] == 0` 且结合 1-turn 连续碰撞扫描 `ck()`，不再误判可碰撞救门的最后一拍为硬 `-0.98`。
   - `[P2]` QRE 未知格优先级补搜：`dc()` 按访问量降序在时限（`dl - 0.6ms`）内直接 `А()` 实测补搜活跃子矩阵中的未知 `(i, j)` 格并回传 1 次真实访问，超时兜底改用保守下界 `min(qi, -qj)`；同时在 `po()` 内部 10 步循环加入 `b - 0.5ms` 时限检查。20 回合端到端实测均值 `58.17ms` / 峰值 `58.23ms`（超 `61ms` `0/19`）。

---

## 3. 提交版本清单与校验

完整机器可读清单见 [research/novazero_v114/submissions-manifest.json](research/novazero_v114/submissions-manifest.json)。

| 文件 | UTF-16 长度 | 天梯提交号 | 状态 / 成绩 |
| --- | ---: | --- | --- |
| [versions/novapod_v111_nz_g4.cpp](versions/novapod_v111_nz_g4.cpp) | `99,159` | `41933995` | 结算 `46.16`（Legend `#8`），`turn_TO=0` |
| [versions/novapod_v112_cmcgs_g5.cpp](versions/novapod_v112_cmcgs_g5.cpp) | `99,981` | — | CG VM PASS；盲测 `65.0%` vs `V20.0` |
| [versions/novapod_v113_final_i15.cpp](versions/novapod_v113_final_i15.cpp) | `99,964` | `41934603` | 结算 **`51.44`（全球 `#3 / 237,517`）** |
| [versions/novapod_v113_1_submit.cpp](versions/novapod_v113_1_submit.cpp) | `99,937` | `41934982` | 评估中（`68% / 50.44 / #3`），含一审 6 项修复 |
| [versions/novapod_v114_submit.cpp](versions/novapod_v114_submit.cpp) | **`99,913`** | **`41935363`** | **已提交天梯 + CG VM PASS**；**`Gen-6` (`l0=79_i15_p15_v47_b16`) + 全部 16 项审查修复**（20 回合均值 `58.17ms` / 峰值 `58.23ms`） |

---

## 4. 环境依赖与一键复现步骤

精确运行环境见 [research/novazero_v114/env-manifest.json](research/novazero_v114/env-manifest.json)（Windows 10 / Python `3.12.8` / PyTorch `2.6.0+cu124` / NumPy `2.5.4` / Zig `0.14.1` C++17 AVX2+FMA / GTX 1650 + 12T CPU）。

### 4.1 直接编译并烟测 `V114`（可读版或打包版）
```powershell
# 1. 编译可读源码（支持 MPR_BUDGET / MPR_BUDGET1 环境变量做本地等时盲测）
zig c++ -std=c++17 -O3 -march=native -mavx2 -mfma -mbmi2 -mpopcnt -mlzcnt `
  -fno-math-errno -fno-exceptions -fno-rtti `
  research/novazero_v114/src/novapod_v114_raw.cpp -o v114_raw.exe

# 2. 编译 <100K 提交稿（内置 950ms/62ms 硬预算）
zig c++ -std=c++17 -O3 -march=native -mavx2 -mfma -mbmi2 -mpopcnt -mlzcnt `
  -fno-math-errno -fno-exceptions -fno-rtti `
  versions/novapod_v114_submit.cpp -o v114_submit.exe
```

### 4.2 用自定义权重重新打包 `< 100,000` UTF-16 并跑 CodinGame 真机 VM 验收
```powershell
$env:ZIG_EXE = "zig"  # 或指向本机 zig.exe 绝对路径
python research/novazero_v114/scripts/pack_v114.py `
  --src research/novazero_v114/src/novapod_v114_raw.cpp `
  --weights research/novazero_v114/weights/nz_g6_nb3_5b_weights.txt `
  --out v114_repacked.cpp

# 真机 GCC 11.2.0 VM 验收（需本地 ~/.config/codingame/token；加 --submit 可直接提交）
python research/novazero_v114/scripts/verify_cg_vm.py versions/novapod_v114_submit.cpp
```

### 4.3 复现 `Gen-6`（或继续训练 `Gen-7`）自博弈与 GPU 训练
```powershell
# 1. 编译 V113 新引擎 10 线程自博弈生成器
python research/novazero_v114/scripts/build_novazero_sp_v113.py

# 2. 生成 35,000 局 V113 新引擎自博弈分片（约 60 分钟，10 线程 ~31K 局/小时）
./research/novazero_v114/novazero_sp_v113.exe `
  --weights research/novazero_v114/weights/nz_g5_nb3_5b_weights.txt `
  --out gen6_35k_v113.f16 --games 35000 --threads 10 `
  --fast-vis 256 --deep-vis 1024 --deep-prob 0.25 --cf-prob 0.06 --seed 202612089

# 3. GTX 1650 上训练 Gen-6 nb=3（约 2.5 分钟；如需 Gen-7 把 init-weights 换为 nz_g6_nb3_5b_weights.txt）
python research/novazero_v114/scripts/train_novazero.py `
  --tag nz_g6_nb3_5b `
  --shards gen4_30k_clean.f16 gen5_35k_clean.f16 gen6_35k_v113.f16 `
  --shard-weights 0.10 0.25 0.65 `
  --init-weights research/novazero_v114/weights/nz_g5_nb3_5b_weights.txt `
  --nb 3 --l0-qmax 127 --inner-qmax 15 --pol-qmax 31 `
  --epochs 14 --qat-start 9 --steps-per-ep 950 --batch-size 1024 `
  --lr-trunk 8e-5 --lr-head 2.4e-4 --z-blend 0.60 --val-weight 4.0 `
  --out-dir models_g6
```

### 4.4 本地 40 局 `holdout20` 等时盲测（使用仓库内置 `local/series.py`）
```powershell
$env:MPR_BUDGET = "26.0"
$env:MPR_BUDGET1 = "380"
python local/series.py blind_report.json v114_raw.exe <opponent.exe> `
  --maps 20 --jobs 4 --active-turns 4 --referee <referee.exe>
```

## 5. V114.1 修正版

[提交源码](versions/novapod_v114_1_fix_submit.cpp) 对应 CodinGame 41936156，共 99,968 个 UTF‑16 代码单元。双护盾下复用子树时重算首拍收益，QRE 探针只更新当前求解的矩阵。服务器保存的源码摘要和本地结果见[提交回执](research/novazero_v114/results/v114_1_fix_ladder_receipt.json)。

本地 24 张赛道换位首测 48 局，原版与修正版分别有 4 次和 0 次过点超时。补齐程序超时截断的 5 个席位后，修正版场内战绩为 26 胜 22 负。

以下命令从可读源码打包，并从归档的 41935363 提交稿提取同一份量化权重。输出可按回执中的 SHA‑256 校验。

```powershell
python research/novazero_v114/scripts/pack_v114_1_fix.py --out v114_1_fix_repacked.cpp
```

## 6. V114.1 量化 MPC 版

CodinGame 41937184、41937187 保存的源码都与本节归档的提交文件一致。首回合预算为 800 ms，后续每回合 60 ms，总计 99,977 个 UTF-16 代码单元。两次天梯评测都观察到了首回合程序超时，回执记录了已核对的场次。 [提交源码](versions/novapod_v114_mpc_quantized_800_60.cpp) [提交回执](research/novazero_v114/results/v114_mpc_quantized_800_60_ladder_receipt.json)

从仓库根目录使用 Python 3.12 重新打包。脚本从 V114.1 修正版归档读取量化权重，在 V114 可读源码上加入 MPC 根节点候选。生成文件的 SHA-256 应与回执一致。

```powershell
python research/novazero_v114/scripts/pack_mpc_quantized.py v114_mpc_quantized_800_60.cpp
Get-FileHash v114_mpc_quantized_800_60.cpp -Algorithm SHA256
```

使用支持 AVX2、FMA 和 BMI2 的 x86-64 机器编译，并用固定开局检查是否输出两条赛车指令。

```bash
g++ -std=gnu++17 -O2 -static -mavx2 -mfma -mbmi2 -finput-charset=UTF-8 \
  versions/novapod_v114_mpc_quantized_800_60.cpp -o v114_mpc
./v114_mpc <<'EOF'
3
4
3000 3000
13000 3000
13000 7000
3000 7000
3000 3000 0 0 -1 1
3000 3800 0 0 -1 1
3000 2200 0 0 -1 1
3000 4600 0 0 -1 1
EOF
```

## 7. V114.1 完整权重 MPC 压缩版

这一版保留完整 Gen-6 权重并做无损压缩。整包为 102,733 个 UTF-16 代码单元，比 CodinGame 的 100,000 上限多 2,733。使用上一节的编译参数和固定开局重新验证，程序正常输出两条赛车指令。 [打包源码](versions/novapod_v114_mpc_full_context_stream_pruned.cpp) [文件校验值](research/novazero_v114/submissions-manifest.json)


## 8. V115b（`Gen-7b` + `V114.1-fix` + 原版 `rw()`，`#41942642`）

- **提交稿**：[versions/novapod_v115b_g7b_submit.cpp](versions/novapod_v115b_g7b_submit.cpp)（**`99,801 / 100,000` UTF-16**，SHA-256 `35583730faef5a6998d63607e33ab3ea055c41f8d5da8328c70b979d19031f5f`，天梯提交号 **`#41942642`**，`800ms / 60ms` 零超时预算）
- **`Gen-7` 自博弈升级**：使用 `novazero_sp_v114.exe`（升级为完整 500 回合官方上限 + `min(t)<=55` 僵持局 50% 深度搜索与 45% 采样）+ `Gen-6 nb=3` 权重生成 `gen7_40k_v114.f16`（`40,000` 局 / `4,566,551` 样本 / `72.86 亿` 次推理，`low_t` 占比从 `8.42%` 提升至 `20.42%`，`z_mean=-0.0042`、`NaN=0`）。
- **`Gen-7b` 训练配方**：`50% Gen-7 + 35% Gen-6 + 15% Gen-5`（`low_timer_weight=1.0`，避免过采样+加权双重偏移），最终验证集 `nz_vz=0.7003`、`lt_vz=0.5736`、`u49=2.0177`；从全精度 `.pt` 直接导出 `l0=71_i15_p15_v47_b16`（`mse_z=0.72894` 优于 71K 基线 `0.72962`）。
- **严格等时 `holdout20`（`26.1ms / 380ms`，全程 `0` 超时）**：
  - vs `#41941539`（`51.71` Legend `#3`）：**`25W - 0D - 15L (62.5%, +89 Elo)`**，CPTO `3:2`
  - vs `#41941841`（`51.27` Legend `#3`）：**`26W - 0D - 14L (65.0%, +108 Elo)`**，CPTO `2:3`
  - vs `sb_v66`（80 局累计）：**`51W - 1D - 28L (64.4%, +103 Elo)`**（单轮最高 `28W-1D-11L, 71.2%`）
  - vs `V114.1 (Gen-6)`（同引擎纯权重）：**`22W - 0D - 18L (55.0%, +35 Elo)`**，CPTO `2:3`
- **真机与时限验证**：本地 GCC 20 回合均值 `56.22ms` / 峰值 `56.31ms`（`0/19` 超 58ms）；CodinGame GCC 11.2.0 VM `status=done | bad=[] | scores: 0=2 1=1`。
- **线上天梯最终结算（100% 完成）**：**全球 `#2 / 237,540`（Legend `#2 / 2,459`），得分 `53.21`**，288 场对战 `221W - 65L (76.7%)`，零超时；距离全球 `#1`（`54.46`）仅差 **`1.25` 分**，领先 `#3`（`51.35`）`+1.86` 分。

## 9. 训练程序清单与 `Gen-8` / 冲全球 `#1` 完整交接

本仓库已包含从 Legend `#2 (53.21)` 继续迭代 **`Gen-8` 及更高代际** 所需的全部源码、权重与脚本（零硬编码本地路径，零凭证/敏感信息）。

### 9.1 训练与自博弈程序清单

| 路径 | 用途 |
|---|---|
| [research/novazero_v114/src/novazero_sp_v114.cpp](research/novazero_v114/src/novazero_sp_v114.cpp) | **核心自博弈引擎（独立 C++17）**：10 线程 L2 常驻 AVX2，完整 500 回合官方上限 + `min(t)<=55` 僵持局 50% 深度搜索/45% 采样增强，直接 `g++ -O3 -march=native -mavx2 -mfma -mbmi2 -pthread` 编译。 |
| [research/novazero_v114/scripts/build_novazero_sp_v114.py](research/novazero_v114/scripts/build_novazero_sp_v114.py) | 从源模板自动生成并构建 `novazero_sp_v114` 的构建脚本。 |
| [research/novazero_v114/scripts/train_novazero_g7.py](research/novazero_v114/scripts/train_novazero_g7.py) | **主训练程序（PyTorch GPU）**：支持多分片加权混合（`--shards` / `--shard-weights`）、4 向零和对称增强、`--low-timer-weight` 僵持局加权与 `lt_vz` 专项监控、QAT 量化感知训练，同时导出全精度 `.pt` + 18 位 `.txt` + `metrics.json`。 |
| [research/novazero_v114/scripts/train_novazero.py](research/novazero_v114/scripts/train_novazero.py) | `NetV5` 网络定义、`encode_v5 / decode_v5` 编解码与量化工具库（被 `train_novazero_g7.py` 与 `pack_v115b_quantize.py` 复用）。 |
| [research/novazero_v114/scripts/pack_v115b_quantize.py](research/novazero_v114/scripts/pack_v115b_quantize.py) | **全精度 `.pt` -> `<100K` UTF-16 网格量化打包器**：在验证分片尾部评测 `l0 / val1 / pol` 组合，自动挑选最低 `mse_z` 且 `<= 99,980` UTF-16 的权重注入 `V114.1-fix + 原版 rw()`（`800ms / 60ms`）。 |
| [research/novazero_v114/scripts/run_gen8_pipeline.py](research/novazero_v114/scripts/run_gen8_pipeline.py) | **一键端到端飞轮脚本**：自动串联 `编译自博弈引擎 -> 生成 Gen-8 数据 -> 分片审计 -> GPU 训练 -> 网格量化打包 -> 本地 GCC 20 回合时限校验 -> 可选 CG VM 真机校验/提交`。 |
| [research/novazero_v114/scripts/verify_cg_vm.py](research/novazero_v114/scripts/verify_cg_vm.py) | CodinGame 真机 GCC 11.2.0 VM 校验与可选 `--submit`（从 `~/.config/codingame/token` 读取凭据，不落盘、不打印凭据与昵称）。 |

### 9.2 当前最强权重资产（`Gen-7b`，Legend `#2 / 53.21`）

| 文件 | 大小 / 规格 | 使用场景 |
|---|---|---|
| [weights/nz_g7b_clean_nb3.pt](research/novazero_v114/weights/nz_g7b_clean_nb3.pt) | 全精度 `float32` PyTorch 权重（895 KB） | 重新微调、蒸馏或无损重导不同量化档位。 |
| [weights/nz_g7b_clean_nb3_weights.txt](research/novazero_v114/weights/nz_g7b_clean_nb3_weights.txt) | 18 位浮点元参数 + `l0=127, inner=15, pol=31, val1=127`（`71,008` UTF-16） | **用于 `Gen-8` 自博弈生成与训练热启动**（不受 100K 源码长度限制，策略精度更高）。 |
| [weights/nz_g7b_l0=71_i15_p15_v47_b16_weights.txt](research/novazero_v114/weights/nz_g7b_l0=71_i15_p15_v47_b16_weights.txt) | 16 位浮点元参数 + `l0=71, inner=15, pol=15, val1=47`（`66,747` UTF-16） | 已嵌入线上 `#41942642`（`99,801` UTF-16）；全部 6 层残差块与 18 位版一致保持 `qmax=15`，价值头 `mse_z=0.72894` 略优于 71K 基线 `0.72962`。 |

### 9.3 一键续跑 `Gen-8` 命令

若本地已有 `gen6_35k_v113.f16` 与 `gen7_40k_v114.f16`（或在单分片模式下仅用新生成的 `Gen-8` 分片），在仓库根目录直接运行：

```bash
# 方式 A：端到端一键完成 Gen-8（推荐配方：55% Gen-8 + 35% Gen-7 + 10% Gen-6，纯新引擎闭环）
python research/novazero_v114/scripts/run_gen8_pipeline.py \
  --work-dir ./novazero_work \
  --prev-shards ./novazero_work/gen6_35k_v113.f16 ./novazero_work/gen7_40k_v114.f16 \
  --prev-weights 0.10 0.35 --new-weight 0.55 \
  --games 45000 --threads 10 --deep-vis 1280 \
  --verify

# 若本地没有旧分片，可先不传 --prev-shards，仅用 45K~60K 纯 Gen-8 数据训练：
python research/novazero_v114/scripts/run_gen8_pipeline.py \
  --work-dir ./novazero_work \
  --games 45000 --threads 10 --deep-vis 1280 \
  --verify
```

确认通过真机校验后，将 `--verify` 改为 `--submit` 或单独执行 `python research/novazero_v114/scripts/verify_cg_vm.py ./novazero_work/novapod_v116_g8_submit.cpp --submit` 即可提交天梯。

### 9.4 关键工程经验与避坑记录（接手必读）

1. **避免僵持局双重加权**：`novazero_sp_v114` 已经把 `min(t) <= 55` 的僵持局采样占比从 `8.42%` 拉升到 `20.42%`（约 `2.5x`）。训练时保持 **`--low-timer-weight 1.0`**（如 `Gen-7b`）；若再叠加 `low_timer_weight=1.65`（合计 `4.1x`），会让普通竞速局面退化（对 `sb_v66` 胜率从 `71.2%` 掉至 `52.5%`）。
2. **本地盲测必须等墙钟时间**：线上 `V114.1/V115b` 内部对 `MPR_BUDGET` 预留了 `4.0ms` 安全余量；本地做 `26ms` 盲测若直接传 `MPR_BUDGET=26`，我方实际只跑 `22.15ms`（比对手少 ~27% 迭代数）。本地公平对比必须给双方对齐真实墙钟耗时（例如对方 `26.1ms` 时我方给 `MPR_BUDGET=30`）。
3. **搜索骨架结论**：`V114.1-fix`（`#41936156` 根复用双盾重算 + 非破坏性 QRE 探针）+ **原版 `rw()`** + `800ms / 60ms` 明显强于 4 步贪心 rollout `wide6 / fair_widen`（盲测对 `#41941539 (51.71)` 胜率 `62.5%`，对 `#41941841 (51.27)` 胜率 `65.0%`，线上从 `#3 (51.71)` 跃升至 **`#2 (53.21)`**）。
4. **冲刺全球 `#1`（缩小最后 `1.25` 分差距）的三条最高杠杆路线**：
   - **继续纯新引擎飞轮（`Gen-8 -> Gen-9`）**：使用 `#2 (53.21)` 的 18 位 `Gen-7b` + `deep_vis=1280` 跑 `45K~60K` 局，完全剔除旧引擎 `G4/G5` 数据（`55% G8 + 35% G7 + 10% G6`）。
   - **针对性复盘 `#1` 对局**：通过 CodinGame API 拉取 `#41942642` 对 `#1` 的真实败局回放，定位差距集中在开局首回合、挡人/切弯还是残局超时，再决定是补特征/改采样分布还是微调搜索。
   - **训练后直接由全精度 `.pt` 重导量化**：始终使用 `pack_v115b_quantize.py --pt ...` 避免从 18 位 `.txt` 二次量化带来的额外误差。

## 10. Gen-8 试训提交

CodinGame 41945268 使用 2,048 局自博弈续训得到的 Gen-8 权重。包体为 99,978 个 UTF-16 代码单元，首回合预算 800 ms，后续回合 60 ms。留出图换边对战中，对 V115b 为 22 胜 18 负，对 v69 为 18 胜 22 负。两轮均无程序发令超时。 [提交源码](versions/novapod_v116_g8_trial.cpp) [提交回执](research/novazero_v114/results/v116_g8_trial_ladder_receipt.json)

复现记录保存了生成种子、样本统计、训练参数和权重摘要。自博弈用的网络和物理头文件来自 v105_sym98_v2.cpp 中权重声明前的实现，头文件末尾解除 inline 宏。FP16 转换用加法把尾数舍入的进位累加到指数。独立价值验证数据由 256 局自博弈生成。 [复现记录](research/novazero_v114/results/v116_g8_trial_training.json) [全精度检查点](research/novazero_v114/weights/nz_g8_trial.pt)

在支持 AVX2、FMA 和 BMI2 的 x86-64 环境，从仓库根目录编译归档源码。

~~~bash
g++ -std=gnu++17 -O3 -mavx2 -mfma -mbmi2 -finput-charset=UTF-8 versions/novapod_v116_g8_trial.cpp -o novapod_gen8
~~~

## 11. V115b 重新提交

CodinGame 41945472 使用原提交 41942642 在服务器存档的 C++ 源码。归档保留服务器的 LF 换行，代码规模为 99,801 个 UTF-16 单元。 [提交源码](versions/novapod_v115b_resubmit_41945472.cpp) [提交回执](research/novazero_v114/results/v115b_resubmit_41945472_ladder_receipt.json)

## 12. V115b 首回合容量修复

CodinGame 41945662 使用原版 Gen-7b 权重，首回合预算 800 ms，后续回合 60 ms。候选用 AVX2 筛选联合动作，扩大了节点池和联合动作索引表，并将赛道坐标设为共享数据。服务器存档与归档源码逐字节一致，共 99,972 个 UTF-16 代码单元。 [提交源码](versions/novapod_v115b_simd_opening_submit.cpp) [提交回执](research/novazero_v114/results/v115b_simd_opening_ladder_receipt.json)

同一批 20 张地图换边共测试 40 个开局。首拍中位耗时由 412.9 ms 提升到 792.1 ms，搜索迭代中位数由 71,761 提升到 139,465。索引容量提前停搜从 40 次降到 0 次。固定 1,536 次迭代的子树复用回放覆盖 2,287 回合，出招一致。对 v69 的 8 局换边测试为 3 胜 5 负，程序发令零超时。 [本地验证与复现记录](research/novazero_v114/results/v115b_simd_opening_validation.json)

## 13. V115b 编译兼容修复

CodinGame 41945662 的 12 局抽查均在编译时遇到 AVX2 宏实参错误，天梯将结果显示为超时。修正版显式保留 intrinsic 调用的括号，并强制内联向量取最大值的辅助函数。Gen-7b 权重和 800/60 ms 搜索预算沿用首回合容量修复版。 [修复源码](versions/novapod_v115b_simd_opening_gcc_submit.cpp)

CodinGame 41945757 的服务器源码与本地修正版逐字节一致，包体为 99,977 个 UTF-16 代码单元。本地使用实际 AVX2 头文件验证默认与优化编译路径，默认编译产物通过六个开局的 72 回合发令检查。线上抽查 9 局，其中 7 局正常发令，2 局报编译耗时中断。 [提交回执](research/novazero_v114/results/v115b_simd_opening_gcc_ladder_receipt.json) [验证记录与复现命令](research/novazero_v114/results/v115b_simd_opening_gcc_validation.json)

## 14. V115b 精简头文件 O3

CodinGame 41945828 使用 O3，改为按需包含标准头文件，并删除根部加宽中计算后无人读取的动作映射。归档源码为 99,921 个 UTF-16 代码单元。默认 GCC 编译产物通过六个开局共 72 回合的发令检查。线上首批抽查 6 局均正常发令，编译错误和程序超时各 0 局。 [提交源码](versions/novapod_v115b_lean_o3_submit.cpp) [提交回执](research/novazero_v114/results/v115b_lean_o3_ladder_receipt.json)

同预算的本地回放对照中，原 O3、O2 和精简头文件 O3 的常规回合迭代中位数分别为 11,185、10,128 和 10,994。 [编译与回放记录](research/novazero_v114/results/v115b_lean_o3_validation.json)
