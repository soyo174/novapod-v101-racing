# NovaPod V108 阶段交接

V108 使用 V105.1 的冻结网络和权重。近身时用连续两道检查点的估值修正根矩阵，预测两队仍分开时根据逐拍观测校准对手应手。根节点、深层、救援和正式发令使用每队 49 个联合动作。提交源码包含 99,984 个 UTF-16 单元。[V108 完整源码](versions/novapod_v108_lattice.cpp)

GitHub 的文件 SHA-256 为 `dace0dd5d9a97e40954fec5b01e59a90a7bcdc129b24db78fc56a1bb5e85fb22`。CodinGame 编辑器连接超时，发布时 V108 等待天梯提交。最后一次确认的天梯提交为 V107，编号 41902515。[V108 发布记录](research/v51_spar/results/v108-release.json) · [V107 平台回执](research/v51_spar/results/v107-ladder-receipt.json)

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
