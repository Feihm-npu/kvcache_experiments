# 硬件实验需求（2026-11-26）：Zybo 板 1 的有人值守采集、同布局副本、根模块部署与绑定测试

> **本需求已结项（2026-12-28）。不再需要任何采集。**
>
> - C1–C3、Z3–Z5 已在 `delivery_20261204` 和 `delivery_20261222` 完成。
> - Z6、Z7 采用 2026-12-22 在登记那次开机里的实板运行：`delivery_20261222/logs/boards/rehearsal_z6_z7_same_boot/`。同开机测量足以支撑结论，不再需要真断电后重测。
> - Z1 不再需要印字标签，Device DNA 已在 2026-12-24 确认不需要。
> - Z2（40 次真断电）、J1（绑定测试）、J2（2K 冷层封装复测）取消。
> - C1 中多搬的三项（`top_p_inst`、`bot_p_inst` 及其网，`oi_launch_r_i_1`）确认无误。
> - 副本的延迟表与原设计有偏差，这些副本照常使用。
> - 板 1 可以停在冻结 bitstream 和研究服务上，也可以断电。
> - 请保留板 1（序列号 `210251A08870`）和构建机上 0917 构建的 Vivado 工程，直到我们另行通知，以备补测。三个副本的 bitstream 和 routed checkpoint 已在 `delivery_20261204/copies/build/` 中，不必另存。

本批只用 Zybo 板 1（序列号 `210251A08870`）。真断电需要有人在场；C1 需要有人在构建机上用 Vivado 处理 0917 的构建结果。硬件方只交原始数据和程序输出，分析由我方完成。

| 部分 | 平台 | 内容 | 依赖 |
|---|---|---|---|
| C | 构建机与板 1 | 同布局副本：把四条 arbiter lane 原样搬到同一芯片的另一位置，作为另一块同型号芯片；副本的读取与登记 | C2、C3 需要 C1 |
| Z | 板 1（XC7Z010-1CLG400） | 板子标识、真断电采集、部署固件的修改、正式登记、标定、解锁耗时、接口关闭 | Z2、Z4–Z7 需要 C1 完成；Z5–Z7 需要 Z3、Z4 |
| J | Jetson Orin NX 与板 1 | 绑定测试；2K 冷层封装复测 | J1 需要 Z3–Z5、C3 |

建议顺序：
1. C1 最先做。C1 完成前，可以做 Z1、J2，以及 Z3 的修改与测试。
2. C1 完成后，把副本 bitstream 加入 Z3 的允许列表并记录 Z3 的最终 SHA-256，再做 Z2、Z4、Z5。
3. 之后做 Z6、Z7、C2、C3，最后做 J1。
4. C1 不可行时停在 C1 并告知我们，Z2、Z4–Z7 等我们答复。

---

## 冻结的输入

| 项 | 文件与 SHA-256 |
|---|---|
| bitstream | `system_wrapper_apuf_ff_20260917.bit`，`224cc1fdd3234b070ef7f6568c21fecf1683cbe45508593597e3e2b1bb7b26dd` |
| bitstream 的构建 | 构建机上 0917 构建的 routed checkpoint `build_ff/puf_variants/puf_variants.runs/impl_1/system_wrapper_routed.dcp`；构建脚本 `build_ff.tcl`，`114b786a4edaaaec03bd94d8643af70df771e699800bf39516d3d4ace8dca069`；Vivado 2025.2 |
| 研究模式固件 | `puf_server.py`，`a057df2c6136e72ed9ae10be55dbcbc2ab12f8a16f15d656e7bc1e17c488c1c5` |
| 挑战集 K | `challenges_K.npy`，int8 (4096, 64)，文件 `00ca5b2ec93521515a05cf88e430c81f2290b826a431fbc7bbe237239a93b2b6`，原始字节 `6743daa679eaf86c3cba25c028728774bcf4a80f214b17d9b9e2e31cec55acd5` |
| 挑战集 X | `challenges.npy`，int8 (100000, 64)，与 K 无重复行，`def29c4141c2760ffcf5ef7ab850f53080de4fd4f2229d6208dc156acd88eace` |
| 根模块固件（修改前） | `module_core.py` `4930783dbb6a0a4cb5c43dc2521cb763d33c3ec9128c484b5e70645b5fc9995b`；`module_serve.py` `955b0f39873cca943a1a414c58589c8fced469d54e574b04be46a2a76c8b837b`；`module_enroll.py` `21bcbe5085228e023e2a9af14559e3d47b1288f300d9192a19679358fe4d4f4c`；`module_client.py` `550bb0d6f62680fc673e3e3cea2d50f386be72c4542ee2ac38b33c587df3534a`；`module_calibrate.py` `c40b53930d878be499886a4e4596bf6b4d337f3f09fd19a1e739136ad6e6dd26` |
| 绑定测试脚本 | `jetson_package/scripts/run_root_module_binding.py`，`1400462275b460322506f38fa624670319c6b0b268a4eded65baebcf7b616ae5`（新增 `--switch-cmd`） |

- 板 1 上 Z、J 两部分只用冻结 bitstream，不重新综合、不重新布局、不修改 PL。副本 bitstream 只按 C1 生成，只用于 C2、C3 和 J1。
- 每次上电和每次加载 bitstream，都记录实际加载的 bitstream 和固件的 SHA-256。
- 板子断电后要能重新拿到地址：主机侧运行 DHCP 服务（需要 sudo），或给板子配静态地址。

---

## C. 同布局副本

同型号的另一块芯片跑同一个 bitstream 时，布局和布线都相同，只有硅片不同。我们在板 1 的芯片上模拟这种情况：把四条 arbiter lane 中决定赛跑结果的部分原样搬到另一个位置，布局和布线逐段不变。

### C1 副本 bitstream（构建机）

搬移范围：

| 类别 | 内容 |
|---|---|
| 单元 | 四个 `g_oi_apuf[j].u_oi_core`（j = 0–3）中的全部单元：`u_launch_top`、`u_launch_bot`、64 级的 `u_top_mux` 与 `u_bot_mux`、仲裁器 `q_reg`；以及顶层的 `oi_launch_r_reg` |
| 网 | 这些单元之间的全部网：每条 lane 的 `top_p` 和 `bot_p`，包括末级到仲裁器数据端和时钟端的两条；以及 `oi_launch_r_reg` 到八个 LUT1 的网 |

要求：
1. **核对 checkpoint**：用它重新生成 bitstream，其配置数据（.bit 文件头之后的部分）要与冻结 bitstream 逐字节相同。checkpoint 已不存在时，用 Vivado 2025.2 和 0917 时的 RTL 重跑 `build_ff.tcl`，对新的 checkpoint 做同样的核对。
2. **平移**：
   - 所有搬移单元的 site 都加上同一个偏移 (ΔX, ΔY)；
   - BEL 不变，逻辑引脚到物理引脚的对应也不变；
   - 搬移网的布线与原设计逐段相同，并在副本中固定。
   
   据 0917 的时序报告，原布局约占 SLICE X0–31、Y17–37，跨过了时钟区域中间的 HCLK 行，所以可行的偏移通常只有一个时钟区域的高度（50 行）。动手前先确认：平移后的每个 tile 都与原 tile 类型相同。
3. **不重叠**：副本占用的 slice 与原位置占用的 slice 不重叠。
4. **其余不变**：RTL、IP 和地址映射与 0917 相同，搬移范围以外的逻辑可以重新布局布线。研究模式固件不改，只换 bitstream。
5. **数量**：至少 1 个副本。有多个合法偏移时，最多做 3 个。

交付：
- **单元位置表**：原设计和每个副本各一份，列出每个搬移单元的 site、BEL 和引脚对应。
- **延迟表**：原设计和每个副本各一份，取慢角的最大延迟。内容包括：
  - 搬移网中每一对驱动脚到负载脚的布线延迟；
  - 搬移单元每条输入脚到输出脚的单元延迟。
  
  副本的每一行都必须与原设计的对应行相同。
- **checkpoint 核对结果**：两份配置数据各自的 SHA-256。
- **每个副本**：bitstream、SHA-256、偏移和构建日志。

停止条件：拿不到通过核对的 checkpoint，或者找不到合法偏移，就停在 C1，交付原设计的单元位置表和不可行的原因。

### C2 副本的读取（板 1，研究模式）

在同一次开机内依次加载冻结 bitstream 和每个副本 bitstream：
- 冻结 bitstream：对 K 读 9 遍；
- 每个副本：对 K 读 9 遍，对挑战集 X 每条读 1 遍。

要求：
- 只输出 `apuf_lanes`；
- 每组读数记录 bitstream 的 SHA-256、开始和结束时的 XADC 温度、`boot_id` 和时间；
- 读完后重新加载冻结 bitstream；
- 采集工具里对 bitstream SHA-256 的核对，改为同时接受冻结 bitstream 和 C1 的副本 bitstream。

### C3 副本 1 的登记

加载副本 1 的 bitstream，运行一次登记映像，参数同 Z4，`device_id` 写 `210251A08870-copy1`。只输出 `enrollment.json`。

---

## Z. 板 1

### 登记参数

| 参数 | 值 |
|---|---|
| `lanes` | `[0, 1, 2, 3]`，即 `apuf_lanes` 的四条 lane 逐位 XOR |
| `t` | 64 |
| `m` | 13 |

### 采集

| 编号 | 内容 |
|---|---|
| Z1 | **板子标识**：序列号（板载 JTAG 的 USB iSerial）、eth0 MAC、Device DNA（经 JTAG 读取），以及板上的印字标签（照片或抄写） |
| Z2 | **真断电（室温）**：40 次真断电，即切断电源，且断电不少于 60 s；复位、软重启、重新加载 bitstream 都不算。<br>每次上电后，用研究模式对 K 读 1 遍，按 lane 输出 `apuf_lanes` 和 `ff_lanes`。<br>每次上电记录：断电时长、从上电到开始读取的秒数、读取时的 XADC 温度、`boot_id`、bitstream 与固件的 SHA-256。<br>不需要加热 |

### Z3 部署固件的修改

目标：
- unlock 无论成功还是失败，接口上看到的耗时都相同；
- 回复和日志里不出现耗时；
- 部署服务只接受冻结 bitstream 和副本 bitstream。

1. **失败时走完全程**：
   - 纠错失败时，用读到的字 w' 代替 w，继续算 Toeplitz 和标签；
   - 纠错失败或标签不符时，用一个随机生成的 32 字节值代替 r，照常做 c 次 KDF 迭代；
   - 然后丢弃结果、保持锁定，回复 `{"success": false, "device_id": "...", "error": "reconstruction"}`。
2. **固定回复时刻**：每个 unlock 的回复都在收到请求后的固定时刻 `T_fix` 发出，成功与失败相同。`T_fix` 由 Z5 标定。某次处理若超过 `T_fix`，立即回复，并把计数 `overrun` 加 1。
3. **不输出耗时**：
   - 部署配置的回复不含 `timing` 字段；
   - 服务日志只记事件名和计数，不记任何耗时；
   - 分步计时（`acquire_s`、`fe_s`、`kdf_s`）只在启动参数 `--measure` 打开时写入回复。`--measure` 默认关闭，只用于 Z6 的第 1 组。
4. **一次只处理一个请求**：处理期间到达的连接排队等待。现在的单线程服务已经满足，保持即可。
5. **bitstream 的核对**：改为一个允许列表，只含冻结 bitstream 和 C1 的副本 bitstream；不在列表中的 bitstream，服务拒绝启动。
6. **其余行为不变**：三种请求及其错误码、K 的核对、r 与 k_u 只放在 OCM、登记映像与部署映像分开。

**修改后的记录与测试：**
- 副本加入允许列表后，记录 `module_core.py` 和 `module_serve.py` 的新 SHA-256。
- 现有测试在 PC 和板上各跑一次。
- 新增三项测试：
  - 失败的 unlock 同样执行 c 次 KDF 迭代；
  - `--measure` 关闭时，回复与日志中没有耗时字段；
  - 允许列表以外的 bitstream 拒绝启动。

### 根模块（Z3 完成后）

| 编号 | 内容 |
|---|---|
| Z4 | **正式登记**：运行一次登记映像，使用上表参数，对 K 读 9 遍并逐位多数投票。只输出 `enrollment.json`，不输出 w、r 或任何一遍原始响应。登记后，板上不再运行登记映像 |
| Z5 | **标定**：<br>① 标定 c，使 `kdf_s` 不少于 1.0 s。<br>② 用部署映像（`--measure` 打开）做 20 次成功的 unlock，记录从收到请求到算完 k_u 的时间。取最大值乘以 1.2，再向上取整到 0.1 s，作为 `T_fix`。<br>副本 1 的部署服务用同一个 c 和 `T_fix`。c、`T_fix` 和全部实测值写入 `calibration.json` |
| Z6 | **解锁耗时**：真断电并重新上电后，依次做两组测量。<br>① `--measure` 打开：20 次正确口令的 unlock，记录每次回复中的分步计时；主机另测 20 次 derive 的往返耗时。<br>② `--measure` 关闭：20 次成功的 unlock，以及 20 次失败的 unlock。失败用另一个服务实例产生，该实例加载 `ecc_hex` 中改动了 1 个字节的登记。主机记录每次的往返耗时，并记录 `overrun` 计数 |
| Z7 | **接口关闭**：真断电并重新上电后，在部署映像下发送 100 条研究模式的读取命令，每条都带挑战集 X 里的挑战（不在 K 内）。<br>记录每条命令所带的挑战数和总数；这些命令应全部被拒绝。之后做一次 unlock，记录它是否仍然正常。<br>写明"接口关闭"的依据：是接口本身的限制、配置回读，还是流程约定 |

---

## J. Jetson Orin NX

代码与环境同此前的 `jetson_package/`（`nvpmodel -m 0`、`jetson_clocks`），只有 `scripts/run_root_module_binding.py` 换成"冻结的输入"中列出的版本。`$M` 指本地 HF cache 中的 `models--Qwen--Qwen3-0.6B` 目录。

| 编号 | 内容 | 命令 | 产物 |
|---|---|---|---|
| J1 | **绑定测试**：<br>板 1 真断电并重新上电后，加载冻结 bitstream，启动 owner 和 modified 的部署服务（`--measure` 关闭）。Jetson 经以太网连接这些服务，链路的搭法写进说明。<br>四个模块配置：<br>• `owner`：板 1，冻结 bitstream 及其登记；<br>• `modified`：板 1，冻结 bitstream，加载一份 `ecc_hex` 中改动了 1 个字节的登记；<br>• `other`：副本 1 的 bitstream 及副本 1 的登记；<br>• `moved`：副本 1 的 bitstream，加载**板 1 的** `enrollment.json`。<br>另写一条在 Jetson 上运行的切换命令：先停止板 1 上的全部部署服务，再加载副本 1 的 bitstream，然后启动 `other` 和 `moved` 的部署服务；两个服务都能接受连接后，以退出码 0 返回。<br>脚本先跑 owner、wrong、modified，执行一次切换命令，再跑 other、moved。<br>口令自定，写在一个文件里，不要交付 | `python scripts/run_root_module_binding.py --owner owner.json --modified modified.json --other other.json --moved moved.json --switch-cmd "<切换命令>" --passphrase-file <口令文件> --trials 20 --context 2048 --model-cache-dir $M --out root_module_binding_qwen3_orin.json` | 输出 JSON、四个模块配置、切换命令及其调用的脚本 |
| J2 | **2K 冷层封装复测**：<br>关闭临时 swap。运行前后各记录一次 `free -b` 和后台负载（`top -b -n 1`，含 OpenPLC 等常驻服务）。<br>命令连续运行 3 次，`<i>` 依次为 1、2、3；`--e2e` 用此前端到端解码测量输出的 JSON（含 2048 档） | `python scripts/run_cold_tier_cost.py --model-cache-dir $M --tag qwen3_orin --prefills 2048 --dtypes fp32 --threads 1 --reps 5 --e2e <端到端 JSON> --out cold_tier_cost_qwen3_orin_2048_run<i>.json` | 3 个输出 JSON、运行前后的记录 |

---

## 交付

交付推送到本仓库根目录下的 `delivery_YYYYMMDD/`，以采集日期命名。不要修改已有目录，也不要覆盖旧交付。各部分可以分批交付，每批建一个新目录。

```
delivery_YYYYMMDD/
  copies/
      build/       # C1：checkpoint 核对结果；原设计的单元位置表与延迟表；每个副本的 bitstream、偏移、单元位置表、延迟表和构建日志
      reads/frozen_K_apuf_lanes.npy     int8, shape (9, 4096, 4)    # C2，冻结 bitstream
      reads/<副本名>_K_apuf_lanes.npy   int8, shape (9, 4096, 4)    # C2
      reads/<副本名>_X_apuf_lanes.npy   int8, shape (100000, 4)     # C2
      reads/meta.json                   # C2 每组读数的 bitstream SHA-256、XADC 温度、boot_id、时间
      enrollment_copy1.json             # C3
  zybo/
      boards.json                                        # Z1
      power_cycle/<板序列号>_room_apuf_lanes.npy   int8, shape (40, 4096, 4)   # (上电次数, K 中的挑战, lane)
      power_cycle/<板序列号>_room_ff_lanes.npy     int8, shape (40, 4096, 4)
      power_cycle/<板序列号>_room_meta.json        # Z2 每次上电的记录
      module/      # Z3 修改后的源码、新 SHA-256 与测试输出；板 1 的 enrollment.json；calibration.json（c、T_fix、实测值）
      timing/      # unlock_timing_<板序列号>.json（Z6 两组）
      interface/   # closure_<板序列号>.json（Z7）
  jetson/
      binding/     # J1 输出 JSON、四个模块配置（不含口令）、切换命令及其调用的脚本
      results/     # J2 的 3 个输出 JSON
      env/         # J2 运行前后的 free -b 与后台负载
  logs/            # 完整终端日志
  requirements_status.json
  SHA256SUMS.txt
```

- 数组只放 `.npy`，元数据只放 JSON。原始数据不做任何后处理，例如多数投票、XOR 或筛选。
- `SHA256SUMS.txt` 中的路径相对于交付目录本身，在交付目录内运行 `sha256sum -c SHA256SUMS.txt` 必须全部通过。
- `requirements_status.json` 按本文的编号（C1–C3、Z1–Z7、J1–J2）逐项写 `done / partial / blocked / not_started`，并说明缺口。
- 未做的条目如实标注，不要用模拟数据或回放数据替代。验证用的测试登记用完即删，不要交付。
- 不要提交口令、r、k_u 或任何一遍未经处理的部署模式响应。
