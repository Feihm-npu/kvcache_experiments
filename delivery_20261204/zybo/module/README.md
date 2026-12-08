# Zybo 根模块（req_1126 的 Z3–Z5）

本目录是根模块的源码、修改后的 SHA-256、PC 上的测试输出和板上的使用说明。板 1 的 `enrollment.json`（Z4）和 `calibration.json`（Z5）在采集后放在这里；**本批还没有这两样**：板 1 自 2026-11-30 15:49:52 起断电，板上的步骤都没有做（见 `../../logs/boards/z1/`）。

## 文件

| 文件 | 作用 | 相对 2026-11-24 批 |
|---|---|---|
| `module_core.py` | 两个固件映像共用的核心 | 改：bitstream 允许列表（Z3.5） |
| `module_serve.py` | **部署模式**映像：只有 unlock / derive / lock | 改：Z3.1–Z3.5 |
| `module_enroll.py` | **登记模式**映像（每个 bitstream 只运行一次） | 改：先过允许列表 |
| `module_calibrate.py` | Z5：标定 c 和 `T_fix` | 改：加 `T_fix` 标定 |
| `module_client.py` | 主机客户端：stdin 读一行请求，转发，原样打印回复 | 未改 |
| `research_frames.py` | Z7 用的研究协议读取命令 | 未改 |
| `test_module.py` | 46 项测试；PC 上通过（`../logs/module/tests_on_pc.txt`），**板上待跑** | 改 |
| `challenges_K.npy`、`challenges.npy` | 冻结的 K、挑战集 X | — |
| `frozen/` | 冻结的 bitstream 与研究固件 | — |
| `sha256_after_z3.json` | 修改后的 SHA-256（`record_module_sha256.py` 生成） | 新 |

修改后的 SHA-256（`sha256_after_z3.json` 为准）：

| 文件 | 修改前 | 修改后 |
|---|---|---|
| `module_core.py` | `4930783d…995b` | `80e8b35a6ff7c55bfab9a96120db09ab78e67942a133d62406c08f4b8d89dd8e` |
| `module_serve.py` | `955b0f39…837b` | `38970f27e44ecf6760e1c5f0e7947f6f2547ad243c4ae234c7b15bdcabe35b64` |
| `module_enroll.py` | `21bcbe50…4f4c` | `cdd4caa08fd1ffdd457305d97ee4c81f6ec4f32d0acc64708f125aa86c519dac` |
| `module_calibrate.py` | `c40b5393…d26` | `1677b36cc0957814af70e398c919f37588ae3f953fe08dd81d52f8175a5554d1` |
| `module_client.py` | `550bb0d6…534a` | 未改 |

## Z3 的六条要求与实现

| 要求 | 实现 | 测试 |
|---|---|---|
| 1 失败时走完全程 | `op_unlock` 对每次 unlock 都做：读一遍 K 得 w' → BCH 纠错；纠错失败时用 w' 代替 w → 算 Toeplitz 根和标签；纠错失败或标签不符时，用 `secrets.token_bytes(32)` 代替 r，存入 OCM 的同一槽位 → 照常做 c 次 KDF 迭代 → 丢弃结果、清掉 r、保持锁定，回复 `{"success": false, "device_id": …, "error": "reconstruction"}` | `test_failed_unlock_also_runs_c_kdf_iterations`（成功、纠错失败、标签不符、另一块芯片四种情形下 `unlock_key` 恰好调用一次、iterations 等于 c、HMAC 次数等于 c+1、Toeplitz 和标签各算一次；失败后仍锁定、r 槽清零）；`test_random_stand_in_for_r_differs_between_attempts` |
| 2 固定回复时刻 | `--t-fix T_FIX`：收到完整请求行后的 T_FIX 秒发出 unlock 的回复，成功与失败相同；处理超过 T_FIX 则立即回复并把 `overrun` 加 1（记一条 `overrun` 事件，并计入每条事件和停止记录里的计数）。derive、lock 和被拒的请求不延时。部署（`--backend mmio`）必须给 `--t-fix` | `FixedReplyTime`：T_FIX = 0.5 s 时成功、标签不符、纠错失败的回复都落在 [0.5, 0.7) s；T_FIX = 1 ms、c = 1500 时 `overrun` 计 1；`ServiceProcess.test_t_fix_option_…` |
| 3 不输出耗时 | `--measure` 默认关闭。关闭时回复没有 `timing`；服务日志每条只有事件名和计数（以及被拒请求的原因类别）；启动记录里的 `t_fix_setting` 是配置值。打开时成功的 unlock 回复带 `"timing": {"acquire_s","fe_s","kdf_s"}`，日志行带单调时钟 | `test_measure_off_no_timing_in_replies_or_logs`、`ServiceProcess.test_measure_off_by_default_…`（从命令行启动真实映像）、`test_measure_puts_step_timings_…` |
| 4 一次只处理一个请求 | 单线程服务不变；处理期间到达的连接在队列里等 | 原有 `test_overlong_line_and_idle_connection` |
| 5 bitstream 允许列表 | `module_core.ALLOWED_BITSTREAMS`：冻结 bitstream 与 C1 的副本，键是整个 `.bit` 文件的 SHA-256。`module_serve.py` 和 `module_enroll.py` 在做任何事之前先核对；不在列表中的拒绝启动，不看权限 | `BitstreamAllowList`：另一个文件、冻结 bitstream 改 1 位都拒绝启动（部署与登记两个映像）；冻结 bitstream 通过；交付目录里的副本文件哈希等于列表值 |
| 6 其余不变 | 三种请求及其错误码、K 的核对、r 与 k_u 只在 OCM、登记与部署分属两个映像，均未改 | 原有 32 项 |

日志里 `evaluations` 一律是**该请求**读 K 的次数（以前被拒的请求记的是累计值）。

## 协议

一行 JSON 进、一行 JSON 出，部署配置（`--measure` 关闭）：

```
{"op": "unlock", "passphrase_hex": ".."} -> {"success": true,  "device_id": ".."}
                                             或 {"success": false, "device_id": "..", "error": "reconstruction"}
{"op": "derive", "label_hex": ".."}      -> {"success": true,  "device_id": "..", "key_hex": "<64 位十六进制>"}
                                             或 {"success": false, "device_id": "..", "error": "locked"}
{"op": "lock"}                           -> {"success": true, "device_id": ".."}
其他任何输入                               -> {"success": false, "device_id": "..", "error": "unsupported_request"}
```

`module_client.py` 的调用方式同上一批（`configs/` 见 `../../jetson/binding/`）。

## 板上的用法

板上以 root 运行，`bchlib` 在 xilinx 用户的 site-packages，所以 root 要带 `PYTHONPATH`：

```bash
D=/home/xilinx/puf/req1126_20261204            # req1126_board.py prep 上传到板上的目录
export P="sudo -n env PYTHONPATH=/home/xilinx/.local/lib/python3.6/site-packages PYTHONDONTWRITEBYTECODE=1 python3"
BIT=/home/xilinx/puf/system_wrapper_apuf_ff_20260917.bit
RES=/home/xilinx/puf/puf_server_apuf_ff_20260917.py
```

上面这些步骤由 `../tools/req1126_board.py` 自动执行，顺序是 `prep`（上传、核对 SHA-256、板上跑测试）→ `z4` → `z5` → `c2` → `c3` → `seal`，不要手工重复登记。对应的命令是：

```bash
# Z4 正式登记（板 1，冻结 bitstream；只做一次）
$P $D/module/module_enroll.py --lanes 0,1,2,3 --t 64 --device-id 210251A08870 --k $D/module/challenges_K.npy \
    --research $RES --bit $BIT --out $D/out/enrollment_210251A08870.json
# C3 副本 1 的登记（同参数，device_id 不同，bitstream 换成副本）
$P $D/module/module_enroll.py --lanes 0,1,2,3 --t 64 --device-id 210251A08870-copy1 --k $D/module/challenges_K.npy \
    --research $RES --bit $D/copy1.bit --out $D/out/enrollment_copy1.json
# Z5 标定：c 使 kdf_s 不低于 1.0 s；再用部署映像（--measure）做 20 次成功的 unlock 得到 T_fix
$P $D/module/module_calibrate.py --device-id 210251A08870 --out $D/out/calibration.json \
    --enrollment $D/out/enrollment_210251A08870.json --k $D/module/challenges_K.npy \
    --research $RES --bit $BIT --t-fix-trials 20 --port 3049
# 部署服务（每次上电后；c 和 T_fix 取 calibration.json）
$P $D/module/module_serve.py --enrollment <enrollment.json> --k $D/module/challenges_K.npy \
    --research $RES --bit $BIT --iterations <c> --t-fix <T_fix> --port 3041
```

- 登记和部署都要独占 PL：先停掉研究服务（3040）和别的部署服务。
- 登记映像先做一次 `--dry-run`（读 9 遍 K，不写文件），再做正式登记；输出文件必须不存在。
- Z4 和 C3 之后 `seal` 会把 `module_enroll.py` 从板上删掉：登记后板上不再有登记映像。
- 同一块板上可以同时跑两个部署服务（3041 / 3043，两页 OCM：`--ocm-address 0xFFFE8000`、`0xFFFE9000`），但不要让它们同时 unlock，它们共用 PL 的寄存器。
- `calibration.json` 里的 c 和 `T_fix` 对板 1 和副本 1 是同一组值。
- `--backend replay/sim`、`--secret-store memory` 只用于测试。

## 测试

`python3 -m unittest -v test_module`：PC 上 46 项通过（Python 3.12.3 / numpy 2.5.5 / bchlib 2.1.3）。板上（Python 3.6.5 / numpy 1.13.3）的一次由 `req1126_board.py prep` 执行并写到 `../../logs/module/tests_on_board.txt`，本批还没有。新增的三项测试（Z3）：

- `test_failed_unlock_also_runs_c_kdf_iterations`
- `test_measure_off_no_timing_in_replies_or_logs`（另有命令行层面的 `ServiceProcess.test_measure_off_by_default_…`）
- `test_bitstream_outside_the_allow_list_refuses_to_start`

## 需要知道的两点

- **固定回复时刻的精度**：回复时刻取"读完整请求行"的时刻，再 `sleep` 到 T_FIX；成功与失败两条路径的处理时间都远小于 T_FIX，所以对外看到的 unlock 耗时就是 T_FIX（加上调度的毫秒级抖动）。纠错失败的路径少做一次 BCH 纠正和重编码，这段差别落在 T_FIX 之内，不体现在接口上。
- **PS 软件限制**：部署映像只认三种请求是代码强制的；但板上有 root SSH、Jupyter 和 JTAG，有管理权限的人可以另起研究服务，这是流程约定，不是硬件隔离。
