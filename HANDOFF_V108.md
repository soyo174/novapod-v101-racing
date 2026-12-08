# NovaPod V108 阶段交接

V108 使用 V105.1 的冻结网络和权重。近身时用连续两道检查点的估值修正根矩阵，预测两队仍分开时根据逐拍观测校准对手应手。根节点、深层、救援和正式发令使用每队 49 个联合动作。提交源码包含 99,984 个 UTF-16 单元。[V108 完整源码](versions/novapod_v108_lattice.cpp)

CodinGame 已接收 V108，提交编号为 41908633。官方 API 读回的源码与 GitHub 文件逐字节一致，SHA-256 为 `dace0dd5d9a97e40954fec5b01e59a90a7bcdc129b24db78fc56a1bb5e85fb22`。[V108 发布记录](research/v51_spar/results/v108-release.json) · [V108 天梯回执](research/v51_spar/results/v108-ladder-receipt.json)

## 天梯结算与败局

2026 年 12 月 4 日 11:47（北京时间）读取的结算是传奇榜第 6，50.10 分。提交记录共 238 局，177 胜、61 负。61 场败局全部读到了官方回放，且本地裁判复放得到相同的胜负、回合数和终局类型。对手先完赛 36 局，我方长时间未过检查点被淘汰 24 局，第 500 拍按场上进度判负 1 局。61 局的末拍均收到我方两辆车的指令。[逐场数据与 33 组同图换位胜负对照](research/v51_spar/results/v108-ladder-loss-review.json) · [CodinGame 接口文档](https://www.codingame.com/api/v1/docs/api)

| 对手 | 我方胜–负 | 败局终局 | 代表回放 |
| --- | ---: | --- | --- |
| FrancoisB | 15–19 | 12 率先完赛，7 过点超时 | 二号起跑位，第 100 拍淘汰，期间我方两车都未过首门。[回放](https://www.codingame.com/replay/935202113) |
| AllanB | 2–8 | 7 率先完赛，1 过点超时 | 首门早 6 拍，第 10 门慢 18 拍，最终少过一道门。[回放](https://www.codingame.com/replay/935201733) |
| Kamisato111 | 15–7 | 4 率先完赛，3 过点超时 | 我方第 36 拍过第 4 门，之后两车再无过门，第 137 拍淘汰。[回放](https://www.codingame.com/replay/935200751) |
| KawattaTaido | 12–6 | 6 过点超时 | 六次都在淘汰前一拍仍列第一。其中一局终局过门数领先 7 比 4。[回放](https://www.codingame.com/replay/935200324) |
| Yizhi1026 | 4–6 | 3 率先完赛，3 过点超时 | 我方首门早 18 拍，第 11 门仍早 79 拍，最终因未能过下一门被淘汰。[回放](https://www.codingame.com/replay/935201200) |
| Daporan | 4–4 | 2 率先完赛，2 过点超时 | 我方第 75 拍过第 3 门，最后一次过门，第 176 拍淘汰。[回放](https://www.codingame.com/replay/935202395) |
| MLAW | 2–4 | 2 率先完赛，2 过点超时 | 同一张图交换起跑位后两局都因过点超时淘汰。[一号位](https://www.codingame.com/replay/935199491) · [二号位](https://www.codingame.com/replay/935199492) |
| fenrir | 10–4 | 4 率先完赛 | 两局败局发生在同一张图的不同起跑位。一号位第二门早 33 拍，最后少过一道门。[回放](https://www.codingame.com/replay/935202007) |
| NF_Elvis、Peterpanda、OHNONONO | 7–3 | 2 率先完赛，1 回合上限 | 对 OHNONONO 达到 500 拍，我方最领先赛车过了 16 门，对方过了 17 门。[回放](https://www.codingame.com/replay/935202317) |

检查点过期既发生在开局，也会淘汰仍领先的队伍。终局分类取自官方日志。过门时间与接触记录取自本地裁判复放，单次接触反事实沿用后续原指令，衡量的是固定指令下的局部影响。

## 本地对照

在同 8 张新赛道上交换起跑位。同一份 V108 原始源码对两份原版陪练各打 16 局，与已发布 V107 采用相同的赛道及裁判。64 局均无程序超时。[赛道计划](research/v51_spar/results/v107-course-separated-pilot-plan.json) · [对照身份](research/v51_spar/results/v107-course-separated-pilot-freeze.json)

| 对手 | 已发布 V107 | V108 |
| --- | ---: | ---: |
| V20.0 | [10/16](research/v51_spar/results/v107-published-course-pilot-v20.json) | [12/16](research/v51_spar/results/v107-course-pilot-combination-v20.json) |
| V6 | [12/16](research/v51_spar/results/v107-published-course-pilot-v6.json) | [14/16](research/v51_spar/results/v107-course-pilot-combination-v6.json) |

V108 的 54 ms 回放迭代中位数为 14,390，最深层中位数为 9。默认 GCC x86-64 编译通过，冻结权重一致，还原私有标识符后预处理词元一致。在四局各 100 拍的固定时钟回放中，打包前后的 800 条赛车指令逐条相同。正式的 50 张留出赛道各换位一次，对两份原版陪练各赢至少 90/100 的目标尚未达到。[同预算回放](research/v51_spar/results/v107-course-refinement-work.json) · [打包核验](research/v51_spar/results/v107-course-separated-pack.json) · [发令核验](research/v51_spar/results/v107-course-separated-packed-commands.json)

## 离线重建及对局复核

复现包包含生成器、V105.1 源码、裁判和 64 局记录。用 Python 3.12 和 GCC 15.2.0 从新目录重建，核对 `v108.cpp` 的 SHA-256。原版陪练用冻结清单中的源码哈希识别。[V108 复现包](data/v108_racing_reproduction.zip)

```powershell
python -m zipfile -e data/v108_racing_reproduction.zip bin/v108-reproduce
Set-Location bin/v108-reproduce
python research/v51_spar/command_model/lattice_search.py experiments/novapod_v105_1_time_candidate.cpp v108-raw.cpp --depth --fast --cache-steering --cache-selection --safe-root --exact-rollouts --retain-root-policy --opening-matrix --compact-tree --refine-course-pace --observe-separated-replies
python research/v51_spar/command_model/pack_x86_submission.py v108-raw.cpp v108.cpp
Get-FileHash -Algorithm SHA256 v108.cpp
```

从解包目录运行以下命令重新汇总战报。用 Go 1.27.4 生成本地裁判后，还可以重放目录中存档的双方指令。

```powershell
foreach ($name in @('v108-v20','v108-v6','published-v20','published-v6')) {
    python research/v51_spar/report.py "pilot/$name" "$name.json"
}
go build -o referee.exe local/referee/referee.go
python research/v51_spar/opening_review.py ./referee.exe pilot/v108-v20 v108-v20-gates.json
```
