# C1：同布局副本（构建机，Vivado 2025.2，2026-12-04 至 2026-12-08）

## 结论

1. **checkpoint 核对通过**：0917 的 routed checkpoint 重新生成的 bitstream，配置数据（2,083,740 字节）与冻结 bitstream 逐字节相同，SHA-256 都是 `40d3278c…7f83c`；两个文件只在头部的日期、时间上差 8 个字节。
2. **搬移范围**：需求列出的单元和网，加上同一层级里需求没有点名、但不搬就不是纯粹平移的几样：每条 lane 末级的两个 LUT1（`top_p_inst`、`bot_p_inst`）和它们的网 `top_final`、`bot_final`（即"末级到仲裁器数据端和时钟端的两条"），以及 launch 网的第 9 个负载 `oi_launch_r_i_1`。共 534 个单元、529 条网、3,141 个布线节点。
3. **合法偏移有 30 个**：dX 只能是 0；dY = −15 和 34 到 62。dY = 15 到 33 不行：搬过去之后原来的布线串有一部分无法原样重放。需求预期的"一个时钟区域的高度（50 行）"在其中。
4. **副本 3 个**：copy1 (0,+50)、copy2 (0,−15)、copy3 (0,+60)，选择规则见第 4 节。每个副本里，534 个单元的 site、BEL 和引脚对应，529 条网的布线串和 3,141 个布线节点，都是原设计的精确平移并已固定；190 个布线 tile 类型全部相同；与原位置的 slice 不重叠；整个设计没有未布线的网。
5. **延迟表并不逐行相同**，这是本部分最主要的偏差：
   - 单元的输入脚到输出脚的单元延迟（1,566 行）：copy1 与原设计逐行相同、copy2 与原设计逐行相同、copy3 与原设计逐行相同。
   - 30 条时序检查弧（寄存器输入脚之间的 setup/hold 等，不属于需求要的"输入脚到输出脚"）里，每个副本都有 2 条不同：launch 寄存器的 recovery 和 removal，因为它的复位网在搬移范围之外、被重新布线。
   - 布线延迟（1,049 行）：copy1 有 26 行、copy2 有 48 行、copy3 有 66 行，变化在 −0.241 到 −0.026 ns 之间。原因是 Vivado 的器件时序模型里，同一类连线在不同位置上的延迟并不相同，哪一些网会变取决于副本落在哪一带（第 7 节有隔离实验）。
   - 对仲裁器的影响：每条 lane 的"上路减下路"到达时间差，在 copy1 里变化 +232/−3/+11/−2 ps（lane 0 到 3）、copy2 里变化 −51/−85/+13/+89 ps（lane 0 到 3）、copy3 里变化 +181/−88/+24/+87 ps（lane 0 到 3）。同一型号的另一块芯片上这个差值本来就会变，副本能不能当作"另一块芯片"，要看你们的判断；数都列在第 7.2 节。


## 1. 核对 checkpoint（C1.1）

`checkpoint/checkpoint_verify.json`（`checkpoint_verify.py` 逐字节比较；`verify.tcl` 是生成 bitstream 的脚本，`verify_vivado.log` 是它的输出）：

| 项 | 值 |
|---|---|
| routed checkpoint | `build_ff/puf_variants/puf_variants.runs/impl_1/system_wrapper_routed.dcp`，1,950,993 字节，SHA-256 `4bb026dc7325669595fda9d647fe87becaa1adbeb8da4709e591b7e968454ec5` |
| 构建脚本 `build_ff.tcl` | `fpga/bd/build_ff.tcl`，SHA-256 `114b786a…ca069`，与需求一致 |
| 工具 | Vivado 2025.2，`xc7z010clg400-1`，设计里 4,320 个单元、10,717 条网 |
| 冻结 bitstream 的配置数据 | 偏移 126 起 2,083,740 字节，SHA-256 `40d3278c02a49e490fe68d6e2d551dc6e1c33e46d0d909bd494d469541d7f83c` |
| 重新生成的配置数据 | 同上，逐字节相同 |
| 两个 `.bit` 文件 | 大小相同；只在偏移 103 到 118（日期、时间）不同；设计名、器件、`SW_CRC` 相同 |

`checkpoint/regen_from_routed_dcp.bit` 是重新生成的文件，可以不靠 Vivado 复核。

## 2. 搬移范围

层次 `system_i/puf_flam_top/inst/`：

| 类别 | 内容 | 数量 |
|---|---|---|
| 单元 | 四个 `g_oi_apuf[j].u_oi_core`（j = 0–3）里的 `u_launch_top`、`u_launch_bot`、64 级 `u_top_mux` 和 `u_bot_mux`、`q_reg`，以及 `top_p_inst`、`bot_p_inst`；顶层的 `oi_launch_r_reg`、`oi_launch_r_i_1` | 534 |
| 网 | 每个 lane 的 `top_p`、`bot_p`（各 64 条）、`top_final`、`bot_final`；`oi_launch_r_reg` 的输出网 `oi_launch_r_reg_n_0` | 529 |

需求的范围表没有点名的三样，理由如下，请确认：

- `top_p_inst`、`bot_p_inst`（LUT1）和 `top_final`、`bot_final`：末级 mux 的输出先经过这两个 LUT1 再到仲裁器 `q_reg` 的 D 和 C，所以"末级到仲裁器数据端和时钟端的两条"在网表里就是 `top_final`、`bot_final`，它们在 `u_oi_core` 之内。
- `oi_launch_r_i_1`（LUT5）：launch 网有 9 个叶子负载，需求列了 8 个（两个 launch LUT1 × 4 条 lane）；第 9 个是顶层的这个 LUT5。把它一起搬，launch 网才是整网的平移；不搬的话它的分支要重新布线，而且可能与副本的 slice 冲突。

单元位置表在 `tables/orig/orig_cells.tsv` 和 `tables/<副本>/<副本>_cells.tsv`。

## 3. 合法偏移

三个阶段，脚本和完整输出都在 `offsets/`：

| 阶段 | 检查什么 | 范围 | 结果 |
|---|---|---|---|
| 1 `scan_offsets.py` | 每个单元的 site 平移后存在、类型相同（SLICEL/SLICEM）、所在 tile 类型相同；每条布线节点所在的 tile 平移后类型相同；副本的 slice 与原位置不重叠 | dX −31…43、dY −37…82，共 9,000 个 | 48 个通过，dX 全是 0：dY = −15、15…62（去掉重叠的 16） |
| 2 `phase2_wires.tcl` | 搬移网的每一根连线在平移后的 tile 里存在 | 这 48 个 | 全部存在 |
| 3 `run_scan.sh`（`scan_build.tcl`） | 真正做一遍：带着 BEL 和锁定的引脚搬单元，重放原来的布线串，其余逻辑布局布线，再逐项核对 | 这 48 个 | 30 个通过（`VERIFY PASS`）：dY = −15、34…62；18 个失败（dY = 15…33），失败原因都是"原来的布线串有 1 到 17 条无法重放" |

汇总在 `offsets/build_scan.json`，每个候选的构建日志在 `offsets/scan/dy_<dY>/`。所以"只有一个合法偏移"的说法不成立：带 HCLK 行的时钟区域之上还有一大片可以放。

## 4. 副本的选择

需求允许最多 3 个。对全部 30 个合法偏移都做了完整构建和延迟表（`offsets/run_cands.sh`），然后按延迟表与原设计的差别从小到大排名（`scripts/select_copies.py`）：先比输入脚到输出脚的单元延迟有多少行不同，再比布线延迟有多少行不同，再比网内各负载延迟变化不一致的网的数量，再比时序检查弧，最后看离 +50 的远近。取前三名。

没有选中的偏移保留延迟表（`offsets/candidates/`）和构建日志，没有交付它们的 bitstream。全部数字在 `offsets/delay_deviation.json`。

| 排名 | 偏移 | 输入到输出的单元延迟不同的行 | 布线延迟不同的行 | 网内延迟变化不一致的网 | 时序检查弧不同的行 | lane 上下路时间差的最大变化 (ps) | 交付为 |
|---|---|---|---|---|---|---|---|
| 1 | (0,+50) | 0 | 26 | 1 | 2 | 232 | copy1 |
| 2 | (0,−15) | 0 | 48 | 11 | 2 | 89 | copy2 |
| 3 | (0,+60) | 0 | 66 | 12 | 2 | 181 | copy3 |
| 4 | (0,+37) | 0 | 66 | 12 | 2 | 181 | — |
| 5 | (0,+35) | 0 | 66 | 12 | 2 | 181 | — |
| 6 | (0,+38) | 0 | 69 | 12 | 2 | 181 | — |
| 7 | (0,+39) | 0 | 77 | 12 | 2 | 153 | — |
| 8 | (0,+41) | 0 | 81 | 14 | 2 | 182 | — |
| 9 | (0,+42) | 0 | 82 | 15 | 2 | 182 | — |
| 10 | (0,+44) | 0 | 83 | 14 | 2 | 207 | — |
| 11 | (0,+45) | 0 | 84 | 15 | 2 | 177 | — |
| 12 | (0,+43) | 0 | 86 | 12 | 2 | 182 | — |
| 13 | (0,+48) | 0 | 86 | 13 | 2 | 134 | — |
| 14 | (0,+47) | 0 | 89 | 16 | 2 | 174 | — |
| 15 | (0,+57) | 0 | 93 | 15 | 2 | 181 | — |
| 16 | (0,+54) | 0 | 120 | 16 | 2 | 331 | — |
| 17 | (0,+51) | 0 | 121 | 17 | 2 | 128 | — |
| 18 | (0,+52) | 0 | 144 | 17 | 2 | 207 | — |
| 19 | (0,+36) | 8 | 66 | 12 | 2 | 181 | — |
| 20 | (0,+34) | 8 | 66 | 12 | 2 | 181 | — |
| 21 | (0,+49) | 8 | 70 | 8 | 2 | 240 | — |
| 22 | (0,+58) | 8 | 71 | 12 | 2 | 181 | — |
| 23 | (0,+53) | 8 | 106 | 15 | 2 | 204 | — |
| 24 | (0,+55) | 8 | 118 | 14 | 2 | 115 | — |
| 25 | (0,+56) | 8 | 121 | 17 | 2 | 294 | — |
| 26 | (0,+61) | 16 | 66 | 12 | 2 | 181 | — |
| 27 | (0,+40) | 16 | 81 | 14 | 2 | 183 | — |
| 28 | (0,+62) | 32 | 66 | 12 | 2 | 181 | — |
| 29 | (0,+59) | 40 | 66 | 12 | 2 | 181 | — |
| 30 | (0,+46) | 40 | 86 | 13 | 2 | 156 | — |

排名只看延迟表里有多少行不同。最后一列"每条 lane 上下路时间差的变化"（第 7.2 节）没有参与排名，但它更接近仲裁器真正比较的量：按它排，(0,−15) 最小（89 ps），(0,+54) 最大（331 ps）。如果你们更看重这个量，可以用同一套脚本另选；未选中的偏移需要重新生成并交付 bitstream。

## 5. 每个副本

`copies.json` 是登记表（`make_copies_json.py` 生成），由它核对三处允许列表（`module_core.py`、`zybo_board.py`、`req1126_board.py`）。SHA-256 都是整个 `.bit` 文件的：

| 副本 | 偏移 | bitstream | SHA-256（文件） | 配置数据的 SHA-256 | routed checkpoint 的 SHA-256 |
|---|---|---|---|---|---|
| copy1 | (+0,+50) | `copy1/copy1.bit` | `44400f5ffb620c4cbf1abe43be44004fd64ff08cc542f91bca097330011ec0c8` | `04f0ebf808594c98baf3044a425bd729ffd83aa8570eb50f30e975ae99be2c0e` | `5c3acce408cc501d0cc1a537ae8503febaee58d70185b7bd6fcc9273e8e5e035` |
| copy2 | (+0,−15) | `copy2/copy2.bit` | `4f84219312927ca591af72de85a0f6e1f12ba22bc1ee4a65e2374eb349bcbbb5` | `40b3df51845c978bdcd95e5f66de8a55d640f5c70e6659a93a120d0cd459ff9c` | `9ff6b96da2f294c7e0c3854b9de16394aa614d8f9b61c88c38f3091d24602c66` |
| copy3 | (+0,+60) | `copy3/copy3.bit` | `84c1c4a6f79a76e076413fdb33c46694cf6bdbe4c6fe132d93053e82aa8b5ab6` | `52cb2ae622ac1bb1a8229c2ff7eca54498e4aa6df95139c6d5663e3f570540b8` | `44d12b211a79ae2822dd9b2737c4636f30cd6ce24974f956c3acc622eff6e4a8` |

构建：`scripts/build_copy.tcl`（`vivado -mode batch -source build_copy.tcl -tclargs <routed.dcp> <outdir> <名字> <dY>`）。每个副本目录里有 `build_log.txt`（核对结果）、`<名字>_drc.rpt`、`<名字>_timing_summary.rpt`（DRC 与原设计相同：PDRC-153、PLHOLDVIO-2 各 19 条和 RTSTAT-10 1 条，都是 0917 设计已有的；时序报告里各有一条 PUF 调试路径 `launch_r_reg/C → r_data_reg/D` 不满足，原设计也有）、`<名字>_slice_footprint.txt`、`<名字>_all_route_status.tsv`、Vivado 的日志和 journal。

## 6. 表和逐行比较

`tables/orig/` 是原设计，`tables/<副本>/` 是副本，由 `scripts/extract_tables.tcl` 从各自的 routed checkpoint 导出。`tables/comparison.json` 是 `scripts/compare_tables.py` 的逐行比较结果。

| 文件 | 列 |
|---|---|
| `<前缀>_cells.tsv` | 单元、参考名、site（LOC）、BEL、tile、引脚对应（`参考引脚=方向:site 引脚`，逗号分隔） |
| `<前缀>_nets.tsv` | 网、引脚、ROUTE 串、ROUTE_STATUS、IS_ROUTE_FIXED |
| `<前缀>_nodes.tsv` | 网、布线节点（`TILE_XxYy/连线`）、代价类型 |
| `<前缀>_tiles.tsv` | 布线节点所在的 tile、类型（190 行） |
| `<前缀>_net_delays.tsv` | 网、驱动脚、负载脚、角、类型、慢角最大的布线延迟（ns） |
| `<前缀>_cell_delays.tsv` | 单元、输入脚、输出脚、弧的类型、慢角最大的上升和下降延迟（ns） |

布线延迟的取法：对搬移网里的每一对驱动脚到负载脚，加一条只看数据通路的 `set_max_delay -datapath_only`，取这条路径的 `DATAPATH_NET_DELAY`，所以只有这一段布线。单元延迟取 `get_timing_arcs` 的 `DELAY_SLOW_MAX_RISE/FALL`。

逐行比较（副本按偏移平移后与原设计比）：

| 项 | copy1 | copy2 | copy3 |
|---|---|---|---||
| 单元位置表（534 行）：site 平移、BEL、tile 类型、引脚对应 | 全部相同 | 全部相同 | 全部相同 |
| 网（529 行）：引脚、ROUTE 串、状态 | 全部相同 | 全部相同 | 全部相同 |
| 布线节点（3,141 个） | 精确平移 | 精确平移 | 精确平移 |
| 布线 tile（190 个）的类型 | 全部相同 | 全部相同 | 全部相同 |
| 路由固定标记 | 525 条固定 | 525 条固定 | 525 条固定（原设计 0 条固定） |
| 单元延迟，输入脚到输出脚（1,566 行） | 0 行不同 | 0 行不同 | 0 行不同 |
| 时序检查弧（30 行） | 2 行不同 | 2 行不同 | 2 行不同 |
| 布线延迟（1,049 行，其中 4 行没有时序路径、4 行是片内 0 延迟） | 26 行不同 | 48 行不同 | 66 行不同 |

## 7. 延迟的差别

### 7.1 布线延迟

每个副本里，同一条网对各个负载的延迟变化多半是一个常数。按网列出（ns，副本减原设计；完整的行在 `tables/comparison.json`）：

**copy1（26 行，10 条网）**

| 网 | 各负载的变化 (ns) |
|---|---|
| `g_oi_apuf[0].u_oi_core/bot_p[11]` | I0 −0.241，I1 −0.241 |
| `g_oi_apuf[0].u_oi_core/bot_p[12]` | I0 −0.116，I1 −0.116 |
| `g_oi_apuf[0].u_oi_core/top_p[12]` | I1 −0.125，I0 −0.125 |
| `g_oi_apuf[1].u_oi_core/bot_p[15]` | I0 −0.118，I1 −0.118 |
| `g_oi_apuf[1].u_oi_core/top_p[15]` | I1 −0.128，I0 −0.121 |
| `g_oi_apuf[2].u_oi_core/bot_p[15]` | I0 −0.127，I1 −0.127 |
| `g_oi_apuf[2].u_oi_core/top_p[15]` | I1 −0.116，I0 −0.116 |
| `g_oi_apuf[3].u_oi_core/bot_p[15]` | I0 −0.116，I1 −0.116 |
| `g_oi_apuf[3].u_oi_core/top_p[15]` | I1 −0.118，I0 −0.118 |
| `oi_launch_r_reg_n_0` | I0 −0.117，I0 −0.117，I0 −0.117，I0 −0.117，I0 −0.117，I0 −0.117，I0 −0.117，I0 −0.117 |

**copy2（48 行，23 条网）**

| 网 | 各负载的变化 (ns) |
|---|---|
| `g_oi_apuf[0].u_oi_core/bot_p[1]` | I0 −0.030，I1 −0.032 |
| `g_oi_apuf[0].u_oi_core/bot_p[45]` | I0 −0.027 |
| `g_oi_apuf[0].u_oi_core/bot_p[47]` | I0 −0.026，I1 −0.026 |
| `g_oi_apuf[0].u_oi_core/top_p[1]` | I1 −0.030，I0 −0.031 |
| `g_oi_apuf[0].u_oi_core/top_p[45]` | I1 −0.032，I0 −0.059 |
| `g_oi_apuf[0].u_oi_core/top_p[46]` | I1 −0.027，I0 −0.044 |
| `g_oi_apuf[1].u_oi_core/bot_p[46]` | I0 −0.028，I1 −0.028 |
| `g_oi_apuf[1].u_oi_core/top_p[0]` | I1 −0.027，I0 −0.027 |
| `g_oi_apuf[1].u_oi_core/top_p[44]` | I1 −0.056，I0 −0.056 |
| `g_oi_apuf[1].u_oi_core/top_p[46]` | I1 −0.055，I0 −0.030 |
| `g_oi_apuf[2].u_oi_core/bot_p[0]` | I0 −0.059，I1 −0.056 |
| `g_oi_apuf[2].u_oi_core/bot_p[1]` | I1 −0.060 |
| `g_oi_apuf[2].u_oi_core/bot_p[2]` | I0 −0.027，I1 −0.027 |
| `g_oi_apuf[2].u_oi_core/bot_p[46]` | I0 −0.031，I1 −0.030 |
| `g_oi_apuf[2].u_oi_core/bot_p[6]` | I0 −0.044，I1 −0.044 |
| `g_oi_apuf[2].u_oi_core/top_p[0]` | I1 −0.058，I0 −0.055 |
| `g_oi_apuf[2].u_oi_core/top_p[1]` | I1 −0.027 |
| `g_oi_apuf[2].u_oi_core/top_p[3]` | I1 −0.065，I0 −0.065 |
| `g_oi_apuf[2].u_oi_core/top_p[46]` | I1 −0.028，I0 −0.028 |
| `g_oi_apuf[3].u_oi_core/bot_p[45]` | I0 −0.086，I1 −0.032 |
| `g_oi_apuf[3].u_oi_core/bot_p[46]` | I0 −0.030，I1 −0.031 |
| `g_oi_apuf[3].u_oi_core/top_p[45]` | I0 −0.027 |
| `oi_launch_r_reg_n_0` | I0 −0.058，I0 −0.058，I0 −0.029，I0 −0.029，I0 −0.067，I0 −0.067，I0 −0.029，I0 −0.029 |

**copy3（66 行，32 条网）**

| 网 | 各负载的变化 (ns) |
|---|---|
| `g_oi_apuf[0].u_oi_core/bot_p[11]` | I0 −0.241，I1 −0.241 |
| `g_oi_apuf[0].u_oi_core/bot_p[12]` | I0 −0.116，I1 −0.116 |
| `g_oi_apuf[0].u_oi_core/bot_p[1]` | I0 −0.030，I1 −0.032 |
| `g_oi_apuf[0].u_oi_core/bot_p[45]` | I0 −0.027 |
| `g_oi_apuf[0].u_oi_core/bot_p[47]` | I0 −0.026，I1 −0.026 |
| `g_oi_apuf[0].u_oi_core/top_p[12]` | I1 −0.125，I0 −0.125 |
| `g_oi_apuf[0].u_oi_core/top_p[1]` | I1 −0.030，I0 −0.031 |
| `g_oi_apuf[0].u_oi_core/top_p[45]` | I1 −0.032，I0 −0.059 |
| `g_oi_apuf[0].u_oi_core/top_p[46]` | I1 −0.027，I0 −0.044 |
| `g_oi_apuf[1].u_oi_core/bot_p[15]` | I0 −0.118，I1 −0.118 |
| `g_oi_apuf[1].u_oi_core/bot_p[46]` | I0 −0.028，I1 −0.028 |
| `g_oi_apuf[1].u_oi_core/top_p[0]` | I1 −0.027，I0 −0.027 |
| `g_oi_apuf[1].u_oi_core/top_p[15]` | I1 −0.128，I0 −0.121 |
| `g_oi_apuf[1].u_oi_core/top_p[44]` | I1 −0.056，I0 −0.056 |
| `g_oi_apuf[1].u_oi_core/top_p[46]` | I1 −0.055，I0 −0.030 |
| `g_oi_apuf[2].u_oi_core/bot_p[0]` | I0 −0.059，I1 −0.056 |
| `g_oi_apuf[2].u_oi_core/bot_p[15]` | I0 −0.127，I1 −0.127 |
| `g_oi_apuf[2].u_oi_core/bot_p[1]` | I1 −0.060 |
| `g_oi_apuf[2].u_oi_core/bot_p[2]` | I0 −0.027，I1 −0.027 |
| `g_oi_apuf[2].u_oi_core/bot_p[46]` | I0 −0.031，I1 −0.030 |
| `g_oi_apuf[2].u_oi_core/bot_p[6]` | I0 −0.044，I1 −0.044 |
| `g_oi_apuf[2].u_oi_core/top_p[0]` | I1 −0.058，I0 −0.055 |
| `g_oi_apuf[2].u_oi_core/top_p[15]` | I1 −0.116，I0 −0.116 |
| `g_oi_apuf[2].u_oi_core/top_p[1]` | I1 −0.027 |
| `g_oi_apuf[2].u_oi_core/top_p[3]` | I1 −0.065，I0 −0.065 |
| `g_oi_apuf[2].u_oi_core/top_p[46]` | I1 −0.028，I0 −0.028 |
| `g_oi_apuf[3].u_oi_core/bot_p[15]` | I0 −0.116，I1 −0.116 |
| `g_oi_apuf[3].u_oi_core/bot_p[45]` | I0 −0.086，I1 −0.032 |
| `g_oi_apuf[3].u_oi_core/bot_p[46]` | I0 −0.030，I1 −0.031 |
| `g_oi_apuf[3].u_oi_core/top_p[15]` | I1 −0.118，I0 −0.118 |
| `g_oi_apuf[3].u_oi_core/top_p[45]` | I0 −0.027 |
| `oi_launch_r_reg_n_0` | I0 −0.175，I0 −0.175，I0 −0.146，I0 −0.146，I0 −0.184，I0 −0.184，I0 −0.146，I0 −0.146 |

哪一些网变了，取决于副本落在哪一带：

| 副本 | 跨 X9/X10 列的网（原位置在 tile 行 17–20） | 其余网（原位置在 tile 行 22–26；第 0、1、2、3、6、44、45、46、47 级） | launch 网的长线 |
|---|---|---|---|
| copy1 (0,+50) | 9 条，−0.241 到 −0.116 | 不变 | 1 条，−0.117 到 −0.117 |
| copy2 (0,−15) | 不变 | 22 条，−0.086 到 −0.026 | 1 条，−0.067 到 −0.029 |
| copy3 (0,+60) | 9 条，−0.241 到 −0.116 | 22 条，−0.086 到 −0.026 | 1 条，−0.184 到 −0.146 |

原因不是布线变了（布线节点是精确平移的），也不是串扰或周围逻辑的重新布线。`delay_difference/` 里的隔离实验是在 copy1 上做的：

- 把搬移范围以外的所有网都拆掉布线、重新打开 checkpoint 再算，这些延迟一个数都不变（`si_test5.txt`）；再把别的搬移网也拆掉，整块芯片上只剩 3 条有布线的网，还是不变（`si_test7*.out`）。
- 在原位置上把其余逻辑重新布局布线一遍，原设计的这些延迟也不变（`../logs/c1/replica0/`）。
- copy1 里的差别全部落在跨 X9 和 X10 这对 tile 列的连线上，加上 launch 网的长线；不跨这对列的网一行都不差（`compare_summary.txt` 末尾的分离检查：9 条跨的网全差，515 条不跨的全同）。`bot_p[11]` 跨了两次，差值正好是别人的两倍（−0.241 对 −0.116 到 −0.128）。
- 搬移前后这些 tile 的类型相同；附近只有占位用的 `NULL/PCIE_NULL` 和 `PSS` 小 tile 在行分布上不同（`tile_rows.tsv`、`device_rows.tsv`）。

所以这是 Vivado 2025.2 器件时序模型里连线延迟随位置的变化，不是这次搬移引入的；原设计自己的这些行是"在 Y17 到 Y37 这一带"的值。哪一类连线为什么随位置变，我没有查到器件数据层面的原因。

### 7.2 对仲裁器的影响

仲裁器比较的是每条 lane 上路和下路的到达时间。`scripts/delay_deviation.py` 算了两件事：launch 信号到 `u_launch_top` 和 `u_launch_bot` 的延迟差的变化，以及 64 级里每一级"上路到自己的 mux 的 I0"减"下路到自己的 mux 的 I0"的变化之和。合计如下（ps，正数表示上路相对变慢）：

| lane | copy1 | copy2 | copy3 |
|---|---|---|---|
| 0 | +232（最大单级 +241） | −51（最大单级 +44） | +181（最大单级 +241） |
| 1 | −3（最大单级 +3） | −85（最大单级 +56） | −88（最大单级 +56） |
| 2 | +11（最大单级 +11） | +13（最大单级 +65） | +24（最大单级 +65） |
| 3 | −2（最大单级 +2） | +89（最大单级 +59） | +87（最大单级 +59） |

这些数和同一块芯片一次上电到另一次上电的变化相比大不大，要看 Z2 的数据；这里只是把模型给的数列出来。

### 7.3 单元延迟

- copy1：输入脚到输出脚的 1,566 行与原设计逐行相同。
- copy2：输入脚到输出脚的 1,566 行与原设计逐行相同。
- copy3：输入脚到输出脚的 1,566 行与原设计逐行相同。

- 时序检查弧：每个副本都是 `oi_launch_r_reg` 的 C 对 R 两条不同（removal：原 -0.206，copy1 -0.185，copy2 -0.188，copy3 -0.020；recovery：原 0.660，copy1 0.632，copy2 0.637，copy3 0.429）。R 由搬移范围以外的复位网 `b_valid_i_1_n_0` 驱动，那条网被重新布线（`delay_difference/slews_*.txt`）。它们不是输入脚到输出脚的延迟。
## 8. 复现

```bash
source /home/fei-zl-share/tools/2025.2/2025.2/Vivado/settings64.sh
DCP=build_ff/puf_variants/puf_variants.runs/impl_1/system_wrapper_routed.dcp
W=/tmp/opencode/c1/work          # 构建目录；交付里只放结果
mkdir -p $W/tables

# 1. 核对 checkpoint
vivado -mode batch -source checkpoint/verify.tcl                        # 写 $W/regen_from_routed_dcp.bit
python3 checkpoint/checkpoint_verify.py --frozen <冻结.bit> --regen $W/regen_from_routed_dcp.bit --routed-dcp $DCP \
    --build-script fpga/bd/build_ff.tcl --vivado-log checkpoint/verify_vivado.log --out checkpoint/checkpoint_verify.json

# 3. 合法偏移：三个阶段
vivado -mode batch -source offsets/export_sites.tcl -tclargs $DCP offsets
python3 offsets/scan_offsets.py
vivado -mode batch -source offsets/phase2_wires.tcl -tclargs $DCP offsets/moved_nodes.tsv offsets/phase1_dy.txt offsets/phase2_wires.tsv
offsets/run_scan.sh && python3 offsets/summarize_scan.py --scan-dir offsets/scan --out offsets/build_scan.json

# 4. 每个合法偏移的完整构建和延迟表，然后排名、选择
offsets/run_cands.sh
python3 scripts/delay_deviation.py --orig tables/orig --candidate copy1=0,50=tables/copy1 --candidate copy2=0,-15=tables/copy2 \
    --candidate copy3=0,60=tables/copy3 $(for dy in $(seq 34 61); do [ $dy -ne 50 ] && [ $dy -ne 60 ] && echo "--candidate c$dy=0,$dy=$W/cand/tables"; done) \
    --candidate c62=0,62=$W/tables --out offsets/delay_deviation.json
python3 scripts/select_copies.py --deviation offsets/delay_deviation.json --scan offsets/build_scan.json --out offsets/selection.json

# 5. 三个副本：构建、导出表、安装到交付目录（文件只拷贝，不改写）
vivado -mode batch -source scripts/build_copy.tcl -tclargs $DCP $W/copy1 copy1 50
vivado -mode batch -source scripts/build_copy.tcl -tclargs $DCP $W/copy2 copy2 -15
vivado -mode batch -source scripts/build_copy.tcl -tclargs $DCP $W/cand/dy_60 c60 60
for n in copy1 copy2 copy3; do vivado -mode batch -source scripts/extract_tables.tcl -tclargs $W/$n/${n}_routed.dcp $W/tables $n; done
vivado -mode batch -source scripts/extract_tables.tcl -tclargs $DCP $W/tables orig
python3 scripts/install_copies.py --build . --selection offsets/selection.json --source=50=$W/copy1:copy1:$W/tables \
    --source=-15=$W/copy2:copy2:$W/tables --source=60=$W/cand/dy_60:c60:$W/cand/tables
python3 scripts/compare_tables.py --orig tables/orig --copy copy1=0,50=tables/copy1 --copy copy2=0,-15=tables/copy2 \
    --copy copy3=0,60=tables/copy3 --out tables/comparison.json
python3 scripts/make_copies_json.py --build . --scan offsets/build_scan.json --selection offsets/selection.json --out copies.json
python3 scripts/fill_readme.py --build .
```

`offsets/run_cands.sh` 是实际跑过的脚本：它处理 dY = 34 到 61 里除 50 以外的 27 个；−15、50、62 是之前单独构建的。

## 9. 没有做的

副本 bitstream 还没有在板子上加载过（板 1 断电）。加载它用的是板上已有的冻结研究固件 `puf_server.py`（它接受 `--bit` 指定的文件）。副本的 `.bit` 文件头与冻结 bitstream 结构相同（设计名含 `SW_CRC`、器件、日期、时间，然后是长度字段），只有生成时间不同；三个副本的头部字段记录在 `copies.json`。
