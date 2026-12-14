# 网络

[返回知识库](../)

## 跨境远程桌面与私有网络

| 需求 | 入口 |
|---|---|
| 官方 Tailscale 直连卡顿，已有一条流畅的 Clash 线路 | [操作指南](tailscale-mihomo-rdp/) |
| 不改系统路由，用独立节点试用 | [构建脚本](tailscale-mihomo-rdp/build-intel.sh) · [前台转发器](tailscale-mihomo-rdp/rdp.py) |
| 判断流量是否进入代理，分析秒级卡顿 | [实测与诊断](tailscale-mihomo-rdp/measurements.md) |
| 同一代理有时很快、有时卡住，首次刷新尤其慢 | [UDP 出口复用、负载积压与预热对照](tailscale-mihomo-rdp/rdp-under-load.md) |
| 比较不同出口下的持续积压、流速和重传 | [双端采样方法与数据](tailscale-mihomo-rdp/rdp-queue.md) · [汇总 CSV](tailscale-mihomo-rdp/rdp-summary.csv) |

## 开发工具

- [GitHub 推送超时与 Clash 分流](git-clash.md) — 对比 Git 默认路径与显式代理，处理推送结果不明的情况。
