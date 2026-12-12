# 网络

[返回知识库](../)

## 跨境远程桌面与私有网络

| 需求 | 入口 |
|---|---|
| 官方 Tailscale 直连卡顿，已有一条流畅的 Clash 线路 | [操作指南](tailscale-mihomo-rdp/) |
| 不改系统路由，用独立节点试用 | [构建脚本](tailscale-mihomo-rdp/build-intel.sh) · [前台转发器](tailscale-mihomo-rdp/rdp.py) |
| 判断流量是否进入代理，分析秒级卡顿 | [实测与诊断](tailscale-mihomo-rdp/measurements.md) |
| 同一代理有时很快、有时卡住，首次刷新尤其慢 | [UDP 出口复用、负载积压与预热对照](tailscale-mihomo-rdp/rdp-under-load.md) |
