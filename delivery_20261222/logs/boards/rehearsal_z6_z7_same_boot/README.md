# 工具演练：z6_z7_board.py 在真实板子上走通了，但**这不是 Z6、Z7 的数据**

2026-12-22 02:30–02:34 +08:00，`boot_id b0ba8bdc-2c46-4844-97f8-1f78af736e72`，也就是 Z4、Z5、C3 所在的同一次开机。Z6 和 Z7 要求"真断电并重新上电之后"测量，这里没有断电，所以：

- `zybo/timing/`、`zybo/interface/` 仍是空的，Z6、Z7 仍标为 blocked；
- 这个目录里的东西只是证明工具在实板上能跑通（上一批的工具有两处只在实板上才暴露的缺陷），并留下它跑出来的原始输出，供核对工具的行为。**分析时不要把它当作 Z6 / Z7。**

跑法：把本交付目录复制到构建机的临时目录，在副本里执行 `zybo/tools/z6_z7_board.py --out . --board-host xilinx@192.168.1.2 --steps z6,z7`（输出落在副本里，再拷到这里）。

| 文件 | 内容 |
|---|---|
| `console.log` | 运行器的终端输出 |
| `z6/`、`z7/` | 每条 SSH 命令及输出（`commands.jsonl`）、板上部署服务的日志 |
| `outputs_not_z6_z7/unlock_timing_210251A08870.json`、`closure_210251A08870.json` | 工具按 Z6、Z7 的格式写出的文件（未断电） |
| `run_status_of_the_rehearsal_copy.json` | 副本的 run_status.json，末尾两条是这次演练 |

演练里看到的（仅说明工具行为）：Z6 第 1 组 20 次 unlock 的分步计时为读 K 0.543–0.565 s、纠错与标签 0.056–0.061 s、KDF 1.083–1.144 s，unlock 往返 2.123–2.124 s（`T_fix` 2.1 s 加进程启动），derive 往返约 0.023 s；第 2 组 20 次成功和 20 次失败的 unlock 往返都在 2.123–2.125 s，两个服务的 `overrun` 都是 0。Z7：100 条研究协议命令全部被拒，每条带 1 个挑战、共 100 个，被拒命令读 PUF 的次数为 0，之后一次 unlock 仍成功。

演练之后板子用 `req1126_board.py --steps seal` 回到冻结 bitstream 加冻结研究服务（`console_05_seal_after_rehearsal.log`）。
