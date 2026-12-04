# V110 深度一对称评估

`sym_d1` 将 V110 根节点的四视角评估扩展到深度一。分别从双方视角计算原局面及镜像局面，取零和均值作为价值，双方的动作先验各取自己主策略头的镜像均值。深度一拓宽时用相同方式生成候选先验。复用树里需要补全的深度一节点也走四视角。已展开节点保留原来积累的搜索统计，深度二及以下沿用 V110 的延迟估值修正。[生成器](build_v110_sym_d1.py)

四份已归档录像的开局输入用于核对数值。接入后深度一估值与根节点的四视角计算一致。按根节点的四视角输出重新生成深度一先验，双方的动作与概率逐项一致。另用两份录像各 32 拍固定指令重放，原版和候选均在 62 个普通回合达到 12,000 次搜索。候选的普通回合中位时间为 63.5 毫秒，原版为 59.5 毫秒，增加约 6.7%。

## 本地对战

四张赛道各换位一场，双方首拍最多 126,000 次，普通回合最多 12,000 次。候选对原评分版 **4 胜 4 负**。在种子 `312409377` 和 `1276730173` 上两场都胜，在 `1871409342` 和 `2106320524` 上两场都负。八场均由裁判判为正常完赛，独立复放逐场核对了观测摘要、胜方、回合数和结束原因。这批样本尚未显示胜率优势。[逐场结果、覆盖赛道与回放用时](v110_sym_d1_spar.json)

## 复现

在仓库根目录使用 Windows GCC 15.2.0 和 Go 生成同进程陪练。种子与两边的源码摘要在逐场记录中。

```powershell
python research/nextgen/build_v110_pace.py bin/nextgen/v110/visits-12000.cpp --visits 12000 --opening 126000
python research/nextgen/build_v110_sym_d1.py bin/nextgen/v110/sym-d1-12000.cpp
python research/v51_spar/resident/build.py --out bin/nextgen/resident worker
python research/v51_spar/resident/build.py --out bin/nextgen/resident bot bin/nextgen/v110/visits-12000.cpp v110-12000
python research/v51_spar/resident/build.py --out bin/nextgen/resident bot bin/nextgen/v110/sym-d1-12000.cpp v110-sym-d1-12000
python research/v51_spar/resident/panel.py v110-sym-d1-12000 v110-12000 bin/nextgen/v110/spar/sym-d1-v110 --directory bin/nextgen/resident --panel v110-sym-d1-dec04-a --maps 4 --jobs 4 --turn-watchdog-ms 1000 --first-watchdog-ms 3000
```

可提交规格的 [候选源码](../../versions/novapod_v110_sym_d1.cpp) 保留真实时间截止线，占 99,990 个 UTF-16 单元。生成时添加 `--ladder`，再用 [打包器](../v51_spar/command_model/pack_x86_submission.py) 压缩并校验。线上提交 `41909704` 对应 [原评分 12,000 次天梯版](V110_PACE.md#12000-次天梯版)。
