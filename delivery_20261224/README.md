# delivery_20261224：对 delivery_20261222 的状态更新（没有新的采集）

需求方在 2026-12-24 确认**不需要 Device DNA**。按需求"不要修改已有目录"，`delivery_20261222` 没有改动，这次更新放在这个新目录里。本目录没有任何新的测量数据。

## 改了什么

| 条目 | 2026-12-22 | 现在 |
|---|---|---|
| Z1 | partial：Device DNA 没有读到，印字标签没有人读 | partial：Device DNA **需求方确认不需要**，不再作为缺口；只剩板上的印字标签没有人读 |
| 其余 11 项 | — | 状态不变 |

各项的现状、缺口和证据位置见 `requirements_status.json`（它取代 `delivery_20261222/requirements_status.json`；证据路径相对于 `delivery_20261222`）。板子标识的记录在 `zybo/boards.json`，它是 `delivery_20261222/zybo/boards.json` 加上这一条决定，两次读取 Device DNA 尝试的记录也保留在里面。

## 对后续的影响

- 板上 JTAG 线缆（JTAG-SMT2 的 FT232H，在 2026-12-22 最后一次实验后失去响应）不需要再处理：Z2、Z6、Z7、J1、J2 都不经过它，只经网口和 FPGA Manager。
- 板子本身一直正常。2026-12-24 14:47 核对（`logs/board_state_20261224.txt`）：仍在 2026-12-22 采集的那一次开机里（连续运行约 66.6 小时），PL 为冻结 bitstream，冻结研究服务在 3040 端口，PL 上没有别的进程。

## 还要做的

命令都在 `delivery_20261222/README.md`"需要有人做的"一节（工具也在那里）：

1. Z2：有人在场做 40 次真断电，每次不少于 60 s。
2. Z6、Z7：在 Z2 最后一次上电之后紧接着做。
3. Z1：抄一下板上的印字标签（拍照或抄写）。
4. J1、J2：Jetson 经以太网连到板 1。Jetson 不在构建机上，要从它所在的机器运行（`delivery_20261222/jetson/binding/README.md` 和需求里 J2 的命令）。

板子重新上电后只有 `192.168.2.99` 能连上，除非构建机上运行了 DHCP 服务。

## 目录

```
requirements_status.json      12 项的现状（取代 delivery_20261222 的那一份）
zybo/boards.json              Z1：板子标识，含 Device DNA 的决定
logs/board_state_20261224.txt 2026-12-24 对板子状态的核对
SHA256SUMS.txt
```

## 核对

```bash
cd delivery_20261224 && sha256sum -c SHA256SUMS.txt
```
