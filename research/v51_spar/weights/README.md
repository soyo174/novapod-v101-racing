# V51a 价值读出层试验

候选沿用 V102 的策略头、特征编码、量化网络、动作空间和搜索预算。对手预测结束后，它把价值头最后的 48 个投影权重、偏置和 ETA 直连系数换成使用历史赛果校准的参数。应对搜索结束时恢复原读出，下一回合的救援和预测使用原始参数。V102 仍会复用上回合生成的搜索树，已积累的访问次数和回报也会保留。

独立构建脚本读取 `readout.json`，从仓库中的 V102 源码生成单文件提交，大小为 99,441 个 UTF-16 单元。SHA-256 为 `1933c9e933b7c75e2d376fbe8d3946444ad8a6d49ff07f84f1e0959cd15f4720`。在仓库根目录运行以下命令即可重建，无需 NumPy。

```powershell
$tools = "$env:LOCALAPPDATA/Temp/codex-racing-v101-tools"
$py = "$tools/python/python.exe"
$cc = "$tools/mingw64/bin/g++.exe"
$dir = 'research/v51_spar/weights'
$out = 'bin/v51-study/weights'
& $py "$dir/build.py" "$out/response_readout.cpp"
```

## 离线损失

训练和留图验证使用历史开发对局，共 40 张地图、78 场、13,606 个双方视角样本。保留原有 20 张训练图和 20 张验证图，两个集合的地图坐标无重复。每张图等权，先平均本图所有对局，再平均双方视角和采样回合。训练集内部按地图作五折交叉验证，比较原读出、整体增益、增益加 ETA 调整，以及三档 L2 正则读出。验证集和平台赛果均在候选冻结后用于评估。

训练集交叉验证选择正则系数 1.5 的读出。ETA 直连系数从 0.61328125 调为 0.64280841。未参与拟合的 12 张真实平台地图来自 V51a 与 V102 的双席对局，22 场无程序超时，包含 3,708 个双方视角样本。

| 数据 | 原始 log loss | 调整后 log loss | 原始 Brier | 调整后 Brier |
|---|---:|---:|---:|---:|
| 20 张独立历史地图 | 0.37859 | 0.36820 | 0.12408 | 0.12116 |
| 12 张真实平台地图 | 0.39883 | 0.38911 | 0.13351 | 0.13176 |

## 竞技验证

`experiment.py` 在同一地图、同一出发席位、同一冻结工作量下，分别让手调候选和原始 V102 对阵 V51a。标准开发组使用先前的 8 张地图。独立组使用固定字符串 `v51-readout-paired-reserve-v1` 生成的 8 张新地图。两个组均为慢档 4 张、典型档 2 张、快档 2 张，各组每个版本共 16 场。搜索工作量使用 V102 和 V51a 各自已经冻结的计数器成本，本机物理保护为首回合 15 秒、后续 5 秒。两版本的逐局胜负和配对得失保存在 `races.json`。

```powershell
$cal = 'research/v51_spar/calibration'
& $py "$cal/calibrate.py" build "$out/response_readout.cpp" "$out/readout_work.exe" --profile "$cal/profiles/v102-profile.json" --compiler $cc
& $py "$dir/experiment.py" --out $out --candidate "$out/readout_work.exe"
```

要复现训练，使用本地 NumPy 及同一套 GCC。拟合程序从 C++ 的真实前向传播读取 48 个经过 LeakyReLU 的隐藏激活和 ETA 特征，再训练标量逻辑回归。审计程序使用历史真局输入比较生成物的策略输出、原生预测值和应对读出。

固定工作量实战共 64 场，均由裁判给出赛果。在开发 8 图中，候选 12/16，V102 对照 13/16。预先保留的 8 图中，候选 14/16，V102 对照 13/16。两组合计都是 26/32。独立图候选多赢 3 局、少赢 2 局，以地图为单位自助抽样的配对胜率差 95% 区间为 −18.75 到 +31.25 个百分点。保留原始读出进入正式候选赛程。

```powershell
$platform = Get-ChildItem 'bin/v51-study/online-duel' -Filter '*-?.json' | ForEach-Object { $_.FullName }
& $py "$dir/fit.py" --out $out --compiler $cc --platform $platform
& $py "$dir/audit.py" --out $out --compiler $cc
```
