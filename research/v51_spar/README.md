# NovaPod 搜索研究

当前交付的 V107 以 V105.1 动态时间版为基线，复现步骤和录像入口见交接文档。下面保留 V51a 换位实验、平台计算量校准和后续的 49 动作研究。[V107 交接](../../HANDOFF_V107.md)

## 对 V51a 的换位实验

固定陪练是原附件 `sb_v51a_top2_w8666666.cpp`。文件 SHA-256 为 `f9f22246adf3ac39f861a4a0f96f9c447bce42798ebd9b1340a8ae0e4dd126b3`。本地裁判每张地图发起两次比赛，交换双方出生位。所有计划局都进入分母，程序超时场次不计实战胜。

### V102、V103 和 V106

V102、V103 和 V106 使用 V51a 的模型。V106 在根节点模拟实际发给裁判的转向和推力。此前的 F2+B 蒙特卡洛树搜索沿用网络动作，部分指令会在选择后被护盾转向或进门修正改写。V106 先模拟修正后的动作，再对预测的对手回应估值。[V102 源码](../../versions/novapod_v102_response.cpp) · [V103 源码](../../versions/novapod_v103_f2b.cpp) · [V106 源码](../../versions/novapod_v106_emitted_candidate.cpp)

| 试验 | 实战胜 | 误差与范围 |
| --- | ---: | --- |
| V106，50 张冻结留出图 | 97/100 | 内侧 50/50、外侧 47/50，双方均无程序超时。按地图成对重采样的 95% 区间为 93%–100%。 |
| V101，V106 的同图、同席、同档对照 | 29/100 | V106 净增 68 个百分点，按地图成对重采样的 95% 区间为 58–77 个百分点。 |
| V106 稳健版，另一批 50 张冻结留出图 | 93/100 | 内侧 48/50、外侧 45/50。原 V106 的同图对照是 94/100，双方均无程序超时。 |
| V106，CodinGame 私人测试 | 37/48 | 自身程序超时 8 局，对手程序超时 1 局。计划最多可达 89 局实战胜时停止创建新对局。 |
| V103，50 张另一批冻结留出图 | 91/100 | 内侧 47/50、外侧 44/50，双方均无程序超时。 |
| V102，50 张按服务器工作量分档的地图 | 70/100 | 双方均无程序超时。 |
| V103，CodinGame 独立留出图 | 37/47 | 自身程序超时 8 局，对手程序超时 1 局。100 局计划已无法达到 91 局实战胜时停止创建新对局。 |

本地胜率适用于固定附件和冻结的三档服务器工作量。[稳健版](../../versions/novapod_v106_robust_candidate.cpp)在对手指令预测不确定时增加备选回应的权重，把部分预测预算拨给反制。在 12 张旧版回归图的双席对阵中，稳健版对 V102 赢 17/24，原 V106 同图赢 7/24。另一次本地墙钟测试中，原 V106 对天梯 V105.1 赢 6/24，其中自身程序超时 2 局。对较新天梯策略的表现尚弱。[稳健版对附件](results/v106-robust-vs-attachment-100.json) · [旧版 V102 配对战报](results/v106-robust-paired-v102-24.json) · [V105.1 战报](results/v106-vs-v1051-native-24.json) · [逐局结果](results/)。

## 服务器工作量

V101 的三场实测覆盖 860 个匹配回合。相同的 54 ms 预算下，服务器扩展节点中位数为 4,504，本地为 15,842。对独立回放校准后，本地累计展开比服务器高 4.05%。

F2+B 用一张图拟合事件价格，在两张独立图的 981 个常规回合验证。直接按本地墙钟运行，累计展开比服务器多 24.30%，迭代多 14.58%。用各场前 8 回合估计机器速度并从第 9 回合计分，累计展开少 5.41%，迭代少 9.34%。该校准用于本地批量测强，真实平台结果来自独立的官方测试对局。[V101 校准与 AVX2 探针](results/server-calibration.json) · [F2+B 回放校准](results/f2b-work-independent.json)

平台实测编译器为 GCC 11.2，默认优化和默认 AVX2 均未开启。源码显式启用 O3 与 AVX2/FMA 后，探针的 16 个向量通道全部得到预期结果。[平台探针](results/server-calibration.json)

## 超时定位

固定工作量回放分别覆盖预测和反制的迭代配额，并逐条比较最终指令和计数。F2+B 和 V106 的实现试验保留了这些计数。V106 在两段历史回放上，量化核和角度运算改动使本机 75 ms 以上的常规响应从 36 次降为 16 次。试验和其他本地对局同时运行，尾部包含调度噪声。原版和当前候选的正式平台回放仍记录到自身程序超时。[F2+B 固定工作量](results/f2b-fixed-work-timing.json) · [V106 固定工作量](results/v106-fixed-work-timing.json)

稳健版把 V20.0 的访问次数平方根查表与量化核、角度运算优化合并。在两段历史回放的 696 个常规响应中，各拍指令、搜索迭代、节点展开和工作量计数保持一致。墙钟 P95 从 86.924 ms 降到 68.045 ms，达到 75 ms 的响应从 72 次降到 12 次，线程周期中位数下降 8.6%。单独查表的 P95 为 93.796 ms。这批是本地固定工作量结果。[稳健版等量回放](results/v106-robust-fixed-work-timing.json)

## V6 和 V20.0

V6 对己方两车的 7×7 动作对输出联合策略，并给护盾动作留出候选位置。用 95 段开发回放拟合一个小型联合权重修正，以赛道坐标划出 27 张训练图和 9 张留出图。验证集交叉熵改善小于 0.00012，冻结候选保留原读出。用相同回放重新拟合的反制价值读出在按地图交叉验证时也未超过原值。

V20.0 与仓库此前测试的参考源码字节一致。它在展开节点时按接触态加入护盾，以及在剩余过点时间不超过 22 回合时尝试救援。两份原附件用 GCC AVX2 在同一批 8 张本地图上换位对原 V51a，V6 赢 7/16，V20.0 赢 8/16。V20.0 的另一场胜出源于 V51a 程序超时，已排除在实战胜之外。[附件身份、逐局结果及留图训练](results/v6-v20-reference-experiments.json)

## V105.1 的 49 动作搜索

候选沿用 V105.1 样本的原网络和权重。搜索、救援预测和正式输出都从每队两车的 49 个组合动作选取。每个节点先展开网络评分靠前的合法动作，再随访问量扩大候选范围。近身时给可用的护盾留出位置。根节点用裁判同款运动函数模拟两队指令，测试覆盖了两队合计 2,401 种根组合，以及扩宽后子边访问统计的保留。[动作审计及本地对局](results/v105-lattice-action-audit.json)

在三个历史回放反复输入的 378 个常规回合中，冻结候选匹配 269 次旧根后继，其中 252 次复用了子树。命中时保留的后继节点数中位数为 633。54 ms 相同墙钟预算下，候选的节点展开中位数是 11,739，平均展开深度 4.32。原版同批为 12,220 和 4.91。[树复用和节点展开](results/v1051-lattice-reuse-work.json)

开发赛每张地图交换起跑位。候选对 V105.1 赢 12/16，对原 V20.0 赢 11/16，对原 V6 赢 13/16。三组双方均无程序超时。[V105.1](results/v105-lattice-depth-cache-v1051-dev.json) · [V20.0](results/v105-lattice-depth-cache-v20-16.json) · [V6](results/v105-lattice-depth-cache-v6-16.json)

下列命令从基准生成冻结候选。源码包含 99,982 个 UTF-16 单元，SHA-256 为 `a90dffa1a62a171d0db74340222e06545f957965708629bd813decb830c7901a`。

```powershell
python research/v51_spar/command_model/lattice_search.py experiments/novapod_v105_1_time_candidate.cpp bin/v1051-lattice-depth-cache.cpp --depth --fast --cache-steering --cache-selection
```

## 复现本地留出赛

在 Windows 上使用 Python 3、Go 和支持 AVX2/FMA 的 GCC。将原附件的路径传给生成器。实验只向裁判发出两行赛车指令。

```powershell
$spar = 'C:/path/to/sb_v51a_top2_w8666666.cpp'
New-Item -ItemType Directory -Force bin/v51-study/reproduce
python research/v51_spar/command_model/build.py $spar bin/v51-study/reproduce/emitted.cpp --emitted
python research/v51_spar/command_model/build.py $spar bin/v51-study/reproduce/emitted-expanded.cpp --emitted --expanded
python research/v51_spar/resident/build.py --out bin/v51-study/reproduce/build worker
python research/v51_spar/resident/build.py --out bin/v51-study/reproduce/build bot bin/v51-study/reproduce/emitted.cpp emitted_work --expanded bin/v51-study/reproduce/emitted-expanded.cpp --profile research/v51_spar/calibration/profiles/v102-profile.json
python research/v51_spar/resident/build.py --out bin/v51-study/reproduce/build bot $spar spar_work --profile research/v51_spar/calibration/profiles/v51a-profile.json
python research/v51_spar/resident/panel.py emitted_work spar_work bin/v51-study/reproduce-100 --directory bin/v51-study/reproduce/build --maps 50 --panel novapod-emitted-holdout-dec03-a --tiers research/v51_spar/calibration/profiles/worker-tiers.json --jobs 4
python research/v51_spar/report.py bin/v51-study/reproduce-100 bin/v51-study/reproduce-100.json
```

V106 的生成文件为 99,478 个 UTF-16 单元，源码 SHA-256 为 `7a98037e340ae41f9715fd8b8dbd96cd681fb539ed385d313c17ae03633ed57a`。冻结种子、编译身份、分档及每局状态摘要见 [留出赛清单与记录](results/v106-emitted-vs-attachment-100.json)。

常驻裁判用同一次调用传输一局的请求与结果。赛内使用进程内裁判和两个独立策略库。6 场三档换位对照验证了 1,893 回合、7,572 条赛车指令以及 3,786 份队伍观测，和原裁判一致。[裁判一致性记录](results/resident-parity.json)
