# Zybo 根模块（req_1126 的 Z3–Z5）：2026-12-22 批

本批交付的是板 1 加电后在板上得到的三样结果；源码没有改，与 `delivery_20261204/zybo/module` 逐字节相同（SHA-256 见 `sha256_after_z3.json`，Z3 六条要求的实现和协议仍见那边的 `README.md`）：

| 文件 | 条目 | 内容 |
|---|---|---|
| `enrollment_210251A08870.json` | Z4 | 板 1 的正式登记：`lanes [0,1,2,3]`、`t 64`、`m 13`、`device_id 210251A08870`，冻结 bitstream。只有 7 个公开字段和 `tag_hex`；SHA-256 `033ab2feba23ef88e8dc294338b240207006988e9ae9d6ff79ce99886bfdea0f` |
| `calibration.json` | Z5 | **c = 4045**，**`T_fix` = 2.1 s**，以及全部实测值 |
| `../logs/module/tests_on_board.txt` | Z3 | 46 项测试在板 1 上跑的结果（Python 3.6.5 / numpy 1.13.3 / bchlib）：**OK** |
| `../logs/module/tests_on_pc.txt` | Z3 | 同一套测试在构建机上重跑：46 项，OK |

其余文件（源码、`frozen/`、K、X）同上一批。

## Z4 正式登记

- 登记映像先做一次 `--dry-run`（读 9 遍 K，不写文件），再做正式登记（再读 9 遍，逐位多数投票）。两段各 9 次读数，每次读一遍 K（4096 × 4 条 lane）约 0.54 s。
- 只输出了 `enrollment.json`；w、r 和每一遍的原始响应都没有写出。登记文件以只读方式创建一次。
- 登记之后，Z5 的标定用这份登记连续做了 20 次 unlock，**20 次全部成功**：说明后续重新读 K 时，BCH(64, 13) 每次都能把读到的字纠回到登记时的字。
- 板上的登记映像随后由 `seal` 步骤删除（`../logs/boards/seal/`）。

## Z5 标定

| 量 | 值 | 怎么得到 |
|---|---|---|
| c | **4045** | 用部署服务自己的 `unlock_key()`，随机的一次性根值，c 取到 10 次运行中每一次的 `kdf_s` 都不低于 1.0 s：最小 1.079 s，中位 1.081 s，最大 1.108 s（每次迭代约 267 µs） |
| `T_fix` | **2.1 s** | 部署映像带 `--measure`，c = 4045，20 次成功的 unlock。每次"收到请求到算完 k_u"= `acquire_s + fe_s + kdf_s`：20 次里最大 1.735 s（读 K 约 0.543 s，纠错与标签约 0.057 s，KDF 约 1.08 s）；1.735 × 1.2 = 2.08，向上取整到 0.1 s 得 2.1 s |

副本 1 的部署服务用同一组 c 和 `T_fix`（C3 的验证和 J1 都是这样启动的）。标定过程中没有发 derive，没有产生密钥；口令是随机的一次性值，不记录。

## 板上的用法（同上一批，数字来自本批）

```bash
D=/home/xilinx/puf/req1126_20261204            # 板上的工作目录（req1126_board.py prep 上传，名字沿用 12-04）
P="sudo -n env PYTHONPATH=/home/xilinx/.local/lib/python3.6/site-packages PYTHONDONTWRITEBYTECODE=1 python3"
BIT=/home/xilinx/puf/system_wrapper_apuf_ff_20260917.bit
RES=/home/xilinx/puf/puf_server_apuf_ff_20260917.py
# 部署服务（每次上电后；登记映像已经不在板上，不要再登记）
$P $D/module/module_serve.py --enrollment $D/out/enrollment_210251A08870.json --k $D/module/challenges_K.npy \
    --research $RES --bit $BIT --iterations 4045 --t-fix 2.1 --port 3041
```

## 怎么得到的

板上步骤由 `../tools/req1126_board.py` 执行，每一条 SSH 命令连同输出和时间都记在 `../logs/boards/<步骤>/commands.jsonl`：

```bash
cd delivery_20261222
/tmp/opencode/venv/bin/python zybo/tools/req1126_board.py --out . --copies-dir ../delivery_20261204/copies/build --steps prep,c2,c3,seal --yes
# 本批实际是分三次跑的：check,prep → z4,z5 --yes → prep,c2,c3,seal --yes（中间修了 zybo_board.py 的一个缺陷，见 ../README.md）
```
