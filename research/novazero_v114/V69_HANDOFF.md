# V69 陪练与 Gen7b 搜索时间实验

2026-12-08。对照源是已提交的 [18 位 Gen7b、8% MPC 版本](src/novapod_gen7b_mpc8_aligned.cpp)，CodinGame 提交编号为 `41943531`。各候选直接嵌入完整权重。对手使用[本次提供的 V69 源码](../../baselines/v69.cpp)。

## 对局

从与 Yizhi1026 的录像中取五张不同赛道的原始检查点坐标。每版每档跑十局，双方各坐一次每张图的两个座位，四场并发，裁判和两个 bot 驻留内存。快、慢两档分别让可用计算时间缩放到本机的 0.55 和 0.25。下表使用胜／平／负，最后一列是己方座位 1 的过点超时。

| 版本 | 慢档 | 快档 | 座位 1 超时，慢／快 |
|---|---|---|---|
| 原天梯版 | 3／1／6 | 4／0／6 | 1／1 |
| 物理修正、首拍扩容、固定 8% MPC | 3／0／7 | 4／0／6 | 0／2 |
| 物理修正、首拍扩容、动态 4%～8% MPC | 3／0／7 | 4／0／6 | 0／1 |
| 固定 8% 加转角计算优化 | 2／0／8 | 1／0／9 | 2／1 |

在 451 个慢档普通拍上，动态分配将 MPC 耗时中位数从 3.76 ms 降到 1.61 ms，完整轨迹从 93 条降到 31 条。比较同一拍的树迭代，增量中位数为 92 次。本轮最高总分仍是原天梯版的 7.5／20。五张地图上的本地快慢档成绩用于比较候选，天梯实机上的迭代量仍待带计数的提交实测。[逐局战报](results/gen7b18_v69_physics_budget.json) · [逐拍搜索量](results/gen7b18_v69_search_time.json) · [相同工作量的转角对照](results/gen7b18_v69_exact_angle_work.json)

## 物理与回放诊断

录像 `938922672` 的第 235 拍，旧搜索将水平方向速度算成 −152，修正后与重建的下一拍 −153 一致。24 个同时碰撞局面中，旧版在座位 1 有 16 个与独立裁判不同，修正后为零。MPC 首步缓存也和完整模拟逐次比较过。[物理回归](results/gen7b18_v69_physics_witness.json) · [缓存验证](results/gen7b18_v69_cache_equivalence.json)

[天梯回放计数版](src/novapod_gen7b_mpc8_aligned_telemetry.cpp)保留原天梯搜索。第一艘艇输出中的 `i8796f2910p387t560` 表示当拍完成 8,796 次树迭代，其中第一阶段 2,910 次，完整评估 387 条 MPC 轨迹，距离本拍开始到写出第一行经过 56.0 ms。此次实验只在本地运行诊断版。[计数校验](results/gen7b18_replay_telemetry.json)

## 原始记录

[实验数据包](data/v69_evidence.zip) 包含两档各 40 场的逐局日志及完整四艇指令、逐拍计数原表，以及供复现实验的 14 场天梯录像输入。目录 `official/` 保留回放用到的地图、参赛方、裁判分数和逐拍输出。数据包共 1,234,355 字节，SHA-256 为 `70e9cd4227bba789a9f9233b3ca4f5c4a2b643ab4d6be2e2dae6dc57776a24b2`。V69 源码的 SHA-256 为 `2618e54be8af8e7415e7ec28176dbeafaa7bc8c0e49035a2db3c0780ea1d28e5`。

## 在新克隆上复现

以下命令从仓库根目录运行。原实验用了 Windows x64、Python 3.12.8、Go 1.27.4 和 MinGW-w64 GCC 15.2.0。Python 脚本只用标准库。让 `go` 和 `g++` 进入 PATH，也可以用环境变量 `MPR_GO` 和 `MPR_CXX` 指定可执行文件绝对路径。运行赛车需要支持 AVX2、FMA 和 BMI2 的 CPU。

**复核已经打完的 80 局**只需要 Python 和 Go。下列命令从包内读取四艇指令，用仓库裁判重放，再逐场核对胜负、结束原因和记录。预期每档各通过 40 场。

```powershell
$lab = 'research/novazero_v114/scripts/continuous_gate_ab'
python "$lab/v69_panel.py" verify-archive
```

**重新打同样的 80 局**用到四个并发的 Windows 内存裁判。以下标签依次对应原天梯版、修正版、动态 MPC 版、转角版。每一组会在五张图上交换座位。计时搜索受机器速度和系统调度影响，新对局的路线和胜率可能变化。

```powershell
foreach ($tier in 'slow_proxy','fast_proxy') {
    python "$lab/v69_panel.py" build $tier ladder revised paced angle v69
    python "$lab/v69_panel.py" play $tier ladder revised paced angle
}
python "$lab/v69_panel.py" report
```

工作文件默认放在仓库的 `bin/gen7b_mpc_packing/continuous_gate_ab`。同一目录下重复执行会续跑已有局；要重开一批，可将 `MPR_WORK` 设到一个新的空目录。仓库自带的 V69 为默认陪练；`MPR_V69` 可以指向同一哈希的另一份副本。

**重新打包与测量**可以分别运行下面的命令。三条 `release` 从 `41943531` 源码重建三个候选；单独的计数脚本重建原策略诊断版并逐拍核对输出。

```powershell
python "$lab/physics_budget.py" release
python "$lab/physics_budget.py" release --paced
python "$lab/physics_budget.py" release --angle
python "$lab/ladder_counters.py"
```

下列命令从包内的历史天梯指令重建观测，并生成各自的本机报告。普通拍量测使用 Yizhi1026 的两场换边录像，合计 451 个普通回合。物理回归另含 24 组同时碰撞的定向测试。

```powershell
python "$lab/clock_audit.py" --build
python "$lab/clock_audit.py" --edges
python "$lab/physics_budget.py" timed
python "$lab/physics_budget.py" timed --paced
python "$lab/budget_measure.py"
python "$lab/physics_witness.py"
python "$lab/physics_witness.py" --cache
python "$lab/angle_work.py" --build
python "$lab/angle_work.py"
```
