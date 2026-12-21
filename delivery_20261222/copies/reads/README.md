# C2：同一次开机内的副本读取（2026-12-22 02:09–02:13 +08:00）

`boot_id b0ba8bdc-2c46-4844-97f8-1f78af736e72`，全程只输出 `apuf_lanes`。顺序：冻结 bitstream 对 K 读 9 遍；然后依次加载 copy1、copy2、copy3，各自对 K 读 9 遍、对挑战集 X（100000 条）读 1 遍；最后重新加载冻结 bitstream。

| 组 | bitstream | 形状 | XADC（读前 → 读后） | 读一遍的时间 |
|---|---|---|---|---|
| `frozen_K` | 冻结 | (9, 4096, 4) | 56.84 → 56.97 °C | K 约 0.54 s |
| `copy1_K` / `copy1_X` | copy1（dY = +50） | (9, 4096, 4) / (100000, 4) | 57.09 → 56.60 / 56.97 → 56.97 °C | K 约 0.53 s / X 约 11.9 s |
| `copy2_K` / `copy2_X` | copy2（dY = −15） | 同上 | 57.21 → 56.84 / 57.21 → 56.84 °C | 同上 |
| `copy3_K` / `copy3_X` | copy3（dY = +60） | 同上 | 57.21 → 56.97 / 56.97 → 56.97 °C | 同上 |

- 数组是板上 `zybo_board.py read` 存下的原始 lane 字节（服务 5 字节记录的前 4 个，按 lane 顺序），逐字节拷回；X 的 (1, N, 4) 去掉了长度为 1 的重复轴，数值不变。没有做任何后处理（`meta.json` 的 `array_values_sha256` 是 int8 数组字节的 SHA-256，板上和交付里相同）。
- 读数经冻结研究服务（`puf_server_apuf_ff_20260917.py`，SHA-256 `a057df2c…c1c5`）在环回口 3040 上取得；服务每次从对应的 `.bit` 配置 PL 后启动，`meta.json` 记录了服务的命令行和允许列表核对。
- 三个副本的 bitstream 都能经板上的 FPGA Manager 加载，PL 状态为 `operating`。
- 每组读数前后各一次 XADC 读数都在 `meta.json` 的 `groups[].reads[]` 里；主机侧的起止时间（UTC）也在。
- 这一轮之前有一次失败的尝试（02:02，`logs/boards/run_status.json` 的 `history` 里 `ok: false` 的那条）：上一批的 `zybo_board.py` 在 `snapshot()` 里提前返回，没有带上 bitstream 信息，C2 的检查在第一次读数之前就停了，**没有产生任何读数**；修复后（见 `zybo/tools/README.md`）重新上传并重跑，才有上面的数据。
