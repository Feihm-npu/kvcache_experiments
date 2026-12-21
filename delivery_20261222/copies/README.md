# copies：C1 的产物不在这里

C1（checkpoint 核对、偏移扫描、三个同布局副本的 bitstream、单元位置表和延迟表）已在 `delivery_20261204/copies/build/` 交付，本批没有改动，也没有复制过来。

本批只是**使用**那三个副本（C2 的读取、C3 的登记）：`zybo/tools/req1126_board.py --copies-dir ../delivery_20261204/copies/build` 从那里读 `<副本名>.bit`，每次加载前按允许列表核对整个文件的 SHA-256（`44400f5f…c0c8`、`4f842193…bbb5`、`84c1c4a6…5ab6`），板上也核对了同一组值（`logs/boards/prep/`）。

| 文件 | 条目 | 内容 |
|---|---|---|
| `reads/frozen_K_apuf_lanes.npy` | C2 | int8 (9, 4096, 4)，冻结 bitstream，K 读 9 遍 |
| `reads/<副本名>_K_apuf_lanes.npy` | C2 | int8 (9, 4096, 4)，每个副本对 K 读 9 遍 |
| `reads/<副本名>_X_apuf_lanes.npy` | C2 | int8 (100000, 4)，每个副本对挑战集 X 每条读 1 遍 |
| `reads/meta.json` | C2 | 每组读数的 bitstream SHA-256、XADC 温度、`boot_id`、时间、服务命令行 |
| `enrollment_copy1.json` | C3 | 副本 1 的登记，`device_id 210251A08870-copy1`，参数同 Z4；SHA-256 `eec6e0c66f8511ab85d722b6d6e051bd694468614f42ed1474899d4bc56317e9` |
