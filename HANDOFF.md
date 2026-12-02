# 从 V101 接着开发

`v101` 标签固定了 38/50 胜的正式车手、对手、已有比赛、校准数据和重放入口。CodinGame 提交编号为 41876343。用这一标签可以取回线上源码。`main` 的 `experiments/` 目录保存之后从代码审阅推导出的三个独立改动。每份都是完整 C++，目前只有源码及字符数记录，没有编译、对战或线上成绩。[正式源码](versions/novapod_submit_v101_candidate.cpp) · [正式成绩与哈希](research/v90_challenge/resident_results/release.json)

## 1. 让第三种对手应对真正得到搜索

V101 每 20 次根节点迭代按访问量给对手动作排序。在预测明确时，前 18 次强制采用第一名，第 19 次采用第二名；预测分散时，前两名分别获得 15 次、4 次。两种情况下，第 20 次都算出了第三名，却把 `forcedTeam` 设为 `-1`，因此第三名只可能被自由搜索偶然选中。这个结论可以直接从动作分配和调用条件得到。[名额分配](research/v90_challenge/matrix_search.py#L19) · [强制与自由搜索切换](research/v90_challenge/response_search.py#L57)

`third_reply.cpp` 把明确时的 20 次分为 17、1、1、1，分散时分为 15、3、1、1，顺序为前三名及一次自由搜索。在只有两种合法应对时，原有索引逻辑会让第三名回到第二名。这个改动值得优先研究，因为它修通了一条能从源码确定的分支；给第三名留出次数对胜率的影响仍未知。[研究版源码](experiments/third_reply.cpp)

## 2. 在扩展动作到时后保留完整算过的候选

V101 的扩展循环在每组双车动作开始前检查时间。若已经超时，会立即返回，前面已针对两种对手应对完整打分的候选也随之丢弃。研究版在组与组之间结束枚举，继续用已完成的结果选动作。若一组都没算完，已有的空集合判断仍会回到原动作树。枚举顺序会影响赶在截止前算完哪些动作，尤其是排在后面的扩展动作。[时间判断与候选保存](research/v90_challenge/reply_matrix.inc#L26) · [研究版源码](experiments/partial_widening.cpp)

## 3. 单独调整两队领跑车的预计到达时间差

V100 价值头的输入由学习得到的 32 项投影、偏置和一个直接连接组成。直接连接使用 `x[2]`，对应两队领跑车预计到达时间差经截断和标准化后的特征。原 V100 的系数约 0.33176，V101 随整个价值层一起放大至约 0.41470。38/50 场实战胜只能说明整体手调的候选在该面板上的结果，无法拆出这个系数单独贡献了多少。

`eta_weight.cpp` 只将这个系数恢复到 0.33176，32 项学习投影和偏置仍沿用 V101 的 1.25 倍。它保留原策略头与原搜索，适合考察模型是否过度依赖眼前的赛程领先，特别是在拦截车可能改变后续路线的局面。[权重布局](research/v90_challenge/transplant.py#L25) · [独立改动](research/v90_challenge/next_candidate.py#L42) · [研究版源码](experiments/eta_weight.cpp)

## 复用三个独立改动

每条命令只生成新的源码。输出文件应使用新名字，以便保留已归档的版本。该生成器依赖 GCC 的预处理器，使用 `--compiler` 指定不在 PATH 上的 `g++`。

~~~sh
python research/v90_challenge/next_candidate.py baselines/novapod_submit_v90.cpp baselines/novapod_submit_v100_c055_safe.cpp my_third_reply.cpp --cover-third
python research/v90_challenge/next_candidate.py baselines/novapod_submit_v90.cpp baselines/novapod_submit_v100_c055_safe.cpp my_partial.cpp --keep-partial
python research/v90_challenge/next_candidate.py baselines/novapod_submit_v90.cpp baselines/novapod_submit_v100_c055_safe.cpp my_eta.cpp --original-eta-weight
~~~

| 研究源码 | UTF-16 单元 | SHA-256 |
| --- | ---: | --- |
| `third_reply.cpp` | 99,951 | `f1d2ce2ecc6bd0bb84db4b8ad4b1f7ebbc2460650f3fedf7807a8a9f9637ac11` |
| `partial_widening.cpp` | 99,949 | `6c22484e725ca03bc2162802279ebce716afe6b1f576e386dd6c46dbfcaf97eb` |
| `eta_weight.cpp` | 99,948 | `53b2b8df4fe056f67428e428044b7219b2279ef8b4c4f93f06b2c126ebc7b4af` |

已有归档可通过 [数据清单](data/manifest.json) 找到。复盘赛道时以 `seed` 与 `seat` 联合定位比赛，按 `execution_mode` 区分前 22 场和后 28 场。`offending_seats: [0,1]` 表示双方同回合超过程序时限。历史聚合器用 `unclassified` 表示无法指定单一责任方的局，最终的 [定版记录](research/v90_challenge/resident_results/release.json) 另列双方超时。
