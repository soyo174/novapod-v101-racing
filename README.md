# NovaPod · Mad Pod Racing (V101 → V110)

**V110 合并版已提交天梯，编号 41908921。** 在两组本地开发赛道换位，对原版 V20.0 赢 23/32，对原版 V65 赢 21/32。同图的 V109 底座分别赢 24/32 和 19/32。[V110 源码](versions/novapod_v110_lattice.cpp) · [天梯回执](research/v51_spar/results/v110-ladder-receipt.json) · [阶段交接与复现](HANDOFF_V110.md)

**V108 的天梯提交 41908633 已结算，传奇榜第 6，50.10 分。** 官方对局记录共 238 局，177 胜、61 负。逐场复盘覆盖 11 位对手。[V108 源码](versions/novapod_v108_lattice.cpp) · [V108 交接与败局复盘](HANDOFF_V108.md#天梯结算与败局)

**V107 的天梯提交编号为 41902515。** 它以 V105.1 的原网络和权重为基础，把双方搜索动作统一到每队 49 个双车组合。源码、冻图战报和录像可离线核验。[V107 交接及复现](HANDOFF_V107.md) · [V107 源码](versions/novapod_v107_lattice.cpp)

**历史基线 V105.1 动态时间版 41888853** 在当时的 Legend 结算排名第 6，49.27 分。[基线交接](HANDOFF_41888853.md) · [V105.1 动态时间版](experiments/novapod_v105_1_time_candidate.cpp)

V105.1 的前一份提交 41887535 修复了过点救援分支的联合动作解码和栈越界、限时扩宽时的评分混排，以及同队两车的护盾候选被覆盖的情况。[V105.1 源码](versions/novapod_v105_1.cpp)

- **完整复现与接手指南**：[HANDOFF_V105.md](HANDOFF_V105.md)（含一键重建、双机制评测、自对弈训练打包闭环、避坑清单与下一步路线）
- **V104 / V105 实验档案**：[V104_EXPERIMENTS.md](V104_EXPERIMENTS.md) · [V105_EXPERIMENTS.md](V105_EXPERIMENTS.md) · [V105.1 源码与负局审计](research/v105_challenge/joint_audit.md)
- **可复现研发流水线**：`research/v105_pipeline/`（含可读源码 `v105_sym98_v2.cpp`、权重串、NetV5 编解码器、PyTorch QAT 训练器、自对弈生成器、`<100k` 打包器与双机制评测脚本）

### V105 快速复现命令
~~~sh
# 1) 从 V105.0 (41886440) 逐字节重建 V105.1
python research/v105_challenge/build_candidate.py --bp4-shield bin/rebuilt_v105_1.cpp

# 2) 运行 4 类 (8 组) bp4_j49 护盾覆盖前后对照单测 + C++17 O3/AVX2 编译与权重核对
python research/v105_pipeline/verify_bp4_shield.py
~~~

---

## 历史基线：NovaPod V101 · Mad Pod Racing

**正式候选 V101 对原版 V100 取得 38/50 场实战胜，胜率 76%。** 它在 25 张地图上交换起点，内侧 21/25 胜，外侧 17/25 胜。余下的 12 场包括 10 场实战负、1 场仅 V100 程序超时和 1 场双方程序超时。CodinGame Legend 已接收该版本，提交编号为 **41876343**。平台读回的源码与定版文件逐字节相同。[完整 C++ 源码](versions/novapod_submit_v101_candidate.cpp) · [定版记录](research/v90_challenge/resident_results/release.json) · [线上回执](research/v90_challenge/resident_results/codingame_submission.json)

V101 把原版 V100 的量化网络和原生 8 位推理接入候选的四车搜索。先估计对手两车的联合动作，再搜索我方两车的应对。手调把价值输出层的 32 个系数、偏置和预计到达时间差的直接系数乘以 1.25。文件自带模型、`O3`、`AVX2` 和 `FMA` 编译指令，可直接在 CodinGame 选择 C++ 提交。源码长度为 99,951 个 UTF-16 单元。

## 同图对照

| 候选，均使用同一套联合搜索 | 对 V100 实战胜 | 内侧 / 外侧胜场 | 旧方式 22 场 | 内存方式 28 场 |
| --- | ---: | ---: | ---: | ---: |
| V100 原生推理，价值层 ×1.25，即 V101 | **38/50** | 21 / 17 | 17 | 21 |
| V90 权重及推理 | 37/50 | 21 / 16 | 16 | 21 |
| V100 权重及原生推理 | 34/50 | 19 / 15 | 16 | 18 |
| 直接把 V100 权重装入 V90 推理 | 30/50 | 17 / 13 | 16 | 14 |

全部 200 场采用同一批 25 张图。四版都先完成 11 张图的双起点比赛，再切换常驻内存裁判跑剩余 14 张。每一张图的八场都使用同一种运行方式。手调比未手调原生版净多 4 胜，逐起点比较为得到 12 个原先没赢的起点、丢掉 8 个原先赢的起点。与 V90 权重版比较为得到 8 个、丢掉 7 个。这个面板上的第一名领先一场。[两两对照](research/v90_challenge/resident_results/comparison.json) · [赛程和程序身份](research/v90_challenge/resident_results/study.json)

## 获取与复现

~~~sh
git clone https://github.com/soyo174/novapod-v101-racing.git
cd novapod-v101-racing
~~~

历史工具链为 Windows x86-64、Python 3.12.8、GCC 15.2.0 和 Go 1.27.4。将 `python`、`g++`、`go` 放到 PATH，也可用 `CXX`、`GO` 指定编译器。赛车需要支持 AVX2 和 FMA 的 x86-64 CPU。只有重算权重校准需要 NumPy。以下入口均在仓库根目录运行。

| 想完成的工作 | 命令 |
| --- | --- |
| 从仓库内的两份原始源码重新生成 V101、比较源码哈希并编译 | `python reproduce.py rebuild` |
| 用原 Go 裁判重放四版正式成绩 | `python reproduce.py replay` |
| 连同早期的 V90、V100 和直接移植预试一起重放 | `python reproduce.py replay --history` |
| 用归档的 13,606 个双视角样本重新计算校准损失 | `python -m pip install -r requirements-calibration.txt` 后运行 `python reproduce.py calibration` |
| 在 Windows 上开一场双起点内存对战 | `python reproduce.py resident --arm gain125 --seed 856007198` |
| 将自己的完整候选送进双起点对局 | `python reproduce.py race --candidate my_bot.cpp --seed 856007198` |

新比赛输出写入 `bin/v90challenge/fresh/` 下独立目录。把 `--seed` 换成 `--panel` 可运行原 50 个起点。原始对战使用墙钟截止，重新实战时每回合搜索次数会随机器负载变化。重放固定指令可以核对胜负、回合数、结束原因和四车过点数。已完成的四版比赛有 192 个正常裁判终局，共 57,939 回合；其中 106 个内存终局还与原裁判核对了双方逐回合共 62,032 份公开观测。[逐回合核验记录](research/v90_challenge/resident_results/competition_parity.json)

## 数据和开发入口

继续开发可从三份独立的完整研究源码入手。它们分别修改第三种对手应对的搜索名额、到时后的候选保留方式和价值头的预计到达时间差系数。正式提交源码固定在 `v101` 标签。[后续工作交接及三个研究版](HANDOFF.md)

- `baselines/` 放有原始 V90、V100。`versions/` 放有四个参赛车手和正式提交的 V101。V101 的 SHA-256 为 `f27f8844ec45151a39d52077741bd89a1764323b052072d2e26647439ba6bc6a`。
- `research/v90_challenge/resident_results/` 包含逐局成绩、双方起点、最终过点数、时间记录、裁判审计和四个完整录像归档。每个录像包含实际执行的四车指令。[手调版 50 场记录](research/v90_challenge/resident_results/gain125/matches.json) · [手调版录像](research/v90_challenge/resident_results/gain125/replays.zip)
- `data/development_replays.zip` 保留开发阶段的本地指令录像。`data/previous_runner_replays.zip` 保留切换裁判时已有的录像。`data/calibration/` 包含按种子划分的标签、世界状态、特征和探针原始输出。40 张开发图与正式比赛的 25 张图种子互不重叠。[校准标签](data/calibration/labels.json) · [权重及推理核验](research/v90_challenge/weight_integrity.json)
- 原 V90 权重候选曾在较大面板对原版 V90 取得 144/161 胜，按当时决定提前结束。该成绩属于旧候选。[V90 比赛记录](research/v90_challenge/guarded_v90/score.json)
- 内存裁判与两套真实 C++ 搜索常驻同一进程，每回合并行决策。两张开发图测得旧方式 109.02 毫秒/回合、内存方式 58.76 毫秒/回合，约快 1.86 倍。[测速记录](research/v90_challenge/resident_results/benchmark.json)

修改搜索时从可读的生成器入手。`response_search.py` 设置对手动作的预测与采样，`matrix_search.py` 和 `reply_matrix.inc` 构建根节点的应对动作，`augmented_matrix.py` 与 `extra_pairs.inc` 添加双车候选，`transplant.py` 处理权重。`local/referee/` 保留裁判源码及其上游许可。[搜索入口](research/v90_challenge/response_search.py) · [权重入口](research/v90_challenge/transplant.py) · [裁判许可](local/referee/LICENSE)
