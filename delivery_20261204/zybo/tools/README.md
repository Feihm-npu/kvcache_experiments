# zybo/tools：板 1 这一批用的主机侧工具

除 `zybo_board.py` 在板上运行外，其余都在构建机上运行（Python 3.10+，`numpy`；`read_device_dna.py` 另需 `pyftdi`）。它们经 SSH 控制板子，每条命令连同输出和时间都写进 `logs/boards/<步骤>/commands.jsonl`。

**状态**：板 1 在本批期间断电（2026-11-30 15:49:52 起网口无链路，JTAG 链上没有加电的器件），所以这些工具都**还没有在真实的板子上运行过**。能在主机上验证的部分已验证：状态机、步骤顺序、文件落位、元数据、失败时的退出码，见下表最后一列和 `../../logs/tools/`。

| 工具 | 对应条目 | 做什么 | 主机上的验证 |
|---|---|---|---|
| `req1126_board.py` | Z3（板上测试）、Z4、Z5、C2、C3 | 板上步骤的总入口：`check`（前置条件）→ `prep`（上传、核对 SHA-256、在板上跑测试）→ `z4`（正式登记，一次）→ `z5`（标定 c 和 `T_fix`）→ `c2`（同一次开机内：冻结 bitstream K×9，每个副本 K×9 和 X×1，再加载冻结 bitstream）→ `c3`（副本 1 登记，一次）→ `seal`（从板上删除登记映像，板子留在冻结 bitstream 上）。`--steps all --yes` 按此顺序执行 | `test_req1126_board.py`：用一台模拟的板子（与 SSH 相同的命令面）跑完整顺序、一次性保护、失败记录、允许列表之外的 bitstream、板子不可达，共 5 项 |
| `zybo_board.py` | C2、Z2 | 板上采集：`snapshot`、`read`（原始 lane 读数）、`sweep`、`load`。本批改动：bitstream 的核对从单一 SHA 改为允许列表（冻结 + C1 副本），`--bit` 指明研究服务用的文件，读数记录里带 bitstream 的路径、SHA-256 和名称。仍在 Python 3.6 下可运行 | 语法检查（3.6）；`check_service` 对冻结、副本、错误 SHA、`--no-program` 的分支 |
| `z6_z7_board.py` | Z6、Z7 | 真断电之后：Z6 两组（`--measure` 开：20 次 unlock 的分步计时和 20 次 derive 往返；关：20 次成功和 20 次失败的 unlock 往返与 `overrun`），Z7（100 条带挑战集 X 挑战的研究模式命令，全部应被拒，随后一次 unlock） | `test_z6_z7_board.py`：对真实的部署映像（模拟 PUF，回环）跑 z6、z7，共 3 项 |
| `power_cycle_campaign.py` | Z2 | 40 次真断电（室温，每次不少于 60 s），每次上电后用冻结研究服务读一遍 K，按 lane 输出；输出位置改为 `zybo/power_cycle/` | `test_power_cycle.py` 8 项（假板子、假时钟） |
| `read_device_dna.py` | Z1 | 经板载 JTAG-SMT2 读 57 位 Device DNA（JTAG 指令 `XSC_DNA`）。读不到加电的器件时报告 `no_tap` | 未加电的板上跑过 `no_tap` 分支；**读取分支还没有在加电的板子上验证过** |
| `record_module_sha256.py` | Z3 | 生成 `zybo/module/sha256_after_z3.json` | 已运行 |
| `verify_delivery.py` | 交付 | 核对交付目录的格式、SHA-256、各处允许列表一致、没有密钥泄漏；`--make-sha` 生成 `SHA256SUMS.txt`，`--sha` 复核 | 已运行 |
| `host_common.py` | — | SSH 记录与文件传输的公共部分（上一批） | 上一批在实板上用过 |

## 板子加电之后

```bash
cd delivery_20261204
/tmp/opencode/zybo_venv/bin/python zybo/tools/req1126_board.py --out . --steps check     # 只看前置条件
/tmp/opencode/zybo_venv/bin/python zybo/tools/req1126_board.py --out . --steps all --yes  # prep, z4, z5, c2, c3, seal
/tmp/opencode/zybo_venv/bin/python zybo/tools/read_device_dna.py --out zybo/device_dna.json
# 有人在场做真断电：
/tmp/opencode/zybo_venv/bin/python zybo/tools/power_cycle_campaign.py --out . --serial 210251A08870 --power operator
/tmp/opencode/zybo_venv/bin/python zybo/tools/z6_z7_board.py --out . --steps z6,z7
```

`check` 会说明缺什么。板子重新上电后需要拿到地址：主机上运行 DHCP 服务（需要 sudo：`sudo dnsmasq -C /tmp/opencode/dnsmasq_fpga.conf`），或者事先给板子配静态地址。
