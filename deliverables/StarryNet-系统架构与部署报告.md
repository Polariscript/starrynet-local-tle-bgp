# StarryNet 系统架构与部署报告

2026-12-06

## 一、StarryNet 系统架构

StarryNet 是一个用容器模拟卫星互联网的实验平台。每颗卫星、每个地面站对应一个容器，容器之间用 Docker 网络和 Linux 流量控制模拟星间链路、星地链路，路由由 BIRD 负责。本次实验用 5 个轨道面、每面 5 颗卫星，加法兰克福和奥地利两个地面站，共 27 个节点。

### 1.1 基本组成

论文把系统分成 Observer、Synchronizer、Orchestrator 和统一 API 四部分，仓库里的代码和它们大致对应：

- Observer：`starrynet/sn_observer.py`，计算卫星位置、可见关系和链路时延，写出 `position/`、`delay/` 和 `Topo_leo_change.txt`。
- Synchronizer：`starrynet/sn_synchronizer.py`，串起建节点、建链、启动路由和事件调度，通过 SSH 操作 Docker 主机。
- Orchestrator：`starrynet/sn_orchestrater.py`，在 Docker 上创建容器网络，给接口命名，用 `tc netem` 设置时延、丢包和带宽。
- 统一 API：`example.py` 调用的 `StarryNet` 类方法，以及 `bin/sn` 命令行。

论文里的 Observer 还包含爬虫和数据库，Orchestrator 支持多机和 OpenvSwitch，这些在当前仓库里没有完整实现。本次工作只使用仓库已有的单机 Docker 路径。

### 1.2 一次实验的数据流

```text
config.json + example.py
        |
   StarryNet
   |-- Observer：position/、delay/、Topo_leo_change.txt
   |-- 生成 BIRD 配置 conf/bird-25-2/B*.conf
   |-- Docker Swarm 创建 27 个容器
   |-- 创建 50 条 ISL、2 条 GSL，配置接口和 tc
   |-- 启动 BIRD，等待 OSPF 收敛
   |-- 按秒推进 100 帧，更新时延、处理切换、Ping/iPerf
   |-- 清理容器和网络
```

节点编号 1–25 是卫星，26–27 是地面站。`position/<t>.txt` 每行是纬度、经度、高度；`delay/<t+1>.txt` 是 27×27 的时延矩阵，单位 ms，0 表示没有链路。BIRD 配置和链路创建都读同一份时延矩阵，所以换轨道数据不需要改后面的网络流程。

## 二、项目部署

### 2.1 服务器

实验在 Windows 11 的 Ubuntu 26.04 WSL2 里运行，使用 Ubuntu 内原生 Docker Engine 29.10.1，不是 Docker Desktop 的集成 Engine。先确认服务和 Swarm：

```bash
readlink -f "$(command -v docker)"
systemctl is-active docker
docker info --format '{{.Name}} {{.OSType}} {{.Swarm.LocalNodeState}}'
```

然后拉取节点镜像：

```bash
docker pull lwsen/starlab_node:1.0
```

这台机器的 dockerd 需要单独配置代理，否则 Swarm 会卡在 0/27。配置在 `/etc/systemd/system/docker.service.d/http-proxy.conf`，端口按本机代理修改。另外需要把 `net.bridge.bridge-nf-call-iptables` 设为 0，否则容器跨接口转发的路径不通。

### 2.2 客户端

Windows 侧准备 Python 3.12 虚拟环境，安装依赖：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r tools\requirements.txt
.\.venv\Scripts\python.exe -m pip install -e .
```

在 `config.json` 里填写 Ubuntu 的 SSH 地址、用户名和密码。`example.py` 不需要改，直接运行：

```powershell
.\.venv\Scripts\python.exe -u example.py
```

如果要指定 TLE：

```powershell
.\.venv\Scripts\python.exe -u example.py `
  --tle data\starlink-celestrak-2026-12-06.tle `
  --tle-start-utc 2026-12-06T05:16:44Z
```

### 2.3 启动前检查

`example.py` 初始化时会执行 `docker rm -f $(docker ps -a -q)`，清空目标 Engine 的所有容器。运行前确认 SSH 指向的是 WSL 原生 Engine，里面没有需要保留的容器。WSL 还需要关闭空闲自动关机，否则跑几分钟后 SSH 会断、容器会消失，具体见第七节。

## 三、跑通 example

原版 `example.py` 的流程是这样的：先创建 27 个容器，建立 50 条星间链路和 2 条星地链路，启动 BIRD OSPF，再按 `Topo_leo_change.txt` 推进 100 秒。运行期间做 Ping、iPerf3、路由表查询和链路故障/恢复，结束后删除容器和网络。

用仓库自带的合成星座运行时，27 个节点、OSPF 邻居、Ping/iPerf 和清理流程都能走通。合成星座在第 53 秒有一次星地切换，切换前后的几秒内 Ping 会短暂不可达，这是 OSPF 重新收敛造成的，不是链路一直不通。真实 TLE 运行时把切换放到第 99 秒，避开了 Ping 时段。

## 四、用真实 TLE 驱动星座

### 4.1 数据

数据来自 CelesTrak 的 Starlink 接口：

```text
https://celestrak.org/NORAD/elements/gp.php?GROUP=starlink&FORMAT=tle
```

本次下载文件为 `data/starlink-celestrak-2026-12-06.tle`，共 10,569 条记录，SHA-256 为 `edc8dc04...`。解析时校验每行长度和校验和，同一个 NORAD 编号只保留 epoch 最新的一条。

### 4.2 选星和时间窗

`starrynet/tle_driver.py` 从目录里选 25 颗真实卫星，条件是倾角 53° ± 1°、高度 550 ± 80 km、偏心率不超过 0.03、TLE epoch 距实验开始不超过 7 天。按 RAAN 把卫星分成轨道面，选 5 个面，每个面按相位选 5 颗，最终组成 5×5 网格，不伪造卫星参数。

只有卫星还不够，两个地面站必须在 100 帧内一直有可见卫星。`local_lab/select_tle_window.py` 从最新 epoch 起，每 6 分钟试一个起点，要求两个地面站全程连通且至少有一次切换。本次试了 69 个窗口，选定起始时间 2026-12-06T05:16:44Z，第 99 帧奥地利站从卫星 6 切到卫星 16。

### 4.3 接入代码

TLE 只改变 Observer 的数据来源，不改后面的建链和路由。改动如下：

- `starrynet/sn_utils.py` 增加 `--tle`、`--tle-start-utc` 参数，也可以写在 `config.json` 的 `TLE file`、`TLE start UTC` 里。
- `starrynet/sn_synchronizer.py` 把这两个参数传给 Observer。
- `starrynet/sn_observer.py` 的 `calculate_delay()` 在配置了 TLE 时调用 `write_tle_topology()`，否则走原来的合成轨道。
- `starrynet/tle_driver.py` 负责解析、选星、SGP4 传播和写 `position/`、`delay/`、`tle_metadata.json`。

### 4.4 验证和结果

`local_lab/verify_tle_topology.py` 用 Skyfield 独立重算采样帧的卫星位置和地面站可见性，结果与生成文件一致。检查结果：25 颗卫星、100 帧、每帧 50 条 ISL、2 条 GSL，切换记录只有第 99 帧。

真实 TLE 运行结果：

- 27 个节点、50 条 ISL、2 条 GSL，BIRD OSPF 正常。
- 46/46 Ping 成功，46/46 零丢包；Ping 26→27 平均 RTT 15.67 ms。
- iPerf3 成功，sender 7.01 Mbit/s，receiver 5.60 Mbit/s。
- 第 99 帧完成星地切换，退出码 0。

关于多倾角：仓库的配置只有一组倾角/高度，Observer 也是单壳层实现。按老师补充的说明，本次只用一个 53° 壳层。如果以后要支持多壳层，需要把配置和节点编号改成按壳层分组，这次没有做。

## 五、加载 BGP

### 5.1 实现

新增 `starrynet/sn_bgp.py`。`config.json` 的 `Intra-AS routing` 为 `BGP` 时，`create_links()` 完成之后读取每个容器实际的接口名和 IP，生成 eBGP 配置：

- 每个节点一个 ASN，卫星 65001–65025，地面站 65026–65027。
- 每条直连链路一条 BGP 会话，hold 9 秒、keepalive 3 秒、connect retry 1 秒。
- 每个节点用 `protocol static` 把自己的接口地址和可能的 GSL 地址注入为 `/32`，BGP 通告这些地址。
- kernel 只安装 BGP 路由，静态起源路由不会覆盖本机的直连路由。

BGP 配置在链路建好之后生成，是为了直接使用编排器分配的真实地址，不在 Observer 里重复算一遍 IP。

### 5.2 切换和验证

切换只需要改一行：

```json
"Intra-AS routing": "BGP"
```

改回 `OSPF` 就恢复原来的路径。BGP 运行结果：27 个节点，46/46 Ping 零丢包，iPerf3 sender 7.75 Mbit/s、receiver 4.05 Mbit/s，退出码 0。GS26 从 BGP 学到 GS27 的 `9.27.27.10/32`，下一跳是卫星 6。

OSPF 回归：27 份 `B*.conf` 和改前逐字节一致，`position`、`delay`、`Topo_leo_change.txt` 也逐字节一致；完整运行 46/46 Ping 有响应、45 个零丢包，iPerf3 成功，退出码 0。也就是说加 BGP 没有改变原来的 OSPF 路径。

限制：BGP 运行在第 99 秒切换时碰到了 `sn_establish_new_GSL()` 原有的接口查询竞态，报了一次 IndexError。Ping 已经在第 79 秒结束，所以 46/46 不受影响；切换后的 BGP 会话重建还没有实测。另外，BGP 没有实现 `LeastDelay` 策略，选路不一定和 OSPF 的 `cost 256` 一样。

## 六、UI 显示

UI 文件是 `dist/starrynet-ui-tle.html`，可以直接用浏览器打开。页面回放 100 帧真实 TLE 拓扑，显示星下点、ISL/GSL、地面站接入、卫星编号和轨道参数、星地切换记录。右侧“本次容器实验证据”显示 27 个节点、46/46 Ping、iPerf3 和退出码。

![真实 TLE 实验 UI](images/starrynet-ui-tle.png)

页面数据来自 `runs/celestrak-2026-12-06/tle-run/` 的 `position`、`delay`、`tle_metadata.json`、`run_state.json` 和 `run_evidence.json`。它是在实验结束后导出的离线回放，不轮询 Docker，不能当作实时监控。

## 七、遇到的问题

| 问题 | 原因 | 处理 |
|---|---|---|
| Swarm 卡在 0/27 | dockerd 没有拿到终端代理，镜像拉不下来 | 给 docker.service 配 `HTTP_PROXY`/`HTTPS_PROXY`，重启后预拉镜像 |
| Ping 全部 Network is unreachable | `net.bridge.bridge-nf-call-iptables=1` 阻断跨接口转发 | 设为 0，并用 sysctl.d 和 Docker `ExecStartPost` 持久化 |
| 跑几分钟后 SSH 断开、容器消失 | WSL 2.7 的 `instanceIdleTimeout` 默认 15 秒，发行版被自动关闭 | `%USERPROFILE%\.wslconfig` 设 `[general] instanceIdleTimeout=-1`，同时设 `vmIdleTimeout` |
| 上传 27 份配置时报 SSH 连接失败 | sshd 默认 `MaxSessions 10` | 设 `MaxSessions 200`、`MaxStartups 100:30:200` |
| BIRD 报 `Unknown character` | Windows 写出的配置是 CRLF，BIRD 不接受 `\r` | `print_conf()` 写文件时指定 `newline="\n"` |
| 运行后链路网络删不干净 | 清理判断里 `"Le"` 恒为真 | 改成 `if "La" in line or "Le" in line or "GS" in line` |

还有两个小问题：TLE 计算让 SSH 空闲约一分钟后连接会被回收，已在 `sn_init_remote_machine()` 里加了 `set_keepalive(15)`；Windows 下 `os.system("rm ...")` 会打印“不是内部或外部命令”，只是噪声，不影响运行。

## 参考

1. StarryNet 仓库：https://github.com/SpaceNetLab/StarryNet
2. StarryNet, NSDI 2023：https://www.usenix.org/system/files/nsdi23-lai-zeqi.pdf
3. CelesTrak Starlink TLE：https://celestrak.org/NORAD/elements/gp.php?GROUP=starlink&FORMAT=tle
4. WSL 配置说明：https://learn.microsoft.com/en-us/windows/wsl/wsl-config
5. BIRD 路由守护进程：https://bird.network.cz/
