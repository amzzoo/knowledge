# RDP 卡顿现场记录与复测方法

[返回操作指南](README.md) · [网络目录](../) · [后续复盘：出口漂移与首次刷新卡顿](rdp-under-load.md)

**案例**　2026-12-12，Intel MacBook Air 经 Tailscale 访问美国俄勒冈 Ubuntu。原地址能直连但拖动窗口停顿数秒。同一台服务器经 MESL 的 SSH 隧道操作流畅。要验证的是能否保留 Tailnet 身份和加密，同时改善外层传输路径。

## 实际发现

**已验证**　原客户端的私网 TCP 在 Tailscale 接口上，外层 UDP 从物理接口发出。即使普通路由查询对公网端点显示 Clash TUN，扩展仍未被接管。曾试验 Apple 扩展的接口解绑调试属性，确认客户端收到属性并重建 UDP 套接字，出口仍为物理接口。这个试验可能打断连接，不属于复现步骤。具体是哪条系统策略导致该行为尚未确认。

**已验证**　独立用户态进程实际从 Clash TUN 发送外层 UDP。Mihomo 记录与临时进程源端口、双向流量一致，后续重连直接显示目的端点为俄勒冈公网 UDP 41641，出站链为 Final → MESL → 日本 04。Ubuntu 上 3389 的对端是临时节点私网 IP。原客户端与原私网路由保留。

**现场体验**　操作者确认新入口流畅。SSH 参照曾使用另一代理节点。以下对照的两列均为 Tailscale，不能把 SSH 的体验当作同一代理线路的量化结果。

## 读懂测量

| 同一远端 | 官方 App 公网直连 | 临时节点经 MESL |
|---|---:|---:|
| 并行 TSMP 小包，回复次数 | 9/10 | 10/10 |
| 已回复样本 RTT 中位数 | 218 ms | 155.5 ms |
| RDP 初始协商，两次 | 3595、1876 ms | 545、360 ms |
| Ubuntu RDP TCP | BBR | BBR |
| Mac 操作体验 | 卡顿数秒 | 明显改善 |

TSMP 只测隧道包往返。初始协商计时从本地发起连接到收到 RDP 协商响应，包含路径唤醒等开销。没有量化从鼠标移动到屏幕刷新的耗时。两次握手不足以推算长期体验倍数。

### Ubuntu 发送端按连接采样

| 同一条连接的累计计数 | 原直连 | MESL 会话一 | MESL 会话二 |
|---|---:|---:|---:|
| `bytes_sent` | 10,769,945 | 27,551,454 | 26,759,863 |
| `bytes_retrans` | 2,520,087 | 189,578 | 670,021 |
| 重传字节占比 | 23.40% | 0.69% | 2.50% |
| `reordering` | 7 | 20 | 29 |
| `reord_seen` | 1 | 60 | 44 |

各会话时长、操作和负载不同，属于现场观察。第二条 MESL 会话起步时曾到 11.27%，后续一次区间增量约 0.73%。不可只挑最好的时段。

- **已验证**　直连这一轮约 55 秒内确认约 8.25 MB，平均约 1.2 Mbit/s。`notsent` 采样峰值 1,115,703 字节，出现过超时退避。短时间内 12 次检查 Ubuntu 的 Tailscale 与默认出口队列均未见 backlog。运营商途中队列不可见。
- **已验证**　第二条 MESL 会话的一个窗口中，`Send-Q` 一度为 1,243,051 字节，约 1.5 秒后归零，期间未见非零 `notsent`。`Send-Q` 包括已发未确认数据，不能全部视为尚未发送的画面。
- **高可信推断**　直连有较多重传和持续的 TCP 待发送积压，可解释明显的操作滞后。瞬时的发送速率、应用编码及排队都影响体验。不能把会话平均有效速率当作线路带宽上限。
- **尚未验证**　具体损失位置、运营商拥塞、限速、反向 ACK 丢失、误重传各占多少。TCP 重传字节占比不等于物理链路或 WireGuard 外层 UDP 的丢包率。MESL 的 AnyTLS 在这个版本使用 [UDP over TCP](https://github.com/MetaCubeX/mihomo/blob/v1.19.33/adapter/outbound/anytls.go#L61-L74)，外层仍可能发生等待与重传。

## 复测一　确认外层 UDP

1. 在临时节点上发起一次 `ping --tsmp` 或正常操作测试桌面。用[操作指南的验收命令](README.md)找到临时进程的 IPv4 UDP **源端口**和当前公网端点。节点空闲时 `CurAddr` 可能为空，`Relay` 字段单独出现不能证明正在中继。
2. 在 Clash Verge 的连接列表或 Mihomo 本机控制器的 `GET /connections` 查同一源端口。观察 `metadata.network`、`metadata.type`、`destinationIP`、`destinationPort`、`chains`、`upload` 和 `download`。
3. 开始操作前后各记一次计数。目标公网端点和代理链都匹配，并且进程、代理和对端同时有对应增量，才能确认本次实际命中。别只凭路由表、节点名称或配置中的 `udp: true` 下结论。

**为什么有时只显示 3478？** 这个版本的 Mihomo [按本地地址生成键](https://github.com/MetaCubeX/mihomo/blob/v1.19.33/constant/adapters.go#L301-L313)，[复用 UDP 发送器](https://github.com/MetaCubeX/mihomo/blob/v1.19.33/tunnel/tunnel.go#L440-L493)。同一源端口可能先发了 STUN。列表中的初始目的地址未必反映后续每个数据包。这也意味着仅给公网 41641 加一条规则未必足够。

可选的本机只读查询示例，适合已启用控制器 Unix socket 的用户。先按实际值替换 socket 路径和源端口。密钥通过终端隐藏输入，勿写入脚本或命令历史。没有控制器权限时使用 GUI，无需另开对外控制端口。

```bash
python3 - /path/to/mihomo.sock 50000 <<'PY'
import getpass, http.client, json, socket, sys
path, port = sys.argv[1:]
token = getpass.getpass("Mihomo secret (blank if unused): ")
client = http.client.HTTPConnection("localhost", timeout=3)
client.sock = socket.socket(socket.AF_UNIX)
client.sock.settimeout(3)
client.sock.connect(path)
headers = {"Authorization": "Bearer " + token} if token else {}
client.request("GET", "/connections", headers=headers)
resp = client.getresponse()
if resp.status != 200:
    raise SystemExit("Controller HTTP %s" % resp.status)
for conn in json.load(resp)["connections"]:
    m = conn["metadata"]
    if m.get("network") == "udp" and str(m.get("sourcePort")) == port:
        print(m.get("type"), m.get("destinationIP"), m.get("destinationPort"),
              conn.get("chains"), conn.get("upload"), conn.get("download"))
client.close()
PY
```

若有抓包权限，可在不同终端对物理接口和 TUN 同时做短时间包头核对。没有权限时不要更改设备权限。下例地址和端口均需替换。仅在操作测试桌面期间观察约 10 秒，用 Ctrl+C 结束。首次实验未取得临时节点的逐包抓包证据。

```bash
tcpdump -p -n -i utun4 -q -c 20 'udp and host 192.0.2.20 and port 41641 and port 50000'
tcpdump -p -n -i en0   -q -c 20 'udp and host 192.0.2.20 and port 41641 and port 50000'
```

原有官方客户端可能仍从物理网卡访问同一端点。务必区分两个源端口。物理接口上代理出口的实际连接也可能使用 TCP。单个接口没抓到包不构成独立证明。

## 复测二　同步看 Ubuntu 与 Mac

在已授权的 Ubuntu 终端执行以下只读命令。将两种入口分时测试，分别在开始滚动前和停止后保留统计。记录本次对端私网 IP 和 TCP 端口，重连后重新计数。

```bash
sysctl net.ipv4.tcp_congestion_control net.ipv4.tcp_recovery \
       net.ipv4.tcp_reordering net.ipv4.tcp_max_reordering
ss -Hlnti '( sport = :3389 )'
for i in $(seq 1 60); do
    date -u '+%T'
    ss -Hntio state established '( sport = :3389 )'
    sleep 0.5
done
```

卡顿时在另一终端看 Linux 本机队列。接口名以实际为准，`backlog` 只能反映采样时本机的队列。

```bash
ip -4 route show default
tc -s qdisc show dev tailscale0
DEV=$(ip -4 route show default | awk 'NR==1 {print $5}')
if [ -n "$DEV" ]; then tc -s qdisc show dev "$DEV"; fi
```

Mac 端用下面的命令只看目标连接的统计。替换示例地址，观察 `rx_ooo`、`rx_dupe`、`re-tx`。临时入口的本地 TCP RTT 只到回环转发器，不能代表跨境 RTT。

```bash
nettop -n -m tcp -L 30 -s 1 -J interface,state,bytes_in,bytes_out,rx_dupe,rx_ooo,re-tx,rtt_avg \
  | grep -E '100[.]90[.]80[.]70:3389|127[.]0[.]0[.]1:23389'
```

### 解释指标

| 指标 | 推荐读法 |
|---|---|
| 重传字节占比 | 同一连接 `Δbytes_retrans / Δbytes_sent`。分母为零时不计算，不能跨端口相减 |
| 应用有效传输速率 | 同一窗口 `Δbytes_acked × 8 / 秒数 / 10⁶`，单位 Mbit/s。桌面静止时自然很低 |
| `rtt`、`minrtt`、`rto`、`backoff` | 区分当前 RTT、历史最低 RTT、超时阈值和退避。对比负载前后，不把超时阈值当成 RTT |
| `notsent` 与 `Send-Q` | 优先看未发数据是否连续堆积、停止滚动后多久清空。`ss` 可能省略零值或不支持的字段 |
| `rx_ooo`、`reord_seen`、`dsack_dups` | 分属两端、语义不同。丢失一个早期段也能让大量后续字节暂时乱序。重复确认能提示误重传，单个计数不足以精确归因 |

**为何没有把 300 改成 600？** 现场 Ubuntu 已经启用 BBR、SACK、DSACK 和 RACK，`tcp_recovery=1`、`tcp_reordering=3`、`tcp_max_reordering=300`。最卡的连接中自适应阈值只到 7。修改最大上限没有针对当前瓶颈的证据。RACK 结合时间信息和重复确认等信号，不能通过加倍该上限直接加倍等待窗口。

参考 [Linux TCP 参数](https://docs.kernel.org/networking/ip-sysctl.html)、[Linux 7.0 RACK 实现](https://github.com/torvalds/linux/blob/v7.0/net/ipv4/tcp_recovery.c#L5-L30)、[TCP_INFO 字段](https://github.com/torvalds/linux/blob/v7.0/include/uapi/linux/tcp.h#L296-L314)及 [RFC 8985](https://www.rfc-editor.org/rfc/rfc8985.html)。
