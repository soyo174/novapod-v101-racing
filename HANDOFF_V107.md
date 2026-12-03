# NovaPod V107 研究交接

**CodinGame Legend 已收到 V107，提交编号 41902515。** 该版从 V105.1 动态时间版 41888853 生成，提交文件包含 99,982 个 UTF-16 单元。平台读回的源码与定版文件的 SHA-256 相同。交接时结算仍在进行。[V107 源码](versions/novapod_v107_lattice.cpp) · [平台回执](research/v51_spar/results/v107-ladder-receipt.json) · [V105.1 基线](experiments/novapod_v105_1_time_candidate.cpp)

## 离线核验

在仓库根目录运行以下命令，用 Python 3.12 从基线重建 V107，逐字节核对提交文件、权重和录像包。这个步骤可以离线完成。

```sh
python research/v51_spar/reproduce_v107.py verify
```

Windows x86-64 上将 Go、支持 AVX2/FMA 的 GCC 和 Python 加入 PATH，再运行下面的命令。裁判读取仓库里已经记录的指令，核对 124 局的赛道、胜负、结束原因、回合、过点数与观测哈希。

```powershell
python research/v51_spar/reproduce_v107.py replay
```

## 比赛结果

| 对手 | 8 张开发图换位 | 留出赛进行到发布时 | 程序超时 |
| --- | ---: | ---: | ---: |
| V105.1 动态时间版 | 12/16 | | 0 |
| V20.0 原版 | 11/16 | 34/41 | 0 |
| V6 原版 | 13/16 | 23/35 | 0 |

两组留出赛用同一批 50 张新地图，发布时结束本地排队，表中分母是已经跑完的局数。完整换位的子集分别是对 V20.0 赢 33/40 和对 V6 赢 22/34。90% 胜率目标尚未证实。程序超时按双方分别记录，计入局数。场内长时间未过点属于裁判规则，可以产生实战胜。[V105.1 战报](research/v51_spar/results/v105-lattice-depth-cache-v1051-dev.json) · [V20.0 开发赛](research/v51_spar/results/v105-lattice-depth-cache-v20-16.json) · [V6 开发赛](research/v51_spar/results/v105-lattice-depth-cache-v6-16.json) · [V20.0 留出赛](research/v51_spar/results/v107-v20-holdout-partial.json) · [V6 留出赛](research/v51_spar/results/v107-v6-holdout-partial.json)

### 重打比赛

下面的命令使用战报里的原种子和换位安排。对 V20.0 或 V6 时，将示例参数换成对应的原始 `.cpp`。脚本会核对对手文件哈希，使用进程内 Go 裁判和两个 C++ 策略库。输出位于 `bin/v107-reproduction/`。本地首回合限时 1,000 ms，常规回合 75 ms，搜索工作量会受机器和并发负载影响。

```powershell
python research/v51_spar/reproduce_v107.py race v1051 --jobs 3
python research/v51_spar/reproduce_v107.py race v20 --reference 'C:/path/to/V20.0.cpp' --jobs 3
python research/v51_spar/reproduce_v107.py race v6 --reference 'C:/path/to/sb_v6_exact_az_run6_g12_pt112_r16_adapt3.cpp' --jobs 3
```

将 `v20` 或 `v6` 改成 `v20-holdout` 或 `v6-holdout` 可以重打计划中的 100 局。公开归档含双方指令与对手源码指纹。

| 对手文件 | SHA-256 |
| --- | --- |
| `V20.0.cpp` | `e19a315c6d9c409c414a2727bd9d2ce6a954bda3e9f1d8fe7de9f5fa5017bbc6` |
| `sb_v6_exact_az_run6_g12_pt112_r16_adapt3.cpp` | `61c33a1d875141616eb6a2b5ce1ce10799b1d3ef821401c1e9f9d34269359641` |

## 搜索实现

- 策略头为每队提供 7×7 的两车联合动作。根节点、深层、救援和输出从同一动作域取值，根模拟使用实际输出指令的运动规则。独立审计覆盖 2,401 个根动作组合，并核对扩宽后原边及访问统计。[生成器](research/v51_spar/command_model/lattice_search.py) · [动作审计](research/v51_spar/results/v105-lattice-action-audit.json)
- 各层按网络分数和动作有效性启用一部分分支，随后根据访问量依次扩大至 12、20、32、49。深层的扩宽门槛更高，接触局面给合法护盾留出候选。结束状态直接停止搜索，根策略计算会过滤低访问动作。
- 每回合在旧根的后继中按过点、护盾等内部状态和允许的运动误差找匹配。保留匹配动作的约 65% 历史访问权重。378 个常规回合中有 252 回合实际复用子树，命中时保留节点数中位数为 633。54 ms 同预算回放中，V107 的新展开中位数为 11,739，平均展开深度 4.32。V105.1 分别为 12,220 和 4.91。[树复用与同预算测速](research/v51_spar/results/v1051-lattice-reuse-work.json)

## 数据位置

录像包有 124 局冻结候选的本地记录，以及三份历史回放的计时输入和逐回合搜索计数。`local/<panel>/<seed>-<seat>.json` 中的动作是物理席位顺序。成绩文件按 `seed` 和 `seat` 定位，`state_sha256` 核对双方每拍的公开观测。权重试验、旧版对照、V51a 的专项成绩和历史平台计算量校准另有研究索引。[录像包](data/v107_racing_replays.zip) · [档案清单](research/v51_spar/results/v107-archive.json) · [研究索引](research/v51_spar/README.md)
