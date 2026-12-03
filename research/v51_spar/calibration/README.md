# CodinGame 搜索工作量校准

`calibrate.py` 从 V101、V51a 或其双阶段应对版本的原始 C++ 源码生成本地 EXE。它保留控制器原有的开局预算、每回合预算和预测阶段预算，把计时函数换成按实际搜索操作累积的虚拟时间。评估网络、创建节点和遍历已有节点各自计费。终局重复访问同一子树时，遍历深度和候选动作数仍会消耗预算。根节点复用、状态重建、救援搜索和 V101 应对矩阵也会产生相应的工作量。

本地机器用更短或更长的墙上时间完成同一工作量。`suite.py match` 只检验固定工作量下的对战实力。它给本机首回合 15000 ms、后续 5000 ms 的物理保护，并把超过保护时间的对局记为 `workload_watchdog`，胜负为空。CodinGame 实际首回合 1000 ms、后续 75 ms 的超时和胜负由平台对局检验。`bin/v51-study/calibration` 保存了拟合系数、实测档位、可运行 EXE 和逐回合验证记录。

## 准备

从仓库根目录运行以下 PowerShell 命令。

```powershell
$toolset = "$env:LOCALAPPDATA/Temp/codex-racing-v101-tools"
$py = "$toolset/python/python.exe"
$cc = "$toolset/mingw64/bin/g++.exe"
$cal = 'research/v51_spar/calibration/calibrate.py'
$suite = 'research/v51_spar/calibration/suite.py'
$profiles = 'research/v51_spar/calibration/profiles'
$out = 'bin/v51-study/calibration'
$duel = 'bin/v51-study/online-duel'
$spar = "$env:USERPROFILE/Downloads/sb_v51a_top2_w8666666.cpp"
$candidate = 'versions/novapod_v102_response.cpp'
```

## 生成本地 EXE

```powershell
& $py $cal build $spar "$out/v51a.exe" --profile "$profiles/v51a-profile.json" --compiler $cc
& $py $cal build $candidate "$out/v102.exe" --profile "$profiles/v102-profile.json" --compiler $cc
& $py $cal build 'versions/novapod_submit_v101_candidate.cpp' "$out/v101.exe" --profile "$profiles/v101-profile.json" --compiler $cc
```

每个 EXE 使用普通 CodinGame 标准输入输出协议运行。编译器只读取原始源码，带计数器的临时副本在编译后自动清理。

## 冻结赛程并换边对战

以下示例使用已有的地图种子清单。混合赛程按训练中三个平台档位出现的次数分配地图，并把分配结果写入 JSON。每张地图两次换边共用同一档位。单档赛使用 `--tier slow`、`--tier typical` 或 `--tier fast`。重复执行 `match` 时会接着跑同一清单和相同二进制下的剩余对局。

```powershell
& $py $suite plan "$profiles/worker-tiers.json" "$out/panel-mixed.json" --seeds-from 'bin/v51-study/holdout-v102/manifest.json'
& $py $suite match "$out/panel-mixed.json" "$out/panel-mixed" --v102 "$out/v102.exe" --v51a "$out/v51a.exe" --referee 'bin/v51-study/referee.exe'

foreach ($tier in 'slow','typical','fast') {
    & $py $suite plan "$profiles/worker-tiers.json" "$out/panel-$tier.json" --seeds 42 --tier $tier
    & $py $suite match "$out/panel-$tier.json" "$out/panel-$tier" --v102 "$out/v102.exe" --v51a "$out/v51a.exe" --referee 'bin/v51-study/referee.exe'
}
```

如需指定本地保护阈值，给 `match` 加上 `--watchdog-first-ms 15000 --watchdog-turn-ms 5000`。若使用其他裁判入口，给两个 EXE 设置同一个环境变量 `RACE_WORK_RATE_PERMILLE`，其值取自 `worker-tiers.json` 中的 `rate_permille`。数值 1000 代表成本系数的原始速度，数值 2000 代表相同虚拟时间内可执行两倍工作量。

## 重做拟合与独立回放

示例使用预留的前两个地图种子训练。每个种子有两场换边赛。原始平台日志按第一回合输出标记识别 V102 和 V51a。

```powershell
$train = '157070753-0','157070753-1','263659433-0','263659433-1'
$v51games = $train | ForEach-Object { "$duel/$_.json#V51a" }
$v102games = $train | ForEach-Object { "$duel/$_.json#V102" }
& $py $cal fit $spar "$out/v51a-profile.json" --games $v51games --work-dir "$out/v51a" --compiler $cc
& $py $cal fit $candidate "$out/v102-profile.json" --games $v102games --work-dir "$out/v102" --compiler $cc
& $py $suite freeze "$out/v102-profile.json" "$out/v51a-profile.json" "$out/worker-tiers.json"
```

拟合时给搜索施加每回合记录到的访问次数，读取运行时真实发生的操作计数。V101 平台记录分别给出预测与应对迭代数。SB 平台记录只给出总迭代数，脚本使用第一轮拟合出的各训练主机速度和控制器原有的预算比例重建阶段分界。

重新编译 EXE 后，可用第三、第四个地图种子的四场换边赛进行独立验证。回放逐回合校对全部 24 个整数观测，每回合搜索完成后才读入平台当时实际发出的指令，用于下一回合的隐藏状态推断。验证过程自行决定本回合的展开数和迭代数。

```powershell
$test = '1163650595-0','1163650595-1','1476499636-0','1476499636-1'
$testGames = $test | ForEach-Object { "$duel/$_.json" }
& $py $suite verify "$out/worker-tiers.json" "$out/sb-heldout.json" --games $testGames --v102 "$out/v102.exe" --v51a "$out/v51a.exe"
```

验证报告同时提供所有场次使用典型档的结果，以及使用双方第 1 至 8 回合的工作量估计平台档位的结果。两组误差均从第 9 回合开始计算，回合编号从 0 开始。超出训练范围的实测速度会标出方向。正式本地对战可直接使用已冻结的混合赛程，无需得知平台开局数据。

## 独立验证结果

V101 用两场平台日志拟合，第三场 933109384 独立回放。204 个普通回合的节点中位数为平台 4496、本地 4604，累计节点高 4.05%。迭代中位数为平台 4500、本地 4606，累计迭代高 2.21%。首回合的节点和迭代均高 12.63%。

SB 两张训练地图共四场匹配的主机速度估计为 907、965、1050 和 2020 千分比。冻结的三个档位为 936、1050 和 2020，权重分别为 2、1 和 1。两张独立地图各换边一次，每个控制器有 550 个计分回合。下表的有符号百分数为本地相对平台的偏差。

| 控制器与档位 | 节点中位数 | 累计节点 | 迭代中位数 | 累计迭代 | 逐回合节点绝对误差的中位数 |
|---|---:|---:|---:|---:|---:|
| V102，统一典型档 | +11.44% | −3.23% | +10.95% | +0.36% | 15.49% |
| V102，开局识别档位 | +8.58% | +9.33% | +8.51% | +16.09% | 5.40% |
| V51a，统一典型档 | +10.58% | −1.08% | +10.41% | +0.29% | 16.57% |
| V51a，开局识别档位 | +7.23% | +11.66% | +7.65% | +15.39% | 7.56% |

地图 1163650595 两场的开局估计为 1703 和 1003，落在训练速度范围内，分别取快档和典型档。地图 1476499636 两场估计为 891 和 920，均取慢档，其中 891 略低于训练最低值 907。分档后逐回合典型误差较小，贴近终局的高迭代回合和介于两个档位之间的主机仍可产生明显的累计偏差。
