# NovaPod 双车联合应对策略

[单文件赛车源码](../../versions/novapod_v90_joint_response.cpp) 采用 C++17，可直接编译。源码共有 99,380 个 UTF-16 代码单元，SHA-256 为 `7fdb96fa6807694d8e4ceeafed32a8c8289fc93fa06cb76acca97bfc42c7f79a`。正式参赛的 Windows 可执行文件 SHA-256 为 `c92df6c368f8d0854521bdf58349c9f3ed7b42ddad07bfd6ee9156aba3bcc208`。

## 比赛结果

| 候选的对手与赛程 | 内侧起跑 | 外侧起跑 | 总战绩 | 胜率 |
| --- | ---: | ---: | ---: | ---: |
| 原版 V100，前 25 张留出图 | 18 胜 7 负 | 16 胜 9 负 | 34 胜 16 负 | 68.0% |
| 原版 V90，同 25 张图和起点 | 21 胜 4 负 | 21 胜 4 负 | 42 胜 8 负 | 84.0% |
| 原版 V90，用户叫停时全部已结算场次 | 76 胜 5 负 | 68 胜 12 负 | 144 胜 17 负 | 89.4% |

对 V100，25 张图中有 12 张两个起点都赢，10 张各胜一场，3 张两个起点都输。34 胜含 20 场先到终点、13 场让对方耗尽游戏内过门计时、1 场在回合上限胜出。16 负中有 15 场对方先到终点、1 场到达回合上限。双方程序故障和平局均为零。50 场共 15,717 个四车回合，逐场复演确认胜负、回合数、结束原因和各车最终过门数。[V100 逐场记录](v100_first50/matches.json) · [回放审计](v100_first50/audit.json) · [50 场回放](v100_first50/replays.zip)

同一候选从 V90 换到 V100 后，在相同 50 个起点上少赢 8 场，胜率相差 16 个百分点。逐场配对后，30 个起点对两个版本都赢，12 个只赢 V90，4 个只赢 V100，4 个对两者都输。V90 的 80 张完整换位图中，63 张双胜、17 张各胜一场，另 1 张只结算了内侧赛。两组结果来自本地裁判，针对这两份固定对手的比赛表现可直接核验，全局最优性仍未获证明。[配对结果](comparison_first50.json) · [V90 审计](guarded_v90/audit.json)

## 赛车怎样做决定

赛车保留了用户附件 V90 的策略网络和价值网络。每回合先交换模拟器中两队的视角，用约 49% 的搜索预算预测对手双车最可能同时执行的指令。作为应对方，再检查原来的八个动作能组成的合法双车组合，并在两个领先方案周围尝试小角度转向、半推力、边转向边开盾或加速、修正漂移和拦截等动作。物理效果相同的指令合并，在预测概率最高的两种对手指令下分别模拟四辆车，用网络评估下一状态，最多把七组新的双车动作放回搜索树。

随后的蒙特卡洛树搜索在当前回合重点检查预测到的对手指令，后续回合让双方继续选动作。每次模拟保留四车碰撞、护盾锁定、加速余量、过门和比赛终局。最终选择看后续搜索的访问次数。普通回合自己的搜索预算上限为 54 毫秒，第一回合为 770 毫秒。两队的裁判硬时限都为 75 和 1,000 毫秒。

可读实现分布在 [对手预测](response_search.py)、[应对搜索](reply_matrix.inc)、[联合动作候选](extra_pairs.inc) 和 [转向与推力](rich_moves.inc)。[源码生成器](ship_candidate.py) 负责组合与打包。权重采用可逆编码，恢复出的量化参数 SHA-256 为 `a55b526600dc6db1b53157cb67326530aba5c9f4aadd9342a7735034d0a2da77`。从真实四车开发回放抽取的 1,366 个输入上，发布源码和原始 V90 的 32 个策略输出与 1 个价值输出逐位相同，整组输出 SHA-256 为 `f1964c1fdfdb507849bcdae84e4314454a8ff7727ba1a58ac7eb0761ef85d094`。

## 固定的评测条件

[最初的地图与门槛](panel.json) 在策略开发前生成。40 张开发图来自 10 类赛道。修复末回合的空动作表访问后，重新冻结了[正式验收地图与候选源码](panel_guarded.json)。新图与全部 40 张开发图、100 张封存的原验收图均无种子重叠，覆盖本地裁判的全部 13 类赛道。第 3、7、10 类赛道在开发集整类留出。V90 原始权重的训练地图未知。每张验收图交换两队起点各打一场。内侧指同队两辆车靠近起跑线中央的车位，外侧指同队两辆车距离更远的车位。

最初的 V90 验收门槛为 200 场至少 160 场实战胜利、两种起点各至少 75 胜、候选程序故障为零。用户在中途认可已有证据并要求立即转打 V100 的 50 场。V90 截止 161 场，完整 200 场的门槛没有结算。[V90 截止记录](guarded_v90/stop.json)

先到终点、按规则在回合上限胜出，以及让对手耗尽过门计时，均记为实战胜利。对手程序超时、崩溃和无效输出单列，平局计零胜。V100 比较复用同一份候选源码和可执行文件、相同裁判和时限，取原验收表最前面的 25 张图，每图两种起点。[比赛运行器](paired_gate.py) 在开打前核对候选、裁判以及这 50 个位置的 V90 记录。

24 张开发图上的同图复测用来选择策略。只补全原动作组合的版本共 37 场实战胜、9 负、2 场对手程序故障。加入新动作的版本在修复末回合前为 44 胜 4 负。其中 37 场抢先完赛，7 场让对手耗尽过门计时。双方都正常完赛或按游戏规则淘汰的 46 组配对里，后者把 8 场负改为胜，另有 1 场由胜转负。[开发复测记录](augmented_shared/audit.json)

开发种子 `1649012027` 的内侧回放复现了边界错误。原模型过门后的剩余回合估计和本地裁判相差一回合，树根可以先于真实终局变为空。旧搜索仍尝试访问对手第二、第三候选的位置。带数组越界检查的旧程序在第 135 回合中断，输出 268 条指令。修复版检查树根，为两辆车各发一条修正漂移的过门指令，完整输出 270 条。发现问题时，首份留出赛已进行 26 场，记录为 23 胜 3 负。这份[封存记录](holdout_v90/score.json)单列，正式成绩从新图的第 1 场计起。[边界回归测试](terminal_regression.py)

## 两个原版的差异

从两个附件无损恢复出的量化模型均有 157,960 字节，有 126,324 个字节不同。V100 原始权重 SHA-256 为 `78ecccf11748ba5f0f264293ea02d445ae001edf3d4ee02bf6ac2ab9ab119254`。默认编译时，两个提交的搜索参数也有以下差异。

| 源码设置 | V90 原版 | V100 原版 |
| --- | ---: | ---: |
| PUCT 探索系数 `C_PUCT_VAL` | 1.45 | 0.55 |
| 未访问动作估值的扣减 `FPU_RED_VAL` | 0.08 | 0.02 |
| 搜索回传折扣 `GAMMA_VAL` | 0.9995 | 0.9970 |
| 根层、下一层、更深层的搜索宽度 | 9 / 4 / 3 | 9 / 5 / 4 |
| 首回合搜索预算 | 850 毫秒 | 800 毫秒 |
| 普通回合搜索预算的三个档位 | 57.5 / 59.5 / 62 毫秒 | 45 / 48 / 51 毫秒 |

以上参数可在原始 `novapod_submit_v90.cpp` 第 315、1,523 和 1,880 行附近，以及 `novapod_submit_v100_c055_safe.cpp` 第 314、1,544 和 1,902 行附近核对。75% 是用户给出的原版 V100 对原版 V90 的事前预期。本轮 50 局测量候选对原版 V100 的胜率。分别归因给权重和搜索参数需要独立的消融对照。

## 复现

从本工作树根目录运行。原始测试使用 GCC 15.2.0、Go 1.27.4、Python 3.12.8 和 Windows x86-64。完整搜索使用墙钟预算，重新对战时搜索次数可能不同。保存的回放记录了四辆车每回合的实际指令，可独立核对当时的胜负。

```powershell
$v90 = 'baselines/novapod_submit_v90.cpp'
$v100 = 'baselines/novapod_submit_v100_c055_safe.cpp'
$entry = 'versions/novapod_v90_joint_response.cpp'
$run = 'bin/reproduce_joint_response'
$test = 'research/v90_challenge'
$flags = @('-std=c++17', '-O3', '-mavx2', '-mfma', '-DNDEBUG', '-finput-charset=UTF-8', '-fexec-charset=UTF-8')
New-Item -ItemType Directory -Force $run | Out-Null
python "$test/ship_candidate.py" $v90 "$run/rebuilt.cpp" --policy guarded
Get-FileHash $entry,"$run/rebuilt.cpp"
g++ @flags $entry -o "$run/candidate.exe"
g++ @flags $v90 -o "$run/v90.exe"
g++ @flags $v100 -o "$run/v100.exe"
go build -trimpath -o "$run/referee.exe" local/referee/referee.go
go test local/referee/referee.go local/referee/referee_test.go
g++ @flags -fsanitize=bounds -fsanitize-undefined-trap-on-error $entry -o "$run/bounds.exe"
python "$test/terminal_regression.py" "$run/referee.exe" "$run/bounds.exe"
```

在相同的 25 张图上重新对两个附件各打 50 场，可从已冻结的赛程读取地图种子。

```powershell
$schedule = Get-Content -Raw "$test/v100_first50/frozen.json" | ConvertFrom-Json
$seeds = @($schedule.fixtures | ForEach-Object { if ($_[1] -eq 0) { $_[0] } })
@{seeds=$seeds} | ConvertTo-Json | Set-Content -Encoding ascii "$run/25seeds.json"
foreach ($opponent in @('v90','v100')) {
    python local/series.py "$run/$opponent.json" "$run/candidate.exe" "$run/$opponent.exe" --maps 25 --jobs 3 --referee "$run/referee.exe" --same-maps-as "$run/25seeds.json" --replay-dir "$run/replays_$opponent"
}
```

只核验当时的具体比赛时，直接重放保存的四车指令即可。下列命令逐场核对赢家和回合数，再复算两个对手在同一组位置上的成绩。

```powershell
foreach ($series in @('guarded_v90','v100_first50')) {
    Expand-Archive -LiteralPath "$test/$series/replays.zip" -DestinationPath "$run/recorded_$series" -Force
    $logs = @(Get-ChildItem -LiteralPath "$run/recorded_$series" -Filter '*.json' | Select-Object -ExpandProperty FullName)
    python local/replay.py "$run/referee.exe" @logs > "$run/replayed_$series.json"
}
python "$test/compare_series.py" "$test/guarded_v90" "$test/v100_first50" "$run/comparison.json"
```

每组比赛目录中的 `frozen.json` 保存两队程序、裁判、计时器的摘要和全部赛程。`matches.json` 逐场保存结果，`score.json` 保存计分。`audit.json` 给出按种子配对的成绩、赛道分类、双方都到达各检查点时的中位领先回合数。`replays.zip` 收录裁判结算的整场指令，由验证器重新检查胜负、回合数、结束原因及四车最终过门数。程序中断的对局按记录的责任方计入总场数。
