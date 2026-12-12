# 让 macOS 上的一条 Tailscale RDP 连接走 Clash / MESL

[网络目录](../) · [后续复盘：出口漂移与首次刷新卡顿](rdp-under-load.md) · [现场数据与诊断方法](measurements.md) · [构建脚本](build-intel.sh) · [启动脚本](rdp.py)

**适用场景**　Mac 经公网直连远端 Ubuntu 时，RDP 拖动窗口要几秒才更新。相同桌面经 Clash 代理的 SSH 隧道很流畅，希望保留 Tailnet 身份、授权和加密。

**做法**　继续运行官方 Tailscale App。额外启动一个临时用户态节点，让它通过系统普通 UDP 路由出站。Windows App 新增一个地址 `127.0.0.1:23389`，原来的私网地址仍可使用。只转发一台已授权主机的 TCP 3389。

**实测**　一次同时间窗口的小样本中，原线路 TSMP 中位数 218 ms，经 MESL 为 155.5 ms。操作者确认拖动窗口明显流畅。不同会话的重传和积压差异比 RTT 差异更大。详细数据、局限和诊断命令见[实测记录](measurements.md)。

## 数据怎么走

```text
Windows App → 127.0.0.1:23389 → 本机 TCP 转发器
  → 127.0.0.1:17896（临时 tailscaled 的 SOCKS5）
  → 用户态 TCP 栈 → 远端 Tailnet IPv4:3389
                    │ 由 Magicsock 封装为加密的外层 UDP
                    ↓
               macOS 普通选路 → Mihomo TUN → MESL 出口
                    ↓
               远端公网端点 → 远端 Tailscale 解密 → RDP 服务
```

`17896` 是临时 Tailscale 节点的入口。Mihomo 通过 TUN 捕获它发出的外层流量。不要把 `17896` 填成 Clash 的 mixed-port，也不要把 `100.64.0.0/10` 整段导入 Clash。转发器只接受 IPv4 目标，检查对等端可见性，并校验 SOCKS 成功响应中的源地址。

| 方式 | 私网流量入口 | 外层 UDP 的行为 | 本案例选择 |
|---|---|---|---|
| 官方 App | macOS 已有私网路由 | 实测从物理接口发出 | 保留，作为原路径 |
| 独立 `tailscaled` + `utun` | 另一块系统虚拟接口 | 默认启用 Darwin 接口绑定逻辑，可能与已有路由重叠 | 未并行部署 |
| 独立 `tailscaled` + `userspace-networking` | 进程内网络栈和本地 SOCKS5 | 此版本跳过显式接口绑定，实测进入 TUN | 本文复现方式 |

用户态节点有自己的身份和地址。它不会让所有使用 `100.x` 的应用自动加速。官方客户端显示 Direct 时，仍可能有第三方代理在传输外层 UDP。能否加速要看实际代理命中和远端测量。

## 1. 准备

- 实验版本为 Intel Mac、macOS Monterey 12.7.6、Tailscale 1.102.4、Mihomo 1.19.33、Ubuntu RDP。操作指南按这个组合编写。新版本请重新验证。
- 保持官方 Tailscale App 和 Clash Verge 运行。Mihomo 开启 TUN 且当前规则能把目标公网 UDP 交给支持双向 UDP 的代理。本例命中 MESL 日本 04，节点名称不保证地理位置或性能。
- 远端已有可用的 Tailnet 地址和 RDP 服务，具备加入原 Tailnet 的权限。新节点可能需要管理员批准。若已有策略允许新身份访问目标 TCP 3389，无需额外 ACL。否则只申请这条访问所需的最小授权。不要开放公网 3389。
- 需要 Git、Python 3.9+、Xcode Command Line Tools、几 GB 临时空间。不要用 sudo。先保留现有可用的远程入口。本文不要求修改内核、系统路由、官方客户端或 tailnet 调试属性。
- 本机 SOCKS5 没有额外认证，本机其他进程可能使用它访问临时身份可达的资源。仅在可信个人 Mac 上短期运行。不要绑定到局域网地址，也不要公开登录链接、节点密钥、完整连接列表或日志。

## 2. 获取并构建

首次使用在终端执行。脚本固定版本，从 Go 官网下载 Intel 工具链并核对 SHA-256，再通过 Go 校验数据库和固定模块摘要校验 Tailscale 源码。编译在独立目录完成，结束时清理工具链与构建缓存。

```bash
git clone https://github.com/amzzoo/knowledge.git
cd knowledge/network/tailscale-mihomo-rdp
python3 --version
xcode-select -p
python3 -B -m unittest -v test_rdp
bash build-intel.sh
```

测试只用回环地址和模拟 SOCKS5，看到一次 `Unexpected SOCKS source IP` 后整体 `OK` 是预期的错误路径测试。构建成功后保留 `bin/tailscaled` 和 `bin/tailscale`。以后从这个目录直接执行第 3 步。

本机已有的 `/usr/local/bin/tailscale` 可能只是官方 App 的启动包装器。脚本始终使用同目录 `bin/` 下的一对独立程序。模块源码构建可能显示 `1.102.4-ERR-BuildInfo`，原因是缺少发行版的 Git 构建标记。核对模块版本与校验结果，不能仅凭版本后缀判断成功。

## 3. 启动临时节点

**把示例地址 `100.90.80.70` 替换成 Ubuntu 的真实 Tailscale IPv4。** 不要填 Mac 地址或 Ubuntu 的公网端点。

```bash
python3 -B rdp.py 100.90.80.70
```

1. 打开终端显示的官方登录链接，确认设备名 `mac-mesl-test`，选择与远端相同的 Tailnet。不要将链接发给他人。
2. 等待终端打印 `PID=… NODE=… SOCKET=…` 和 `Windows App: 127.0.0.1:23389`。记录这三个值供验证。若需管理员审批，先完成批准。
3. 保持终端运行。脚本没有空闲倒计时，也没有配置开机启动。终端关闭、Mac 重启或进程退出后需重新运行和授权。
4. 若端口被占用，先辨认已有监听，避免误停当前会话。需要并行试验时，必须保证两个端口均空闲，例如 `python3 -B rdp.py 100.90.80.70 --listen 23390 --socks 17897`。下文同步替换端口。

脚本启动独立 daemon 时使用 `--state=mem:`、私有临时目录、独立 `--socket`、`--port=0` 和 `--tun=userspace-networking`。登录时设置 `--accept-dns=false --accept-routes=false --shields-up`。临时身份不读取原客户端状态，不接管系统 DNS 或子网路由。

## 4. 用 Windows App 试用

新建一个 PC，名称自定。PC 地址填 `127.0.0.1:23389`，登录使用既有 Ubuntu 桌面账号。远端证书可能以主机名签发，先通过可信渠道核对服务器证书，勿盲目接受不匹配的证书。

同一账号第二次登录有可能接管现有 Ubuntu 桌面。保存工作后分时测试。用相同分辨率、相同应用和相同的拖动或滚动动作，对比下列两个入口。

| 输入的 PC 地址 | 走的路径 |
|---|---|
| `100.90.80.70:3389`（换成真实地址） | 原官方客户端 |
| `127.0.0.1:23389` | 这次新建的临时节点 |

本转发器只实现 RDP TCP。即便本机 SOCKS5 具备 UDP ASSOCIATE，RDP 客户端也不能通过这个 TCP 入口协商独立 UDP 通道。支持 UDP 的客户端与服务端可能失去独立传送部分图形或媒体数据的能力。SSH TCP 隧道在本案例中也很流畅。

## 5. 验收外层线路

另开终端，进入同一目录。用启动时打印的实际值替换下列示例，原客户端的 CLI 不参与临时节点控制。

```bash
PEER=100.90.80.70
SOCK=/private/tmp/rdp-ts-EXAMPLE/ts.sock
PID_TEST=12345
./bin/tailscale --socket="$SOCK" ping --tsmp --c=1 "$PEER"
./bin/tailscale --socket="$SOCK" status | grep -F "$PEER"
nettop -n -m udp -L 1 -p "$PID_TEST" -J interface,bytes_in,bytes_out
route -n get "$PEER" | grep interface
lsof -nP -iTCP:23389 -iTCP:17896
```

**通过判据**　在操作桌面期间，同时满足以下条件。

1. 原私网地址仍走原 Tailscale 接口。临时节点有独立 IP，转发器打印了源地址校验通过的连接记录。
2. 临时进程的 UDP 源端口在 Mihomo TUN 接口上双向增量明显。接口编号可能随重启改变。
3. 以源端口匹配 Mihomo 连接，代理链实际命中目标节点，字节增量与进程吻合。按[诊断页](measurements.md)检查公网端点。若只看到 STUN，需补充对等端计数与业务流量关联。
4. 远端 `ss` 显示临时节点的私网 IP 连接 TCP 3389。重复操作时卡顿减少。只打开本地端口、只看到 Direct、单次 ping 成功都不足以验收。

## 6. 故障处理与回滚

| 现象 | 处理 |
|---|---|
| `Address already in use` | 用 `lsof` 检查旧入口，选择未占用端口 |
| 无法加入、节点不可见 | 检查所选 Tailnet、设备批准、共享关系、ACL 或 grants。不要为了试验开放全网访问 |
| `Unexpected SOCKS source IP` | 转发器已拒绝发送 RDP 数据。检查独立节点是否仍在线、目标 IP 是否正确、是否误接其他代理 |
| 能连但仍卡 | 检查实际代理链、字节增量、UDP 回程及重传。代理声明支持 UDP 不能替代实际测量 |
| 原地址仍走直连 | 这是并存设计的预期结果。使用本机新入口 |
| 过一阵突然连不上 | 先查终端进程及回环监听。旧试验曾有空闲退出计时，本版前台脚本已去掉 |

回滚时，先退出测试桌面，随后在启动终端按 `Ctrl+C`。仅本次转发器和它创建的子进程退出。检查两个端口已释放以及原私网路由仍在。临时节点离线后由控制平台回收，必要时核对管理后台的临时设备记录。不要执行没有 `--socket` 的 `tailscale down`，也不要批量结束同名进程。

本文没有使用官方 App 的接口解绑调试属性。若曾单独启用，停止该脚本不会撤销那项策略，需由管理者检查原策略差异后另行处理。

## 依据与验证范围

现场验证覆盖原型的构建、临时节点登录、回环 SOCKS5、端口转发、RDP 重连和传输路径。本目录将原型整理成前台工具。仓库版本做了本地测试，尚未使用新脚本再次进行真人桌面登录或长期稳定性测试。

- [Tailscale 的 macOS 版本](https://tailscale.com/docs/concepts/macos-variants)和[用户态模式](https://tailscale.com/docs/concepts/userspace-networking)说明接口差异。
- v1.102.4 的[引擎初始化](https://github.com/tailscale/tailscale/blob/v1.102.4/cmd/tailscaled/tailscaled.go#L809-L816)调用 `netns.SetEnabled(!onlyNetstack)`。[Magicsock](https://github.com/tailscale/tailscale/blob/v1.102.4/wgengine/magicsock/magicsock.go#L3700-L3713)通过 [netns.Listener](https://github.com/tailscale/tailscale/blob/v1.102.4/net/netns/netns.go#L87-L98) 建立 UDP 套接字。纯用户态分支使用普通 `net.ListenConfig`，绕开这处 [Darwin 绑定逻辑](https://github.com/tailscale/tailscale/blob/v1.102.4/net/netns/netns_darwin.go#L39-L54)。
- [SOCKS5 分发](https://github.com/tailscale/tailscale/blob/v1.102.4/net/socks5/socks5.go#L194-L200)支持 CONNECT 和 UDP ASSOCIATE。[目标拨号](https://github.com/tailscale/tailscale/blob/v1.102.4/net/tsdial/tsdial.go#L587-L619)需要识别目标对等端。未验证 SOCKS UDP 分片重组和 RDP UDP。
- [Go 1.26 的 Darwin 支持](https://go.dev/doc/go1.26#darwin)和[官方工具链归档](https://go.dev/dl/)用于复核 Monterey 构建条件。
