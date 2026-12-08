# C1：同布局副本（构建机，Vivado 2025.2，2026-12-04 至 2026-12-08）

## 结论

1. **checkpoint 核对通过**：0917 的 routed checkpoint 重新生成的 bitstream，配置数据（2,083,740 字节）与冻结 bitstream 逐字节相同，SHA-256 都是 `40d3278c…7f83c`；两个文件只在头部的日期、时间上差 8 个字节。
2. **搬移范围**：需求列出的单元和网，加上同一层级里需求没有点名、但不搬就不是纯粹平移的几样：每条 lane 末级的两个 LUT1（`top_p_inst`、`bot_p_inst`）和它们的网 `top_final`、`bot_final`（即"末级到仲裁器数据端和时钟端的两条"），以及 launch 网的第 9 个负载 `oi_launch_r_i_1`。共 534 个单元、529 条网、3,141 个布线节点。
3. **合法偏移有 30 个**：dX 只能是 0；dY = −15 和 34 到 62。dY = 15 到 33 不行：搬过去之后原来的布线串有一部分无法原样重放。需求预期的"一个时钟区域的高度（50 行）"在其中。
4. **副本 3 个**：{COPIES_SHORT}，选择规则见第 4 节。每个副本里，534 个单元的 site、BEL 和引脚对应，529 条网的布线串和 3,141 个布线节点，都是原设计的精确平移并已固定；190 个布线 tile 类型全部相同；与原位置的 slice 不重叠；整个设计没有未布线的网。
5. {BULLET_DELAY}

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

需求允许最多 3 个。{SECTION_4}

## 5. 每个副本

`copies.json` 是登记表（`make_copies_json.py` 生成），由它核对三处允许列表（`module_core.py`、`zybo_board.py`、`req1126_board.py`）。SHA-256 都是整个 `.bit` 文件的：

{COPY_TABLE}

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

| 项 | {TABLE_HEADER} |
|---|{TABLE_RULE}|
| 单元位置表（534 行）：site 平移、BEL、tile 类型、引脚对应 | {EXACT_ROW} |
| 网（529 行）：引脚、ROUTE 串、状态 | {EXACT_ROW} |
| 布线节点（3,141 个） | {NODES_ROW} |
| 布线 tile（190 个）的类型 | {EXACT_ROW} |
| 路由固定标记 | {FIXED_ROW} |
| 单元延迟，输入脚到输出脚（1,566 行） | {ARCS_ROW} |
| 时序检查弧（30 行） | {CHECKS_ROW} |
| 布线延迟（1,049 行，其中 4 行没有时序路径、4 行是片内 0 延迟） | {NETROWS_ROW} |

## 7. 延迟的差别

{SECTION_7}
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
