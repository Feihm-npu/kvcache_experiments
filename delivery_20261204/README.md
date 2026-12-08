# delivery_20261204：req_1126 在板 1 上的实验

需求：`req_1126/README.md`（2026-12-04 拉取）。这一批**只完成了构建机上的部分**：C1（三个同布局副本）和 Z3 的修改与 PC 测试。板上的部分都没有做，因为板 1 自 2026-11-30 15:49:52 起断电：主机的内核日志里到板子的网口链路从那一刻起一直是断的，板载 JTAG 线缆上也没有加电的器件（`logs/boards/z1/`）。我没有办法远程给板子加电。

逐项状态见 `requirements_status.json`。

## 需要有人做的

1. **给板 1 加电**，并让构建机连得上它：主机上运行 DHCP 服务（需要 sudo），或者事先给板子配静态地址。
2. 在构建机上运行一条命令，它按需求的顺序做完板上不需要断电的部分（上传并核对文件、在板上跑测试、Z4 正式登记、Z5 标定、C2 副本读取、C3 副本 1 登记、删除板上的登记映像）：

   ```bash
   cd delivery_20261204
   /tmp/opencode/zybo_venv/bin/python zybo/tools/req1126_board.py --out . --steps check      # 只看前置条件
   /tmp/opencode/zybo_venv/bin/python zybo/tools/req1126_board.py --out . --steps all --yes
   /tmp/opencode/zybo_venv/bin/python zybo/tools/read_device_dna.py --out zybo/device_dna.json  # Z1 的 Device DNA
   ```

3. 有人在场时做真断电：Z2（40 次）、Z6、Z7，工具见 `zybo/tools/README.md`。同时读一下板上的印字标签（Z1）。
4. 在 Jetson 上做 J1（说明见 `jetson/binding/README.md`）和 J2。

**这些工具都还没有在真实的板子上运行过。** 能在主机上验证的部分（步骤顺序、文件落位、失败时的退出码、一次性保护、对着真实的部署映像跑 Z6/Z7 的流程）都验证过，记录在 `logs/tools/`。第一次在板上运行时请先跑 `--steps check` 和 `--steps prep`。

## 各条目

| 编号 | 状态 | 说明 |
|---|---|---|
| C1 | done | checkpoint 核对通过；三个副本，偏移 (0,+50)、(0,−15)、(0,+60)；延迟表有偏差，见下 |
| C2 | blocked | 板 1 断电；工具已备好 |
| C3 | blocked | 板 1 断电；工具已备好 |
| Z1 | partial | 序列号已记录；MAC 取自 11-24 的快照；Device DNA 和印字标签没有读 |
| Z2 | blocked | 需要有人做 40 次真断电；工具已按本批要求改好 |
| Z3 | partial | 修改完成，PC 上 46 项测试通过；板上的一次测试待跑 |
| Z4 | blocked | 板 1 断电 |
| Z5 | blocked | 板 1 断电 |
| Z6 | blocked | 需要真断电；工具已备好 |
| Z7 | blocked | 需要真断电；工具已备好 |
| J1 | blocked | 前置条件未满足；四个配置和切换命令已备好 |
| J2 | not_started | 需要 Jetson |

## C1 要点（详见 `copies/build/README.md`）

- 0917 的 routed checkpoint 能逐字节重新生成冻结 bitstream 的配置数据。
- 合法偏移有 30 个（dY = −15 和 34 到 62），不是只有一个。对这 30 个都做了完整构建和延迟表，交付的是延迟表与原设计差别最小的三个。
- 每个副本的单元位置、引脚对应、布线都是原设计的精确平移并已固定。
- **偏差：延迟表不是每一行都与原设计相同。** 单元的输入脚到输出脚延迟在三个副本里都逐行相同；布线延迟有 26、48、66 行不同（共 1,049 行），launch 寄存器的两条时序检查弧不同。这是 Vivado 时序模型里连线延迟随位置的变化。对仲裁器的影响：模型里每条 lane 的上下路到达时间差变化了 2 到 232 ps。副本能否当作"另一块同型号芯片"，需要你们判断。
- 搬移范围比需求列出的多了三样（末级的两个 LUT1 和它们的网、launch 网的第 9 个负载），理由写在 `copies/build/README.md` 第 2 节，请确认。

## Z3 要点（详见 `zybo/module/README.md`）

- 失败的 unlock 也走完全程：用 w' 代替 w 继续算，用随机值代替 r，照常做 c 次 KDF 迭代。
- 回复在收到请求后固定的 `T_fix` 发出，成功与失败相同；超过 `T_fix` 时立即回复并计入 `overrun`。
- `--measure` 默认关闭；关闭时回复和日志里没有耗时。
- bitstream 允许列表只含冻结 bitstream 和三个副本（按整个文件的 SHA-256），列表外的拒绝启动。
- 修改后的 SHA-256 在 `zybo/module/sha256_after_z3.json`：`module_core.py` `80e8b35a…dd8e`，`module_serve.py` `38970f27…5b64`。

## 目录

```
copies/build/        C1：checkpoint 核对、偏移扫描、三个副本的 bitstream 和 routed checkpoint、
                     原设计和每个副本的单元位置表与延迟表、逐行比较、全部合法偏移的延迟偏差
copies/reads/        C2（未采集）
jetson/binding/      J1 的四个模块配置、切换命令和它调用的脚本（未运行）
jetson/results/ env/ J2（未做）
logs/                C1 的构建日志、PC 测试输出、工具测试输出、板子断电状态的证据
zybo/boards.json     Z1
zybo/module/         Z3 修改后的源码、SHA-256、测试；Z4、Z5 的文件在采集后放这里
zybo/tools/          板上步骤的工具
zybo/power_cycle/ timing/ interface/   Z2、Z6、Z7（未采集）
requirements_status.json
SHA256SUMS.txt
```

## 核对

```bash
python3 zybo/tools/verify_delivery.py . --sha     # 格式、SHA-256、三处允许列表一致、没有密钥泄漏
```
