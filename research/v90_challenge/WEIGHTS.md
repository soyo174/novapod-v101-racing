# V100 权重移植与单参数手调

本次比较使用原版 `novapod_submit_v100_c055_safe.cpp` 作为固定对手。所有候选沿用已经验证过的双车应对搜索、原动作空间及扩展动作、四车模拟和时间预算。旧版与 V100 的初次对照为 34 胜 16 负。[上一次 50 场记录](v100_first50/audit.json)

## 只换权重会发生什么

V100 的 157,960 字节量化模型已无损提取，SHA-256 为 `78ecccf11748ba5f0f264293ea02d445ae001edf3d4ee02bf6ac2ab9ab119254`。1,410 个浮点参数及 4,480 个量化缩放系数均为有限值，6 位、7 位编码均在各自合法范围。直接换权重的版本与旧候选在去掉模型字面量及长度后，源码的 SHA-256 完全相同。[直接换权重的 C++ 源码](../../versions/novapod_joint_response_v100_weights.cpp)

V90 将运行时矩阵权重、激活量化到有符号 16 位整数，使用的量化范围分别为 ±4095 和 ±2047。V100 使用有符号 8 位行权重及带偏移的 8 位激活。两份实现可读同一份序列化参数，得到的前向输出会有差异。在 13,606 个相同的 208 维输入上，单车首选动作有 2,521/54,424 个不同，占 4.63%。价值输出绝对差的平均数为 0.01081，最大值为 0.25570。两份原版在同一场面上构造的输入特征最大绝对差为 2.39×10⁻⁷。[网络检查](weight_diagnostics.json)

移植 V100 原生 8 位推理后，在相同输入上的全部 448,998 个输出与原版 V100 逐位相同。赛车继续使用候选自己的观察编码和双车搜索。这个变化也可能影响单位时间内的搜索量。[原生推理版 C++ 源码](../../versions/novapod_joint_response_v100_native.cpp) · [一致性证据](weight_integrity.json)

## 手调选择

使用原来的 40 张开发图中有完整回放的 78 场比赛，按种子分成两组。20 张图上的 40 场用来选倍率，另 20 张图上的 38 场检查选择结果。每三回合提取一次局面，使用两队视角，按整场等权比较预测与真实胜负。只尝试 0.75、0.90、1.00、1.10、1.25 五个倍率。这 40 张开发图与对战 V100 的 25 张图没有种子重叠。

选择集上最优的倍率为 1.25。将价值头最后 32 个投影权重、1 个偏置和 1 个进度直连权重同时乘 1.25，共改动 34 个浮点参数。留出开发局的对数损失从 0.41025 降到 0.38477。全部策略分数逐位一致，调后的价值输出与 `tanh(1.25 × atanh(原价值))` 的最大绝对差为 1.37×10⁻⁷。是否有助于赢比赛由单独的完整对局度量。[手调版 C++ 源码](../../versions/novapod_joint_response_v100_gain125.cpp) · [移植与改动位置](transplant.py)

## 对局设计

直接换权重的初次 50 场包含 22 场实战胜、15 场实战负、7 场候选首回合程序超时及 6 场对手首回合程序超时。实战胜占全部场次 44%，占正常结算场次 59.5%。这一批结果单独保留。[初次对局记录](weights_direct50/audit.json)

正式对照使用原来的 25 张图、每图两个起点，四个版本的对手均为用户提供的原版 V100。切换对战方式时，四版在前 11 张图的两个起点均已打完，每版保留这 22 场。后 14 张图的 28 场全部使用内存裁判。切换时，第 12 张图的首个起点已有三版完成旧方式对局，这三场单独保留在旧记录，四版在这张图都用新方式从头运行。这样，同一张图的八场对局共用一种执行方式。两种方式都允许同时进行两场比赛，首回合时限为 1,000 毫秒，后续每回合 75 毫秒。每版的分母均包含全部 50 场，程序判负与赛内过门倒计时分别记录。[正式赛程及两种方式的场次](resident_results/study.json) · [切换前的原始记录](weight_study_results)

## 内存对战与结果复核

同一个常驻进程加载原 Go 裁判和两支 C++ 赛车。每回合裁判冻结四辆车的公开状态，两队同时在各自的搜索树上决策，裁判收齐指令后推进物理。模型在进程内复用，每场开始重新建立赛道、观察状态和搜索树。两队的原始搜索预算和决策代码来自各自的参赛源码。程序计时覆盖本回合的策略调用，模型解码在开赛前完成。[内存裁判](resident/host_windows.go) · [赛车入口](resident/bot.in.cpp)

50 场旧录像共 15,717 回合，两个位置的全部 31,434 份四车观测及终局数据均与原裁判吻合。在测试专用的确定性时钟下，五个赛车程序的独立可执行文件与其内存入口在两个起点输出了相同的 1,280 条单车指令。正式比赛使用实时时钟。[物理与观测核对](resident_results/referee_parity.json) · [策略入口核对](resident_results/bots_parity.json)

两个开发图起点各自用两种方式进行完整实战，平均回合耗时从 109.02 毫秒降至 58.76 毫秒，速度为原来的 1.86 倍。旧方式共执行 623 回合，内存方式共执行 336 回合。搜索依赖墙钟，实际走法及一局的回合数会变化，因此按完成回合数计算耗时。[完整测速记录](resident_results/benchmark.json)

正式候选先按对原版 V100 的实战胜场排序，程序故障送分不计入实战胜场。平分时依次比较自身程序故障数及较弱起点的胜场。两项仍相同时，依次采用原 V90 权重候选、V100 原生推理、直接移植权重、手调版的固定顺序。最终文件沿用获选赛手的完整源文件，并用 135 回合的已知回放输入重新编译验证。[定版程序](resident/release.py)

在 Windows PowerShell 中，从工作树根目录运行下列命令可启动手调候选与原版 V100 的一场内存对战。一个工作进程可以从标准输入连续接收多行比赛请求，每行对应整场。

~~~powershell
@{Seed=856007198; Bots=@('gain125','v100'); Parallel=$true} |
  ConvertTo-Json -Compress |
  & '.\bin\v90challenge\resident\worker.exe'
~~~

重新构建并核对裁判、策略入口时使用以下命令。构建程序接受 `--gcc`、`--go`、`--opponent` 三个可选路径。

~~~powershell
python research/v90_challenge/resident/build.py --check-clocks
python research/v90_challenge/resident/verify.py referee
python research/v90_challenge/resident/verify.py bots
~~~

## 复现代码和检查

从工作树根目录运行下面的命令。使用构建前面板同一份 V90 主程序骨架和用户提供的 V100 模型。GCC 15.2.0 同时用于 C++17 编译及展开原版的网络实现。

```powershell
$dir = 'research/v90_challenge'
$v90 = 'baselines/novapod_submit_v90.cpp'
$v100 = 'baselines/novapod_submit_v100_c055_safe.cpp'
$cc = (Get-Command g++).Source
python "$dir/transplant.py" $v90 $v100 versions/novapod_joint_response_v100_weights.cpp
python "$dir/transplant.py" $v90 $v100 versions/novapod_joint_response_v100_native.cpp --native-compiler $cc
python "$dir/transplant.py" $v90 $v100 versions/novapod_joint_response_v100_gain125.cpp --native-compiler $cc --value-gain 1.25
```

各版本的输入和输出可用 [C++ 探针](weight_probe.cpp) 检查。给 `g++` 加上 `-DNOVAPOD_NN_LIB -include 对应源码`，原版 V100 另外加上 `-DDONOR_NATIVE`。使用 [开发回放提取程序](weight_observations.py) 生成局面，[校准程序](calibrate_weights.py) 复算对数损失，[逐位核验程序](verify_native_transfer.py) 验证原生和手调版本。
