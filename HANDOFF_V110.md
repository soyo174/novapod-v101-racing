# NovaPod V110 阶段交接

V110 同时启用根动作复核和延迟节点估值修正。根节点用冻结网络筛查低访问动作，给入选替代动作和当前选招追加等量搜索，再由同一个根求解器选招。新建的延迟节点首次计算策略时合并双方视角的估值，并按原折扣回传修正。V109 是这两项实验共用的搜索底座。两版都使用 V105.1 的原网络和权重，根搜索、深层、救援和实际发令使用每队 49 个联合动作。[V110 提交源码](versions/novapod_v110_lattice.cpp) · [V109 对照源码](versions/novapod_v109_lattice.cpp)

V110 的 CodinGame 提交号是 41908921，上一份 V109 为 41908908。两次提交都通过官方接口读回源码并核对 SHA-256。[V109 天梯回执](research/v51_spar/results/v109-ladder-receipt.json) · [V110 天梯回执](research/v51_spar/results/v110-ladder-receipt.json)

## 本地开发赛

每轮使用 8 张赛道，交换起跑位，每版对每位原版陪练打 16 局。下表两轮使用不同赛道。表内两版的对局中双方程序超时均为 0。[赛道、源码身份与原始计分](research/v51_spar/results/v110-development.json)

| 赛道组 | V109 对 V20.0 | V110 对 V20.0 | V109 对 V65 | V110 对 V65 |
| --- | ---: | ---: | ---: | ---: |
| 第一轮 | 11/16 | 12/16 | 8/16 | 10/16 |
| 第二轮 | 13/16 | 11/16 | 11/16 | 11/16 |
| 合计 | 24/32 | 23/32 | 19/32 | 21/32 |

两轮合计，V110 对 V20.0 少赢 1 局，对 V65 多赢 2 局。V109 在另外 6 张赛道换位，对精确 V105.1 赢 10/12，对 V107 赢 9/12。V110 的同图跨版本对照待完成。正式目标为同一份冻结候选分别对原版 V20.0 和原版 V65 在 50 张独立留出图换位各打 100 局，每位至少赢 90 局，程序超时计入分母。本轮记录均为开发赛。[V109 跨版本记录](research/v51_spar/results/v110-development.json) · [V108 天梯败局复盘](HANDOFF_V108.md#天梯结算与败局)

## 源码复现

V110 的原始源码就是两轮开发赛冻结的合并版，SHA-256 为 `ba340fe64d945426ef874d4eca04eb75c38aa163fc5b9131d77405811b114d8b`。用 GCC 15.2.0 打包并逐字核对预处理词元与网络权重，提交文件通过 GCC x86-64 编译。[V110 未打包源码](experiments/novapod_v110_combined_raw.cpp) · [V110 打包核验](research/v51_spar/results/v110-pack.json)

```powershell
python research/v51_spar/command_model/pack_x86_submission.py experiments/novapod_v110_combined_raw.cpp v110.cpp
Get-FileHash -Algorithm SHA256 v110.cpp
```

V109 可从 [V108 复现包](data/v108_racing_reproduction.zip) 用原生成命令重建。生成 V109 时关闭近身两门估值和分离应手校准，即移除末尾的 `--refine-course-pace --observe-separated-replies`。打包工具和编译器版本相同。[V108 重建命令](HANDOFF_V108.md#离线重建及对局复核) · [V109 打包核验](research/v51_spar/results/v109-pack.json)
