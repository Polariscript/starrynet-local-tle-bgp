# StarryNet（中文 README）

StarryNet：用于卫星互联网星座网络仿真的实验框架。

## StarryNet 是什么？

StarryNet 可在指定时长内，对自定义卫星星座和地面站组成的网络进行仿真，并在运行期间执行路由。使用 StarryNet 可以测试节点之间的连通性、带宽和丢包情况，查看节点路由状态，也可以人为设置某些链路故障。

## 项目包含什么？

1. 配置文件：<code>config.json</code>。
2. API 库：<code>starrynet</code>。
3. 使用 API 运行实验的示例：<code>example.py</code>。
4. 安装文件：<code>setup.py</code> 和 <code>./bin/sn</code> 命令行工具。

## 运行准备

文档列出的环境要求：CentOS 7.9.2009 或更高版本、Docker 20.10.17 或更高版本、Python 3.6 或更高版本。

1. 项目说明还提到支持 CentOS 7.9.2009，以及 Python 3 或 Python 2；也支持 Ubuntu 20.04 LTS（以及 18.04）。
2. 在运行仿真的机器上安装 Docker。

> 版本说明：原 README 对 Python 版本的说法前后不完全一致（前文写 Python 3.6+，后文又写 Python 2 或 3）。建议以实际依赖和运行环境测试结果为准。

## 安装

原 README 建议运行：

<pre><code>bash ./install.sh</code></pre>

此脚本用于安装命令行工具 <code>sn</code>。原 README 列出的依赖名称有 setuptools、xlrd、copy、argparse、time、numpy、random、requests、math、Skyfield、SGP4、datetime 和 Paramiko；原文给出的示例安装命令为：

<pre><code>python3 -m pip install setuptools xlrd copy argparse time numpy random requests math skyfield sgp4 datetime paramiko</code></pre>

> 补充：仓库中的 <code>install.sh</code> 会安装 Python、Docker，并从 <code>tools/requirements.txt</code> 安装依赖，之后安装项目本身；这与原 README 对依赖安装的描述不完全相同。该脚本会修改系统环境并使用 sudo，建议先阅读脚本，在专用 Linux 环境中确认后再运行。

## 如何使用？

### 1. 准备工作目录和配置

在 <code>config.json</code> 中填写用于运行仿真的远程机器 IP、用户名和密码。将 <code>config.json</code>、<code>starrynet</code> 目录和 <code>example.py</code> 放在同一个工作目录中。

> 仓库自带的 <code>config.json</code> 含有示例远程连接字段。使用前请替换为你自己可访问的机器参数，不要直接使用仓库中的示例账号信息。

### 2. 配置星座并启动仿真

如需自定义星座，请复制 <code>config.json</code> 并按仿真环境填写参数，包括星座名称、轨道数、每轨卫星数、地面站数、每个地面站连接的地面用户数等。

README 指出的可配置字段包括：

- <code>Name</code>：星座名称；
- <code>Altitude (km)</code>：轨道高度；
- <code>Cycle (s)</code>：轨道周期；
- <code>Inclination</code>：轨道倾角；
- <code>Phase shift</code>：相位偏移；
- <code># of orbit</code>：轨道数；
- <code># of satellites</code>：卫星数；
- <code>Duration (s)</code>：仿真时长；
- <code>update_time (s)</code>：网络状态更新间隔；
- <code>satellite link bandwidth ("X" Gbps)</code>：星间链路带宽；
- <code>sat-ground bandwidth ("X" Gbps)</code>：星地链路带宽；
- <code>satellite link loss ("X"%)</code>：星间链路丢包率；
- <code>sat-ground loss ("X"%)</code>：星地链路丢包率；
- <code>GS number</code>：地面站数量；
- <code>multi-machine ("0" for no, "1" for yes)</code>：是否使用多机；
- <code>antenna number</code>：天线数量；
- <code>antenna_inclination_angle</code>：天线仰角参数；
- <code>remote_machine_IP</code>、<code>remote_machine_username</code>、<code>remote_machine_password</code>：远程机器连接参数。

之后使用 <code>example.py</code> 中的 API 启动实验，并将其中的配置文件路径改为你所用的 <code>config.json</code> 路径。

### 3. 配置 OSPF 和地面站坐标

README 所述的站内路由协议是 OSPF。在 <code>example.py</code> 中设置 OSPF Hello 间隔，例如：

<pre><code>HelloInterval = 1</code></pre>

在 <code>example.py</code> 中按顺序填写地面站的纬度和经度。地面站节点编号紧接在卫星节点编号之后。例如：

<pre><code>GS_lat_long = [[50.110924, 8.682127], [46.635700, 14.311817]]  # 德国法兰克福、奥地利</code></pre>

<code>ConfigurationFilePath</code>（示例代码中的变量名为 <code>configuration_file_path</code>）用于指定 <code>config.json</code> 的位置，例如：

<pre><code>configuration_file_path = "./config.json"</code></pre>

## API 说明

- <code>sn.create_nodes()</code>：创建仿真节点，包括卫星节点和地面站（GS）节点。
- <code>sn.create_links()</code>：创建初始网络链路。
- <code>sn.run_routing_deamon()</code>：启动 OSPF 路由；否则网络中没有运行路由协议。注意：函数名中的 <code>deamon</code> 是项目代码里的拼法。
- <code>sn.get_distance(node_index1, node_index2, time_index)</code>：返回指定时刻两个节点之间的距离。
- <code>sn.get_neighbors(node_index1, time_index)</code>：返回指定时刻某节点的邻居节点编号。
- <code>sn.get_GSes(node_index1, time_index)</code>：返回指定时刻与某卫星节点相连的地面站。
- <code>sn.get_position(node_index1, time_index)</code>：返回指定节点的经纬度和高度（LLA）信息。
- <code>sn.get_utility(time_index)</code>：返回指定时刻的 CPU 和内存使用情况。
- <code>sn.get_IP(node_index1)</code>：返回节点的 IP 地址列表。
- <code>sn.set_damage(ratio, time_index)</code>：在指定时刻随机损伤给定比例的网络链路。
- <code>sn.set_recovery(time_index)</code>：在指定时刻恢复已损伤的链路。
- <code>sn.check_routing_table(node_index1, time_index)</code>：导出指定节点在指定时刻的路由表；文件写入当前工作目录。
- <code>sn.set_next_hop(sat, des, next_hop_sat, time_index)</code>：在指定时刻，为节点 <code>sat</code> 到目的节点 <code>des</code> 设置下一跳 <code>next_hop_sat</code>。README 要求该下一跳与当前卫星相邻。
- <code>sn.set_ping(node_index1, node_index2, time_index)</code>：在指定时刻开始两个节点间的 ping 测试；结果写入当前工作目录。
- <code>sn.set_perf(node_index1, node_index2, time_index)</code>：在指定时刻开始两个节点间的性能测试；结果写入当前工作目录。
- <code>sn.start_emulation()</code>：按配置启动整个仿真过程。
- <code>sn.stop_emulation()</code>：停止仿真并清理环境。

## 示例一：在 Python 中调用 API

运行 <code>example.py</code> 来仿真网络。

该示例模拟 Starlink 的 5×5 星座：共 25 颗卫星，轨道高度 550 km、倾角 53°，并设置法兰克福和奥地利两个地面站。节点编号顺序是先 25 颗卫星、再 2 个地面站。25 颗卫星和 2 个地面站属于同一个自治系统（AS），其中运行 OSPF，Hello 间隔为 1 秒。按 <code>config.json</code> 设置，每个地面站有一副天线，仰角参数为 25°，用于连接最近的卫星。链路丢包率和吞吐率也在 <code>config.json</code> 中设置。README 称链路时延每 1 秒更新一次。

<code>config.json</code> 将仿真时长设为 100 秒。示例在第 5 秒按 30% 的比例随机损伤链路，并在第 10 秒恢复；第 15 秒查看节点 27 的路由表；第 20 秒将节点 1 到节点 27 的下一跳设置为节点 2；第 30 至第 80 秒记录节点 26 到节点 27 的 ping 信息。运行后会在当前路径下创建一个目录，用于保存输出结果。

其他 API 可用于查看指定时刻两个节点之间的距离、节点邻居编号、某节点连接的地面站、节点的 LLA 信息和 IP 地址。<code>get_utility</code> 可查看当时的 CPU 和内存使用情况。

## 示例二：在 Shell 中使用 CLI

在 <code>config.json</code> 中填写远程机器 IP、用户名和密码，并确认其他配置字段正确。

在与 <code>config.json</code> 相同的路径下运行 <code>sn</code>，即可进入 StarryNet 命令行界面。如果只填写远程机器连接字段并保留其他默认值，<code>sn</code> 会按 README 所述启动 5×5（25 颗卫星）加 2 个地面站的默认规模。

先运行帮助命令：

<pre><code>sn -h</code></pre>

启动默认配置：

<pre><code>sn</code></pre>

也可以在自定义配置文件下启动，例如：

<pre><code>sn -p "./config.json" -i 1 -n 27 -g 50.110924/8.682127/46.635700/14.311817</code></pre>

其中：

- <code>-p</code>：指定自定义 <code>config.json</code> 路径；
- <code>-i</code>：指定 OSPF Hello 报文间隔；README 示例设为 1，称默认值为 10；
- <code>-n</code>：节点总数；
- <code>-g</code>：依次指定地面站的纬度和经度。

进入 <code>starrynet&gt;</code> 提示符后，可使用以下命令：

- <code>help</code>：查看命令帮助。
- <code>create_nodes</code>：创建节点。
- <code>create_links</code>：创建链路。
- <code>run_routing_deamon</code>：启动路由协议。
- <code>get_distance 1 2 10</code>：查看第 10 秒节点 1 和节点 2 之间的距离。
- <code>get_neighbors 5 16</code>：查看第 16 秒节点 5 的邻居节点编号。
- <code>get_GSes 7 20</code>：查看第 20 秒连接到节点 7 的地面站编号。原 README 的解释文字写成节点 6；这里按命令参数“7”翻译。
- <code>get_position 7 23</code>：查看第 23 秒节点 7 的 LLA 坐标。
- <code>get_IP 8</code>：查看节点 8 的 IP 地址。需要先运行 <code>create_nodes</code> 和 <code>create_links</code>。
- <code>get_utility 27</code>：查看第 27 秒的 CPU 和内存使用情况；仿真启动后会生成输出文件。
- <code>set_damage 0.3 30</code>：在第 30 秒随机损伤 30% 的网络链路。
- <code>set_recovery 50</code>：在第 50 秒恢复已损伤的链路。
- <code>check_routing_table 26 40</code>：查看节点 26 在第 40 秒的路由表；结果写入当前工作目录。
- <code>set_next_hop 1 26 2 45</code>：在第 45 秒设置节点 1 到目的节点 26 的下一跳为节点 2；节点 2 必须是节点 1 的邻居。
- <code>set_ping 1 26 46</code>：在第 46 秒开始节点 1 到节点 26 的 ping 测试；结果写入当前工作目录。
- <code>set_perf 1 26 46</code>：在第 46 秒开始节点 1 到节点 26 的性能测试；结果写入当前工作目录。

开始仿真前，必须先运行 <code>create_nodes</code>、<code>create_links</code> 和 <code>run_routing_deamon</code>。

<pre><code>start_emulation</code></pre>

结束并清理仿真：

<pre><code>stop_emulation</code></pre>

退出 CLI：

<pre><code>exit</code></pre>

运行后，输出文件会保存在 StarryNet 工作目录下新建的结果目录中。

## 根据仓库文件核对的使用提示

1. 本项目的安装脚本是 Bash 脚本，依赖 Linux、Docker 和 Python 环境；Windows 桌面版不能直接在 PowerShell 中运行该脚本。可在 Linux 机器或配置好 Docker 的 WSL2/Ubuntu 环境中尝试。
2. 仓库的 <code>example.py</code> 中先创建节点、链路并启动路由，再登记测试/故障事件，之后调用 <code>start_emulation()</code> 和 <code>stop_emulation()</code>。这是理解 API 调用顺序的好入口。
3. 示例星座是 25 颗卫星加 2 个地面站，因此地面站节点编号为 26 和 27；换星座规模后，编号也会变化。
4. 使用前先检查 <code>config.json</code> 和 <code>example.py</code> 中的示例拓扑、地面站坐标、更新间隔和远程连接参数；不要直接假定默认参数适合你的环境。
5. 仿真输出包括路由表、ping/性能测试结果以及资源使用信息。建议先用小星座和较短仿真时长跑通，再逐步扩大规模。

