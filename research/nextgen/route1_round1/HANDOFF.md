# NovaPod 路线 1 首轮交接

2026-12-04。两套 NetV5 都使用同一批自博弈数据训练，并分别接入原版 V110 的 `NN_WEIGHTS[]`。对战候选复用 V110 的搜索、赛程评分、动态时间预算与动作输出。

## 权重和数据

| 目录 | 热启动网络 | 留存文件 | 最佳轮次 |
|---|---|---|---:|
| `v110/` | 原版 V110 的 98 路策略网络 | `best.pt`、`weights.txt`、`metrics.json` | 11 |
| `v65-expanded/` | `sb_v65` 的 65 路策略网络，初始化时扩为 98 路 | `best.pt`、`weights.txt`、`metrics.json` | 11 |

全部样本共 **10,029 局**，含本地 7,200 局和 Colab 2,829 局。四个 `route1-games-*-of-04.zip` 各自可解压，文件的大小、局数和 SHA-256 列在 Release 附件 `route1-data-manifest.json`。每局 `.npz` 含根节点样本、极端价值锚点及赛道、终局等元数据。

首轮使用 [dataset.json](dataset.json) 中冻结的 **6,000 局**。其中 5,599 局训练、401 局验证，共 3,346,469 条根节点样本和 991,782 条价值锚点。其余样本在训练启动后继续入库。通过清单恢复同一批文件，可保留原样本和按局切分。

第一轮采样计划的随机种子为 `2026120401`，排除 `base25`、`holdout20` 的评测种子及重复坐标赛道。浅搜场次的首拍和后续访问上限分别为 16,000 和 1,400，深搜场次分别为 28,000 和 4,800。前六拍把随机分布混入动作先验，浅搜和深搜的混合系数分别为 `.10` 和 `.06`。树内极端价值锚点取深度 1–4。

## 复现训练

在仓库根目录解压四个数据包。它们会写入 `bin/nextgen/route1/games/`。训练环境为 Windows x64、Python 3.12.8、NumPy 2.5.4、PyTorch 2.6.0+cu124 和 GTX 1650。把 `$v65` 设为本地 `sb_v65.cpp` 的路径。原始文件的 SHA-256 为 `d0a9e8150679e0a7a857ecbe5cbf0fcd6cd09e7145d7c27fbdc34a421ca6ccc1`。使用两份成品权重时可直接取用本目录的 `weights.txt`。

```powershell
$round = 'research/nextgen/route1_round1'
$v65 = 'path/to/sb_v65.cpp'
$data = 'bin/nextgen/route1'
python -X utf8 "$round/restore_snapshot.py" --dataset "$round/dataset.json" --games "$data/games" --out "$data/frozen-6000"
python -X utf8 -u research/v105_pipeline/train_route1.py --games "$data/frozen-6000" --limit-games 6000 --epochs 12 --batch 1024 --blend .35 --seed 42 --init 'v110=versions/novapod_v110_12000.cpp' "v65-expanded=$v65" --out "$data/replay-training"
```

训练最后五轮开启 qmax 31 的量化感知训练，按验证得分保留检查点。两份第 11 轮权重的验证集真实胜负 MSE 分别为 0.60296 和 0.60252，热启动时为 0.60605 和 0.60521。两份都满足方案中的极端价值锚点 p99 门槛 0.12，整体价值、策略和镜像误差仍有差距。离线指标的完整轨迹见两套 `metrics.json`。

采样入口是 `research/nextgen/route1_collect.py`，本地和 Colab 的合并训练入口是 `research/nextgen/run_route1_first_round.py`。Release 的小型复现包提供这次使用的 Windows 裁判、采样 actor 和准备好的 Colab 源文件依赖。采样索引 `[0,4800)` 与 `[11200,13600)` 属于本地，`[4800,11200)` 属于云端，齐全的实收样本以四个数据包为准。

## 本地配对评测

四组各用同样的 `base25` 种子，每条赛道交换一次起跑席位，每组 50 局。Windows 裁判进程同时载入双方 DLL，四组并行，每局内两方串行决策。V110 的首拍和后续访问上限保留为 126,000 和 12,000，源码时间门槛约为 925 ms 和 69 ms。本地裁判在首拍 3,000 ms、后续 1,000 ms 触发运行超时，过点超时按比赛规则单独计数。

| 候选 | 对原版 V110 | 对 sb_v65 |
| --- | ---: | ---: |
| V110 热启动 | 31 胜 19 负（62%） | 31 胜 19 负（62%） |
| V65 热启动 | 31 胜 19 负（62%） | 29 胜 21 负（58%） |

四组共 200 局，运行超时 0 局。

用 Windows 64 位 GCC 15.2.0 复现时，先将 Release 的小型复现包解压至仓库根目录，再把下列 `$compiler` 改成实际 `g++.exe` 路径。`run_paired.py` 把自己的目录作为评测输出。以下命令用空目录重新编译和对战。

```powershell
$replay = "$data/replay-paired"
$compiler = 'path/to/g++.exe'
New-Item -ItemType Directory -Path "$replay/paired-200" | Out-Null
Copy-Item -LiteralPath "$round/v110", "$round/v65-expanded" -Destination $replay -Recurse
Copy-Item -LiteralPath "$round/paired-200/run_paired.py" -Destination "$replay/paired-200/run_paired.py"
python -X utf8 -u "$replay/paired-200/run_paired.py" --v65 $v65 --compiler $compiler
```

搜索启用实时时限，换机器或系统负载会改变少量决定前的访问数。原始对战记录保存了胜负、结束原因和种子，复现包中的逐局录像包含坐标与双方动作。

## 950/70 ms 天梯版

CodinGame 提交 **41912217** 使用 `v110/weights.txt` 中第 11 轮导出的权重。首回合预算为 950 ms，常规回合为 70 ms，最后 3 ms 预留给选招和发令。两个阶段都按时间结束搜索。首回合获得更多初始树空间，常规回合继续复用子树，搜索期间按需扩容。[提交源码](../../../versions/novapod_v110_route1_950_70.cpp) · [天梯回执和本地复放](../v110_route1_950_70_ladder.json)

本地用仓库的 GCC Windows 编译参数重放两份比赛的前 24 拍，打包后的程序全部正常发令。记录搜索量的同源构建在首回合分别完成 202,570 和 204,183 次搜索，常规回合最高 17,819 次。缩小初始树空间的独立复放触发了扩容并正常发令。打包源码占 99,993 个 UTF-16 单元，平台读回的源码与提交文件一致。

从仓库根目录重建，生成器读取同一份冻结的权重和 V110 原始源码。

```powershell
python research/nextgen/build_v110_route1_ladder.py bin/nextgen/v110-route1-raw.cpp
python research/v51_spar/command_model/pack_x86_submission.py bin/nextgen/v110-route1-raw.cpp bin/nextgen/v110-route1.cpp --compiler g++
Get-FileHash -Algorithm SHA256 bin/nextgen/v110-route1.cpp
```
