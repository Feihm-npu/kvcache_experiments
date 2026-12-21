# delivery_20261222：req_1126 在板 1 加电后的采集

需求：`req_1126/README.md`（2026-12-04 拉取的那一版；2026-12-22 推送时远端 `main` 仍是 `0dd39b2`，没有更新的需求）。上一批 `delivery_20261204` 只完成了构建机上的部分（C1、Z3 的修改和 PC 测试），因为那时板 1 断电。板 1 在 2026-12-21 约 20:09 重新加电，本批在板上做完了不需要真断电、也不需要 Jetson 的部分。按需求"不要修改已有目录"，本批放在这个新目录里，`delivery_20261204` 没有改动。

逐项状态见 `requirements_status.json`。

## 需要有人做的

本批之后的四件事，工具和命令都已备好（`zybo/tools/README.md`"板子真断电之后"一节有完整的命令）：

1. **重新插拔板上 JTAG 的 USB 线**（JTAG-SMT2 的 FT232H 在本批最后失去了响应），然后在构建机上跑 `zybo/tools/read_device_dna.py`（Z1 的 Device DNA）。同时抄一下板上的印字标签（Z1）。
2. **有人在场做 40 次真断电**（每次断电不少于 60 s，约 1.5 小时）：`zybo/tools/power_cycle_campaign.py --power operator`，工具每轮提示何时断电、何时上电（Z2）。
3. **最后一次上电之后紧接着**跑 `zybo/tools/z6_z7_board.py --steps z6,z7`（Z6、Z7）。
4. **Jetson 经以太网连到板 1**：`jetson/binding/README.md`（J1，要先做一次真断电），然后是需求里 J2 的命令（J2）。构建机的网口上只看到板 1，没有 Jetson。

板子重新上电后只有 `192.168.2.99`（镜像里 eth0 的静态别名）能连上；`192.168.1.2` 是本批手工加的地址。上面的工具都按 `192.168.2.99` 给出了参数。

## 各条目

| 编号 | 状态 | 说明 |
|---|---|---|
| C1 | done | 在 `delivery_20261204` 完成，本批未改；本批使用那三个副本，每次加载前核对 SHA-256 |
| C2 | done | 同一次开机内：冻结 bitstream K×9，三个副本各 K×9、X×1，再加载冻结 bitstream；7 组，`apuf_lanes`，无后处理 |
| C3 | done | 副本 1 的登记（`210251A08870-copy1`），参数同 Z4；随后在副本 1 上一次 unlock 验证成功 |
| Z1 | partial | 序列号、MAC 已读；JTAG 链的 IDCODE 已读；**Device DNA 没有读到**，印字标签没有人读 |
| Z2 | blocked | 需要有人做 40 次真断电；工具的每轮路径已在实板上演练走通 |
| Z3 | done | 源码未改；**46 项测试在板 1 上通过**（上一批缺的就是这一项） |
| Z4 | done | 板 1 正式登记，`lanes [0,1,2,3]`、`t 64`、`m 13`；之后 20 次 unlock 全部成功 |
| Z5 | done | **c = 4045**（`kdf_s` 最小 1.079 s），**`T_fix` = 2.1 s** |
| Z6 | blocked | 需要真断电；工具已在实板上演练走通（未断电，不作数据） |
| Z7 | blocked | 需要真断电；工具已在实板上演练走通（未断电，不作数据） |
| J1 | blocked | 需要真断电和 Jetson；四个配置和切换命令已按 `192.168.2.99` 更新 |
| J2 | not_started | 需要 Jetson |

全部板上步骤在同一次开机里完成：`boot_id b0ba8bdc-2c46-4844-97f8-1f78af736e72`，2026-12-22 01:57–02:14 +08:00。

## 要点

**Z4 / Z5（详见 `zybo/module/README.md`）**

- 登记：dry-run 读 9 遍 K，正式登记再读 9 遍，每遍约 0.54 s。只输出了 `enrollment_210251A08870.json`（SHA-256 `033ab2fe…ea0f`）。
- c = 4045：每次迭代约 267 µs，10 次运行 `kdf_s` 都不低于 1.0 s。`T_fix` = 2.1 s：20 次成功的 unlock 里"收到请求到算完 k_u"最大 1.735 s，乘 1.2 后向上取整到 0.1 s。
- 登记之后 `seal` 把登记映像从板上删除，板子留在冻结 bitstream 上、跑着冻结研究服务。

**C2 / C3（详见 `copies/README.md`、`copies/reads/README.md`）**

- 三个副本的 bitstream 都能经板上的 FPGA Manager 加载。读一遍 K 约 0.53 s，读一遍 X（100000 条）约 12 s，XADC 在 56.6–57.2 °C。
- 副本 1 的登记在副本 1 上用板 1 的 c 和 `T_fix` 做了一次 unlock：成功，往返 2.124 s。

**Z1**

- 序列号 `210251A08870`（JTAG-SMT2 的 USB iSerial，与 12-04、12-08 读到的相同）、MAC `00:0a:35:00:1e:53`（与 11-24 的快照相同；它是 PYNQ 镜像的默认值，标识镜像而不是板子）。
- Device DNA 没有读到：JTAG 指令 `XSC_DNA`（010111，Vivado 2025.2 的器件描述里的值）装入后，PL 在 Shift-DR 里不输出，而 BYPASS、IDCODE、USERCODE（`0xFFFFFFFF`，与冻结 bitstream 头里的 UserID 相同）都按预期应答。原因没有查明；详细记录在 `logs/boards/z1/jtag_probe_outputs.txt`。随后的第三次尝试没能开始：线缆的 FT232H 在一次 USB I/O 错误后不再完成 MPSSE 同步，USB 复位和 FTDI 复位请求都没有恢复它。

**本批发现并修掉的工具缺陷（详见 `zybo/tools/README.md`）**

- 上一批的 `zybo_board.py` 从没有在加电的板子上跑过：`snapshot()` 提前返回，没有带 bitstream 信息，第一次跑 C2 时在第一次读数之前就停了（**没有产生读数**）。本批修好、加了三项针对真实 `zybo_board.py` 的 PC 测试（对着旧版本三项都复现了 `KeyError`），重新上传并重跑后才有 C2 的数据。
- 上一批的 `read_device_dna.py` 同样没有验证过：IDCODE 扫描晚一位，指令位的发送顺序是反的。本批重写了它并加了自检（链的顺序与对齐、两个 TAP 的 BYPASS、PL 的 IDCODE）；自检都通过，但 `XSC_DNA` 本身没有读出数据（见上）。
- `power_cycle_campaign.py`（Z2）也有一个只在实板上才会暴露的缺陷：到错误的路径读 K，真做 40 轮时每一轮都会失败。本批在同一次开机里把 Z2 每轮要走的路径（`--steps rehearsal`）和 `z6_z7_board.py` 的 z6、z7 都在实板上演练了一遍（**没有断电，不是 Z2/Z6/Z7 的数据**，记录在 `logs/boards/rehearsal_*/`），据此修掉了它。
- 为了把数据放进新目录而不改动 `delivery_20261204`：`req1126_board.py` 加了 `--copies-dir`，`verify_delivery.py` 和 `record_module_sha256.py` 加了 `--c1-delivery`。

## 目录

```
copies/
  README.md, reads/              C2：7 个 int8 数组、meta.json
  enrollment_copy1.json         C3
zybo/
  boards.json                    Z1
  module/                        Z3 的源码（与上一批逐字节相同）、SHA-256、PC 与板上的测试输出；Z4 的 enrollment.json；Z5 的 calibration.json
  tools/                         本批用的工具（含相对上一批的修改）和它们的 PC 测试
  power_cycle/ timing/ interface/   Z2、Z6、Z7（未采集，各有一页说明）
jetson/
  binding/                       J1 的四个模块配置、切换命令和它调用的脚本（按 192.168.2.99 更新，未运行）
  results/ env/                  J2（未做）
logs/
  boards/<步骤>/                 每一步的 commands.jsonl（每条 SSH 命令及输出、时间）和产物
  boards/console_*.log           运行器的终端输出：01 check,prep；02 z4,z5；03 c2 失败的那一次；04 prep,c2,c3,seal；05 演练之后再次 seal
  boards/run_status.json         逐步结果与历史（含失败的那一次）
  boards/attempt_0145_before_the_session_restart/   更早一次被中断的 check/prep 的日志（没有读数）
  boards/rehearsal_z6_z7_same_boot/、rehearsal_power_cycle_same_boot/   工具在实板上的演练（同一次开机、没有断电，不是 Z2/Z6/Z7 的数据）
  boards/z1/                     Z1 的证据：USB 身份、MAC、三次 JTAG 尝试的输出、探针脚本和输出、主机的内核日志
  module/ tests_on_pc.txt、tests_on_board.txt
  tools/                         工具的 PC 测试输出、verify_delivery.txt
requirements_status.json
SHA256SUMS.txt
```

## 核对

```bash
python3 zybo/tools/verify_delivery.py . --c1-delivery ../delivery_20261204     # 格式、SHA-256、允许列表一致、没有密钥泄漏
cd delivery_20261222 && sha256sum -c SHA256SUMS.txt
```

构建机上的环境：`/tmp/opencode/venv`（Python 3.12，numpy 2.5.5，bchlib 2.1.3，pyftdi 0.57.2）；主机重启后它不在了就按这几个包重建。
