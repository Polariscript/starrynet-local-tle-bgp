# StarryNet 本地部署与实验

本仓库是在 [SpaceNetLab/StarryNet](https://github.com/SpaceNetLab/StarryNet) 基础上做的本地部署、真实 TLE 驱动和路由协议切换实验。

主要改动：

- `starrynet/tle_driver.py`：从 CelesTrak TLE 选 25 颗真实 Starlink 卫星，用 Skyfield/SGP4 生成位置和链路时延。
- `starrynet/sn_bgp.py`：新增 eBGP 配置生成，`config.json` 的 `Intra-AS routing` 可切换 `OSPF` / `BGP`。
- `starrynet/sn_observer.py`、`sn_synchronizer.py`、`sn_utils.py`：TLE 参数接入和少量稳定性修复。
- `local_lab/`：TLE 下载、时间窗选择、拓扑校验、结果汇总和 UI 导出。

运行方式和实验数据：

- 部署与实验报告：`experiments` 分支的 `deliverables/StarryNet-系统架构与部署报告.pdf`
- UI：`experiments` 分支的 `dist/starrynet-ui-tle.html`
- 最终 TLE 运行证据：`experiments` 分支的 `runs/celestrak-2026-12-06/tle-run/`
- BGP 与 OSPF 回归证据：`experiments` 分支的 `runs/bgp-2026-12-06/`

`experiments` 分支地址：

https://github.com/Polariscript/starrynet-local-tle-bgp/tree/experiments

`config.json` 中的 SSH 用户名和密码已替换为占位符，运行前请填入自己的 Ubuntu/WSL 账户。`example.py` 保持上游版本不变。
