# 工具演练：power_cycle_campaign.py 的 `--steps rehearsal`，**这不是 Z2 的数据**

2026-12-22 02:36–02:39 +08:00，同一次开机（`boot_id b0ba8bdc-2c46-4844-97f8-1f78af736e72`），没有断电。演练的是每一轮真断电之后要走的路径（停研究服务 → 工具从冻结 bitstream 配置 PL 并启动冻结研究服务 → 对 K 读一遍 → 拷回），以及"没有断电的一轮必须被判为无效"。Z2 仍标为 blocked。

三次尝试：

| 文件 | 结果 |
|---|---|
| `console_attempt1_k_path_bug.log` | **发现一个缺陷**：工具到 `<工作目录>/challenges_K.npy` 读 K，而板上 K 在 `<工作目录>/module/challenges_K.npy`（`req1126_board.py prep` 放的位置）。如果直接做 40 轮，每一轮都会在读 K 时失败、全部无效。已修（`K_FILE`），并加了一项 PC 测试核对它和 `req1126_board.K_REMOTE` 一致 |
| `console_attempt2_existing_output_dir.log` | 修好路径后再跑：前一段（没有断电的一轮被拒；停服务、重启、核对）都过了，但 `zybo_board.py read` 拒绝已存在的输出目录（上一次失败留下的空目录）。已修：读之前先删掉输出目录 |
| `console_attempt3_ok.log`、`power_cycle/room/` | 全部走通：`rehearsal.json` 里 `A_round_without_outage` = refused，`B_post_power_up_path` 的 `frozen_service_running` = true、`read_complete` = true，数组 (1, 4096, 4) × 2 个 family，XADC 约 56.2–56.4 °C。`rounds/boot_rehearsal/` 是这一次读数的原始文件（同一次开机，不是 Z2 数据） |

演练结束时板子上是冻结 bitstream 加冻结研究服务（工具自己启动的），正好是 Z2 开始前要求的状态。
