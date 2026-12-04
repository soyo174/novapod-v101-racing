# V110 搜索量与赛程评分对照

实验以 CodinGame 提交 41908921 的 V110 为起点。已提交文件的 SHA-256 为 `14c46e29e58c5e44cdab42c00eb113a343ae231cedcf3d038e47d696cf746e04`。生成器从 Git 提交 `14525afb5d49f974727ec30c4f518540042dabd4` 读取未打包源码，校验 SHA-256 `ba340fe64d945426ef874d4eca04eb75c38aa163fc5b9131d77405811b114d8b`。[V110 发布交接](https://github.com/soyo174/novapod-v101-racing/blob/14525afb5d49f974727ec30c4f518540042dabd4/HANDOFF_V110.md)

原版在录像 935221899 的首拍完成 126,972 次搜索迭代。同一局接下来的 127 拍，最少 9,135 次，中位 12,634 次，最多 16,759 次。固定量实验的首拍上限均为 126,000 次，普通回合分别为 12,000、24,000、24,000 次。根动作复核按已完成迭代数安排阶段，计数包含复核阶段的搜索。前三十二拍的计数记录用于验证各组确实达到所设搜索量。

赛程评分组在正常叶节点分别给网络价值、双方剩余赛程估计差、双方领跑艇下一门预计拍数差乘以 0.25、0.08、0.025。赛程差和下一门差分别截到 ±6 和 ±8，计划内终局直接使用输赢。评分按当前局面计算，缓存里的节点在下拍复用时保持同一含义。延迟节点的双方视角修正也使用同样的评分。[评分实现](v110_pace.cpp)

## 陪练战绩

四组共用种子 1389562780 和 117796237，每张图换位。V110 官方文件额外在两张图测试，完整战绩对 V20.0 与 V65 均为 3/8。固定量实验的本地裁判等待上限为首拍 3,000 毫秒、其余回合 1,000 毫秒。40 局全部由裁判正常结束，保存的完整指令用独立裁判复放后，状态哈希、胜方、回合数和结束原因逐局一致。[逐局成绩与来源摘要](v110_spar_20261204.json)

| 同两张赛道换位 | 对 V20.0 | 对 V65 |
|---|---:|---:|
| V110 官方源码，动态预算 | 2/4 | 1/4 |
| 原评分，每拍 12,000 次 | 3/4 | 4/4 |
| 原评分，每拍 24,000 次 | 3/4 | 3/4 |
| 赛程评分，每拍 24,000 次 | 0/4 | 0/4 |

赛程评分组对 V20.0 的四局均为检查点超时，对 V65 为一局检查点超时和三局对手率先完赛。种子 117796237 的一号位那局到第 100 拍时我方两辆车均未过首门。赛程评分组在 31 个普通回合的独立计数复演中全数完成 24,000 次，中位耗时 150 毫秒。

## AllanB 败局复演

沿用 13 场、10 张赛道的晚段位置。在实际减速碰撞前两拍接管，每组从相同录像位置出发重规划 24 拍。对手发令沿用原录像，观察期内无过点记作第 25 拍。[逐窗结果与计数记录](v110_pace_windows.json)

| 固定量实验 | 己方累计过门 | AllanB 累计过门 |
|---|---:|---:|
| 原评分，12,000 次 | 21 | 9 |
| 原评分，24,000 次 | 14 | 10 |
| 赛程评分，24,000 次 | 15 | 6 |

原评分加到 24,000 次后，八个窗口过下一门更晚、五个持平，累计多用 32 拍。等量加入赛程评分后，相对 24,000 次原评分有七个窗口更早、三个更晚、三个持平，累计节省 12 拍。这批位置的局部恢复改善与整局胜负方向不同。赛程评分组同时改变网络权重与物理项，此次结果衡量两者合用。

## 固定 12,000 次拆分评分

原评分重新跑同两张赛道的换位对战。两份实验程序分别将网络叶值乘以 0.25，以及在原网络叶值上加回前次的赛程差和下一门差。只加赛程评分时，普通叶值在超出 ±0.999 时截断，使其留在终局输赢的数值范围内。各组首拍额度均为 126,000，普通回合额度为 12,000。两份实验程序在固定的 32 拍录像输入里均达到对应额度。24 局用独立裁判复放，核对了逐拍观测摘要、终局和回合数。[拆分逐局记录及过门时间](v110_value_ablation_20261204.json)

| 固定 12,000 次 | 对 V20.0 | 对 V65 | 我方过点超时 |
|---|---:|---:|---:|
| 原评分复跑 | 3/4 | 4/4 | 0/8 |
| 只降网络价值系数 | 3/4 | 1/4 | 1/8 |
| 只加赛程评分 | 1/4 | 0/4 | 4/8 |

只加赛程评分的四个超时都发生在途中。本轮原评分在这四个相同对局均完赛获胜。种子 117796237 对 V20.0 的一号位，两版都在第 11 拍过首门。只加赛程评分版第 97 拍最后一次过门，之后连续 101 拍两辆车都没有再过门。只降网络价值系数的唯一超时发生在同图二号位，这个席位在上轮原评分中也曾过点超时。三组均没有程序等待超时。

## 复现

在仓库根目录用 GCC 15.2.0 生成并编译。本地实验使用裁判与两个参赛车手同进程的对战工具。V20.0 与 V65 的原始文件摘要和裁判摘要见逐局记录。

```powershell
python research/nextgen/build_v110_pace.py bin/nextgen/v110/visits-12000.cpp --visits 12000 --opening 126000
python research/nextgen/build_v110_pace.py bin/nextgen/v110/visits-24000.cpp --visits 24000 --opening 126000
python research/nextgen/build_v110_pace.py bin/nextgen/v110/pace-24000.cpp --visits 24000 --opening 126000 --pace
python research/nextgen/build_v110_pace.py bin/nextgen/v110/network-only-12000.cpp --visits 12000 --opening 126000 --ablation network-only
python research/nextgen/build_v110_pace.py bin/nextgen/v110/pace-only-12000.cpp --visits 12000 --opening 126000 --ablation pace-only
python research/v51_spar/resident/build.py --out bin/nextgen/resident worker
python research/v51_spar/resident/build.py --out bin/nextgen/resident bot bin/nextgen/v110/pace-24000.cpp v110-pace-24000
python research/v51_spar/resident/panel.py v110-pace-24000 v20 bin/nextgen/v110/spar/v110-pace-24000-v20 --directory bin/nextgen/resident --panel rhea-eta-dec04-a --maps 2 --jobs 2 --turn-watchdog-ms 1000 --first-watchdog-ms 3000
python research/nextgen/v110_pace_windows.py (Get-Command g++).Source bin/nextgen/referee.exe bin/nextgen/live research/nextgen/rhea_late_v110.json bin/nextgen/v110_pace_windows.json
```

最后一条命令需要已有的官方 JSON 回放。以 [晚段位置表](rhea_late_v110.json) 的比赛 ID 从 CodinGame 的 `/games/{game_id}?format=json` 读取，保存成对应 ID 的文件名。

## 12,000 次天梯版

CodinGame 提交 `41909704` 使用 V110 原评分，首拍最多搜索 126,000 次，普通回合最多 12,000 次。在线采用原 V110 的首拍 925 毫秒和普通回合 69 毫秒截止线，主搜索提前 3 毫秒停下供选招和发令。真实时间先到时按已完成的搜索选招。回读源码与 [冻结的提交文件](../../versions/novapod_v110_12000.cpp) 逐字节一致。

提交文件占 99,986 个 UTF-16 单元。`pi` 复用原有两个全精度圆周率字面量，这两个字面量的 `double` 值相同。打包用 GCC 核对词元和网络权重。两份旧录像的前 24 拍在本机检查发令格式与耗时，首拍最长 926.1 毫秒，普通回合最长 67.5 毫秒。[回执、打包核验和本地用时](v110_12000_ladder.json)

从现有仓库的根目录用 Windows GCC 15.2.0 复现。如果只克隆了该研究分支，先获取 `origin/main`，使生成器能读取冻结的 V110 原始提交。

```powershell
python research/nextgen/build_v110_pace.py bin/nextgen/v110/visits-12000-ladder-raw.cpp --visits 12000 --opening 126000 --ladder
python research/v51_spar/command_model/pack_x86_submission.py bin/nextgen/v110/visits-12000-ladder-raw.cpp bin/nextgen/v110/visits-12000-ladder.cpp --compiler g++
Get-FileHash -Algorithm SHA256 bin/nextgen/v110/visits-12000-ladder.cpp
```
