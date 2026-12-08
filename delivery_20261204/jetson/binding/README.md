# J1 绑定测试（板 1 的四个模块配置和切换命令）

**状态：准备好的配置和脚本，测试没有跑。** 前置条件都还没有满足：板 1 在本批期间断电，Z4（板 1 的正式登记）、Z5（c 和 `T_fix`）、C3（副本 1 的登记）都没有做；J1 还要求先做一次真断电。

## 链路

Jetson 经以太网连接板 1 的部署服务：TCP，板 1 的 3041 和 3043 端口（`module_client.py --host 192.168.1.2 --port …`）。切换命令还要从 Jetson 经 SSH（22 端口，密钥登录 `xilinx@192.168.1.2`，板上 sudo 免密）控制板子。两种搭法：

1. Jetson、板 1 和构建机接在同一台交换机上，板 1 的地址由构建机上的 DHCP 服务分配（`192.168.1.2`）；
2. Jetson 用网线直连板 1，Jetson 的网口配静态地址 `192.168.1.1/24`，板子配静态地址 `192.168.1.2`（板子默认用 DHCP，断电后要有地址才能连上，见需求"冻结的输入"）。

两种搭法里 Jetson 都要能 `ssh xilinx@192.168.1.2`（先把 Jetson 的公钥放到板上的 `~/.ssh/authorized_keys`）。

## 四个模块配置

格式同 `jetson_package/configs/module_hardware.example.json`。`module_client.py` 要在运行目录里能被 `python3` 找到。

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
| `board_deploy.sh` | 板上（root） | `stop`：停掉板上所有占用 PL 的进程。`start <bitstream> PORT=OCM页=登记.json …`：先停，再依次启动部署服务，第一个从 bitstream 配置 PL，后面的用 `--no-program`；每个服务都用 `calibration.json` 里的 c 和 `T_fix`；每个端口都能接受连接后以 0 返回 |
| `start_owner_modified.sh` | Jetson | 把 `board_deploy.sh` 和 `make_modified_enrollment.py` 放到板上，生成改动过的登记，加载冻结 bitstream，启动 `owner` 和 `modified` |
| `switch_to_copy1.sh` | Jetson（`--switch-cmd`） | 先停掉板 1 上的全部部署服务，再加载副本 1 的 bitstream，然后启动 `other`（3041）和 `moved`（3043）；两个服务都能接受连接后以退出码 0 返回 |
| `make_modified_enrollment.py` | 板上 | 生成 `ecc_hex` 第一个字节取反一位的登记副本；只改这一个字段 |
| `test_binding_tools.py` | 构建机 | 对着假的部署服务演练 `board_deploy.sh`（`start` / `status` / `stop`、失败时的退出码），并核对四个配置和两条 Jetson 脚本；5 项通过 |

`test_binding_tools.py` 没有覆盖需要 SSH 的两条脚本本身（`switch_to_copy1.sh`、`start_owner_modified.sh` 只做了语法检查和内容核对）。

## 步骤

```bash
# 0. 构建机：板上的准备（上传、Z4、Z5、C2、C3、删除登记映像）
cd delivery_20261204
python3 zybo/tools/req1126_board.py --out . --steps all --yes
# 1. 有人在场：板 1 真断电、重新上电
# 2. Jetson：文件和口令（口令文件不要交付）
mkdir -p ~/binding && cp delivery_20261204/jetson/binding/{*.sh,*.py,*.json} delivery_20261204/zybo/module/module_client.py ~/binding/
head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > ~/binding/passphrase.txt; echo >> ~/binding/passphrase.txt
# 3. Jetson：加载冻结 bitstream，启动 owner 和 modified
bash ~/binding/start_owner_modified.sh
# 4. Jetson：绑定测试（脚本先跑 owner、wrong、modified，执行一次切换命令，再跑 other、moved）
cd jetson_package
python scripts/run_root_module_binding.py --owner ~/binding/owner.json --modified ~/binding/modified.json \
    --other ~/binding/other.json --moved ~/binding/moved.json --switch-cmd "bash ~/binding/switch_to_copy1.sh" \
    --passphrase-file ~/binding/passphrase.txt --trials 20 --context 2048 --model-cache-dir $M \
    --out root_module_binding_qwen3_orin.json
rm ~/binding/passphrase.txt
# 5. 把输出 JSON 放到 delivery_20261204/jetson/binding/
```

`run_root_module_binding.py` 用需求"冻结的输入"里的版本（SHA-256 `14004622…6ae5`，带 `--switch-cmd`）。

## 注意

- 两个部署服务共用 PL 的寄存器：不要同时向 3041 和 3043 发 unlock。绑定脚本是顺序访问的。
- 每个服务都带 `--t-fix`，unlock 的往返时间约等于 `T_fix` 加网络和进程启动的开销；`timeout_seconds: 60` 足够。
- 切换命令之后板子上是副本 1 的 bitstream；测试做完要重新加载冻结 bitstream（`req1126_board.py --steps seal` 会停掉服务并回到冻结 bitstream）。
