# J1 绑定测试（板 1 的四个模块配置和切换命令）

**状态：前置的 Z4（板 1 的正式登记）、Z5（c 和 `T_fix`）、C3（副本 1 的登记）已在 `delivery_20261222` 完成，板上的登记映像已删除；测试本身还没有跑。** 它还需要两样本批没有的东西：板 1 的一次真断电（要有人在场）和一台经以太网连到板 1 的 Jetson Orin NX（构建机的网口上只看到板 1，没有 Jetson）。

## 链路

Jetson 经以太网连接板 1 的部署服务：TCP，板 1 的 3041 和 3043 端口（`module_client.py --host <板 1 地址> --port …`）。切换命令还要从 Jetson 经 SSH（22 端口，密钥登录 `xilinx@<板 1 地址>`，板上 sudo 免密）控制板子。

板 1 的网络配置（本批在板上读到的 `/etc/network/interfaces.d/eth0`）：`eth0` 用 DHCP，另有静态别名 `eth0:1 = 192.168.2.99/24`。所以断电重新上电后，即使链路上没有 DHCP 服务，板子也一定有 `192.168.2.99`。四个模块配置和两条 Jetson 脚本因此都用 **`192.168.2.99`**（脚本里可以用环境变量 `BOARD` 改）。两种搭法：

1. Jetson 用网线直连板 1：Jetson 的网口配一个 `192.168.2.0/24` 里的静态地址（如 `192.168.2.1/24`），不运行 DHCP。板子启动后只有 `192.168.2.99`。
2. Jetson、板 1 和构建机接在同一台交换机上，构建机上运行 DHCP 服务（需要 sudo）把 `192.168.1.2` 给板子。这时板子两个地址都有，`192.168.2.99` 照样可用。

两种搭法里 Jetson 都要能 `ssh xilinx@192.168.2.99`（先把 Jetson 的公钥放到板上的 `~/.ssh/authorized_keys`；板子的 SSH 主机密钥在镜像里是固定的，不随上电变化）。

## 四个模块配置

格式同 `jetson_package/configs/module_hardware.example.json`。`module_client.py`（在 `zybo/module/`）要在运行目录里能被 `python3` 找到。

| 文件 | bitstream | 板上的服务 | 登记文件 | 回复里的 `device_id` |
|---|---|---|---|---|
| `owner.json` | 冻结 | 3041，OCM `0xFFFE8000` | 板 1 的 `enrollment_210251A08870.json`（Z4） | `210251A08870` |
| `modified.json` | 冻结 | 3043，OCM `0xFFFE9000` | 板 1 的登记的副本，`ecc_hex` 改了 1 个字节（`make_modified_enrollment.py`） | `210251A08870` |
| `other.json` | 副本 1 | 3041，OCM `0xFFFE8000` | 副本 1 的 `enrollment_copy1.json`（C3） | `210251A08870-copy1` |
| `moved.json` | 副本 1 | 3043，OCM `0xFFFE9000` | **板 1 的**登记（Z4） | `210251A08870` |

`wrong` 用 `owner` 的配置（同一服务，另一个随机口令），不需要单独的配置。

## 脚本

| 文件 | 在哪里运行 | 做什么 |
|---|---|---|
| `board_deploy.sh` | 板上（root） | `stop`：停掉板上所有占用 PL 的进程。`start <bitstream> PORT=OCM页=登记.json …`：先停，再依次启动部署服务，第一个从 bitstream 配置 PL，后面的用 `--no-program`；每个服务都用板上 `calibration.json` 里的 c（4045）和 `T_fix`（2.1 s）；每个端口都能接受连接后以 0 返回 |
| `start_owner_modified.sh` | Jetson | 把 `board_deploy.sh` 和 `make_modified_enrollment.py` 放到板上，生成改动过的登记，加载冻结 bitstream，启动 `owner` 和 `modified` |
| `switch_to_copy1.sh` | Jetson（`--switch-cmd`） | 先停掉板 1 上的全部部署服务，再加载副本 1 的 bitstream，然后启动 `other`（3041）和 `moved`（3043）；两个服务都能接受连接后以退出码 0 返回 |
| `make_modified_enrollment.py` | 板上 | 生成 `ecc_hex` 第一个字节取反一位的登记副本；只改这一个字段 |
| `test_binding_tools.py` | 构建机 | 对着假的部署服务演练 `board_deploy.sh`（`start` / `status` / `stop`、失败时的退出码），并核对四个配置和两条 Jetson 脚本；5 项通过（`logs/tools/test_binding_tools_on_pc.txt`） |

`test_binding_tools.py` 没有覆盖需要 SSH 的两条脚本本身（`switch_to_copy1.sh`、`start_owner_modified.sh` 只做了语法检查和内容核对）；它们也没有在真实的板子和 Jetson 上运行过。

## 步骤

```bash
# 0. 构建机：板上的一切已经就绪（delivery_20261222：Z3 板上测试、Z4、Z5、C2、C3、seal）
# 1. 有人在场：板 1 真断电、重新上电（不少于 60 s）
# 2. Jetson：文件和口令（口令文件不要交付）
mkdir -p ~/binding && cp delivery_20261222/jetson/binding/{*.sh,*.py,*.json} delivery_20261222/zybo/module/module_client.py ~/binding/
head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > ~/binding/passphrase.txt; echo >> ~/binding/passphrase.txt
# 3. Jetson：加载冻结 bitstream，启动 owner 和 modified（板上工作目录 /home/xilinx/puf/req1126_20261204 在 SD 卡上，断电后仍在）
bash ~/binding/start_owner_modified.sh
# 4. Jetson：绑定测试（脚本先跑 owner、wrong、modified，执行一次切换命令，再跑 other、moved）
cd jetson_package
python scripts/run_root_module_binding.py --owner ~/binding/owner.json --modified ~/binding/modified.json \
    --other ~/binding/other.json --moved ~/binding/moved.json --switch-cmd "bash ~/binding/switch_to_copy1.sh" \
    --passphrase-file ~/binding/passphrase.txt --trials 20 --context 2048 --model-cache-dir $M \
    --out root_module_binding_qwen3_orin.json
rm ~/binding/passphrase.txt
# 5. 把输出 JSON 放到 delivery_20261222/jetson/binding/
```

`run_root_module_binding.py` 用需求"冻结的输入"里的版本（SHA-256 `14004622…6ae5`，带 `--switch-cmd`）。

## 注意

- 两个部署服务共用 PL 的寄存器：不要同时向 3041 和 3043 发 unlock。绑定脚本是顺序访问的。
- 每个服务都带 `--t-fix 2.1`，unlock 的往返时间约等于 2.1 s 加网络和进程启动的开销；`timeout_seconds: 60` 足够。
- 切换命令之后板子上是副本 1 的 bitstream；测试做完要重新加载冻结 bitstream（构建机上 `req1126_board.py --steps seal` 会停掉服务并回到冻结 bitstream）。
- 板 1 断电后重新上电时，构建机一侧只有 `192.168.2.99` 能连上板子（`192.168.1.2` 是构建机上 DHCP 给的地址，本批没有运行 DHCP 服务）。
