# zybo/tools：板 1 这一批（2026-12-22）用的主机侧工具

除 `zybo_board.py` 在板上运行（Python 3.6.5 / numpy 1.13.3）外，其余在构建机上运行（Python 3.12，`numpy`；`read_device_dna.py` 另需 `pyftdi`）。它们经 SSH 控制板子，每条命令连同输出和时间都写进 `logs/boards/<步骤>/commands.jsonl`。本目录是 `delivery_20261204/zybo/tools` 的副本加上本批的修改；那边的文件没有动。

## 本批相对 2026-12-04 批的修改

| 文件 | 修改 | 为什么 |
|---|---|---|
| `zybo_board.py` | **修了一个缺陷**：`snapshot()` 原来直接 `return {…}`，后面"加入 bitstream 记录"的两行执行不到，所以 snapshot 里没有 `bitstream_path` / `bitstream_sha256` / `bitstream_name`，`check_service()` 和运行器的检查在第一次读数之前就报 `KeyError`。现在是先构造字典、加入记录、再返回 | 第一次跑 C2 时暴露（`logs/boards/console_03_c2_c3_seal.log`）。上一批的工具没有在加电的板子上跑过；PC 测试用的是模拟板子自己生成的 snapshot，所以没有发现 |
| `req1126_board.py` | 新增 `--copies-dir`：副本的 `.bit` 可以来自存放 C1 的那一批（本批是 `../delivery_20261204/copies/build`），每个文件仍按允许列表核对 SHA-256；`run_status.json` 记录来源目录和核对过的哈希；C2 的 `meta.json` 记录 bitstream 文件的来源。服务检查失败时的信息改成 `.get()`，缺键不再盖住真正的原因 | 需求要求"不要修改已有目录"，本批把数据放到新目录，C1 的 bitstream 和表格留在 `delivery_20261204` |
| `test_req1126_board.py` | 从 5 项到 10 项：新增 `--copies-dir` 的两项；新增 `BoardToolOnPc` 三项，在 PC 上跑**真实的** `zybo_board.py`：`snapshot()` 带 bitstream 记录、`check_service()` 只接受冻结 bitstream 或副本上的唯一一个研究服务、`read` 对着一个按冻结协议应答的假研究服务（环回口）把 5 字节记录的前 4 个字节原样存盘 | 上面那个缺陷。把新的三项对着上一批的 `zybo_board.py` 跑，三项都以 `KeyError: 'bitstream_sha256'` / `'bitstream_path'` 失败，对着修好的版本通过 |
| `verify_delivery.py` | 新增 `--c1-delivery`：C1 的登记表、bitstream、表格、checkpoint 核对在存放它们的那个交付目录里检查；本批的 C2 记录与那份登记表逐项比对；"标为 done 的条目必须有文件"对 C1 也去那边看 | 同上 |
| `record_module_sha256.py` | 新增 `--c1-delivery`、`--board-tests-log`；`tests_board` 不再是"待跑" | 同上；板上的测试本批跑了 |
| `power_cycle_campaign.py` | **修了两个缺陷**：读 K 的路径是 `<工作目录>/challenges_K.npy`，板上 K 在 `<工作目录>/module/challenges_K.npy`，真做 40 轮时每一轮都会在读 K 时失败；演练（`--steps rehearsal`）不能跑第二次，因为 `zybo_board.py read` 拒绝已存在的输出目录。现在 K 的路径与 `req1126_board.K_REMOTE` 一致（加了一项 PC 测试核对），读之前先删掉输出目录 | 在实板上演练时暴露（`logs/boards/rehearsal_power_cycle_same_boot/`） |
| `z6_z7_board.py` | `run_status.json` 里的 `duration_s` 原来是步骤执行前算的（恒为 0.0），改为执行后算 | 在实板上演练时看到 |
| `read_device_dna.py` | 重写：直接驱动 MPSSE，每一段 TMS 路径显式给出，读 DNA 之前先做三步自检（IDCODE 扫描的顺序与对齐、两个 TAP 进 BYPASS、PL 进 IDCODE）。上一批的版本在加电的板子上读到的 IDCODE 晚了一位，并且指令位的发送顺序是反的 | Z1。见 `../logs/boards/z1/jtag_probe_outputs.txt` |
| `jetson/binding/`（在 `../../jetson/binding/`） | 四个模块配置和两条 Jetson 脚本里的板子地址改成 `192.168.2.99`（镜像里 eth0 的静态别名，每次上电都有；脚本可用 `BOARD=` 改） | 板子的 `eth0` 是 DHCP 加一个静态别名；本批的构建机上没有 DHCP 服务，断电后只有 `192.168.2.99` 一定能连上 |

`host_common.py`、`module_*` 没有改。

## 工具与它们在本批的状态

| 工具 | 对应条目 | 本批在真实板子上跑了吗 | PC 上的测试（`logs/tools/`、`logs/module/`） |
|---|---|---|---|
| `req1126_board.py` | Z3（板上测试）、Z4、Z5、C2、C3、seal | **全部步骤都跑了**：`check`、`prep`、`z4`、`z5`、`c2`、`c3`、`seal`，见 `logs/boards/run_status.json` 与 `console_*.log` | `test_req1126_board.py` 10 项 |
| `zybo_board.py` | C2、Z2 | `snapshot` 和 `read` 跑了（C2 的 7 组）；`sweep`、`load` 没有跑（本批不需要） | `BoardToolOnPc` 3 项（在 `test_req1126_board.py` 里） |
| `z6_z7_board.py` | Z6、Z7 | **演练过**：在同一次开机里（没有断电）跑通了 z6、z7 两组，输出只作工具的证据（`logs/boards/rehearsal_z6_z7_same_boot/`），不是 Z6、Z7 的数据 | `test_z6_z7_board.py` 3 项 |
| `power_cycle_campaign.py` | Z2 | **演练过** `--steps rehearsal`（没有断电）：没有断电的一轮被拒；停服务、从冻结 bitstream 配置 PL、启动研究服务、读一遍 K、拷回，全部走通（`logs/boards/rehearsal_power_cycle_same_boot/`）。40 轮本身没有做 | `test_power_cycle.py` 9 项 |
| `read_device_dna.py` | Z1 | 跑了两次：链和指令自检通过，`XSC_DNA` 没有读出数据，随后线缆的 FT232H 失去响应 | 没有单元测试（需要硬件） |
| `record_module_sha256.py` | Z3 | 跑了 | — |
| `verify_delivery.py` | 交付 | 跑了：`logs/tools/verify_delivery.txt` | — |
| `jetson/binding/test_binding_tools.py` | J1 | 脚本没有在板子和 Jetson 上跑 | 5 项 |

## 板子真断电之后（要有人在）

```bash
cd delivery_20261222
PY=/tmp/opencode/venv/bin/python          # 任何带 numpy 的 Python 3 都可以；read_device_dna.py 另需 pyftdi
# 板子现在的状态：冻结 bitstream 加冻结研究服务（Z2 开始前要求的状态）；如果板子后来重启过，先跑
#   $PY zybo/tools/req1126_board.py --out . --copies-dir ../delivery_20261204/copies/build --steps seal
# Z2：40 次真断电。--power operator 时工具每轮提示何时断电、何时上电，由人按键
$PY zybo/tools/power_cycle_campaign.py --out . --serial 210251A08870 --power operator \
    --board-host xilinx@192.168.1.2 --fallback-host xilinx@192.168.2.99 --steps prepare
$PY -u zybo/tools/power_cycle_campaign.py --out . --serial 210251A08870 --power operator \
    --board-host xilinx@192.168.1.2 --fallback-host xilinx@192.168.2.99 --steps campaign,assemble
# Z6、Z7：在最后一次上电之后
$PY zybo/tools/z6_z7_board.py --out . --board-host xilinx@192.168.2.99 --steps z6,z7
# Z1 的 Device DNA：重新插拔板上 JTAG 的 USB 线之后
$PY zybo/tools/read_device_dna.py --repeat 5 --khz 1000 --board-host xilinx@192.168.2.99 --out zybo/device_dna.json
```

- 板子重新上电后只有 `192.168.2.99`（`192.168.1.2` 是本批手工加的地址），所以上面的命令都给了 `--fallback-host` 或直接用 `192.168.2.99`。
- Z2 每一轮：提示断电 → 等到 SSH 不再应答 → 保持不少于 60 s → 提示上电 → 等 SSH 回来 → 核对 `boot_id` 变了 → 从冻结 bitstream 配置 PL、启动冻结研究服务 → 对 K 读一遍（`apuf_lanes` 和 `ff_lanes`）。无效的轮次记录原因、不计数。
- 板上的 JTAG 线缆（JTAG-SMT2）由构建机的 USB 供电，板子断电时它仍然枚举。工具会记录 USB 是否消失；它是否向板子供电我没有办法测量。要排除这一条路径，可以同时拔掉 USB 线。
