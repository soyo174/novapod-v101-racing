# V110 探索系数 1/6 计时试验

从公开 V110 的 950/70 ms 搜索重建，加载 V105.1 原版冻结网络。首回合使用原 PUCT 探索系数，第二回合起整棵树使用原系数的 1/6。迭代次数随墙钟预算变化。首回合主搜索截止点 947 ms，普通回合 59 ms。救援、内存扩容和根求解检查输出余量。

本地裁判按首回合 1,000 ms 和常规回合 75 ms 判程序超时。四张开发赛道换位，两组各跑八局，最多四场同时进行。计时版对原始 V20.0 实胜 3 局，自身超时 1 局，对手超时 1 局。对原始 V6 实胜 6 局，双方程序超时均为 0。在两张曾出现超时的赛道用单对局进程换位复测 V20.0，实胜 4 局，双方超时均为 0。222 个相同回放观测中的普通回合，完成迭代的中位数由 11,575.5 降至 11,389。四张赛道用于开发对照。正式的独立留出胜率评估另有完整计划。 [本地计时与对战记录](v110_puct6_timed_local.json)

## 重建源码

在仓库根目录用 Python 3.12 运行。输出 SHA-256 应等于 [天梯回执](v110_puct6_timed_ladder.json) 的源码哈希。 [生成脚本](build_v110_puct6.py)

```powershell
python research/nextgen/build_v110_puct6.py bin/rebuilt-v110-puct6.cpp
Get-FileHash -Algorithm SHA256 bin/rebuilt-v110-puct6.cpp
```

## 本地复测

将 GCC、Go 及两份原版陪练的路径替换成本机路径。对手源码的哈希见计时记录。只有按场内规则结束的胜局计入实胜。

```powershell
$out = 'bin/puct6-reproduction'
$runner = "$out/resident"
New-Item -ItemType Directory -Force $out | Out-Null
$report = Get-Content -Raw 'research/nextgen/v110_puct6_timed_local.json' | ConvertFrom-Json
ConvertTo-Json -InputObject $report.plan -Depth 5 | Set-Content "$out/plan.json" -Encoding utf8
$build = 'research/v51_spar/resident/build.py'
python $build --out $runner worker --go 'C:/path/to/go.exe'
python $build --out $runner bot bin/rebuilt-v110-puct6.cpp puct6 --compiler 'C:/path/to/g++.exe'
python $build --out $runner bot 'C:/path/to/V20.0.cpp' v20 --compiler 'C:/path/to/g++.exe'
python $build --out $runner bot 'C:/path/to/sb_v6_exact_az_run6_g12_pt112_r16_adapt3.cpp' v6 --compiler 'C:/path/to/g++.exe'
$panel = 'research/v51_spar/resident/panel.py'
python $panel puct6 v20 "$out/v20" --directory $runner --plan "$out/plan.json" --jobs 2 --first-watchdog-ms 1000 --turn-watchdog-ms 75
python $panel puct6 v6 "$out/v6" --directory $runner --plan "$out/plan.json" --jobs 2 --first-watchdog-ms 1000 --turn-watchdog-ms 75
```

两组同时运行可复现记录中的四场并发。使用记录中的 `isolated_confirmation.plan` 和 `--jobs 1` 可重打单场复测。
