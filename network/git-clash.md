# GitHub 推送超时与 Clash 分流

[返回网络目录](README.md)

## 先确认上一次推送的结果

一次 Git HTTPS 推送等了约 90 秒，最后报 `Error in the HTTP2 framing layer`。同一时段读取远端也失败，强制 HTTP/1.1 的探测仍超时，GitHub API 却可用。仅凭这行错误无法定位到 HTTP/2、运营商或代理节点。

网络可能在服务器更新分支后才断开。先用原推送的目标仓库、目标分支和当时的提交 SHA 核对。以下示例假定当前 HEAD 仍是那次推送的提交，origin 指向同一个 GitHub 仓库。

```sh
repo=OWNER/REPO
branch=feature/example
git rev-parse HEAD
git ls-remote --exit-code origin "refs/heads/$branch"
# Git 通道超时时，用已登录的 GitHub CLI 交叉核对
gh api "repos/$repo/git/ref/heads/$branch" --jq .object.sha
```

- SHA 相同就结束。若远端已经前进，检查目标提交是否已在其历史中。
- 远端仍是预期旧提交时，确认本地提交基于它，再经可用路径普通推送一次并回读。
- 远端出现未知提交、权限错误、分支保护拒绝或查询失败时，先查清差异与权限。空输出不能证明分支不存在。不要强推或盲目重复写入。

这次通过 GitHub Git Data API 复用了原提交的文件树、父提交、作者、提交者、时间和消息，校验生成的 SHA 与本地一致后，非强制更新开发分支并回读。后续合并 main 时普通 Git 已恢复。API 写入需遵守仓库流程，不能跳过分支保护和 CI。通常优先用下面的单次代理方式恢复 Git。

## 同一仓库对比两条路径

在 HTTPS 仓库内执行。替换为本机实际的 Clash mixed-port 和目标分支。示例的 `-c` 只作用于当前命令。

```sh
proxy=http://127.0.0.1:7897
branch=feature/example
time git ls-remote origin refs/heads/main
time git -c http.proxy="$proxy" ls-remote origin refs/heads/main
time git push --dry-run --no-verify origin "HEAD:refs/heads/$branch"
time git -c http.proxy="$proxy" push --dry-run --no-verify origin "HEAD:refs/heads/$branch"
```

这里跳过本地 pre-push 钩子仅用于模拟连接。模拟推送不会更新远端，也无法验证大文件上传、实际写权限或服务端钩子。确认分支与提交无误、已获写入授权后，实际推送使用 `git -c http.proxy="$proxy" push origin "HEAD:refs/heads/$branch"`，保留正常钩子。

### macOS 实测样本（2026-12-14）

| 同一时段 | Git 默认路径 | 显式指定 7897 |
|---|---:|---:|
| 查询 main | 1.28 秒 | 0.56 秒 |
| 模拟推送，远端已是最新 | 2.07 秒 | 0.98 秒 |

两组都协商了 HTTP/2。每组只测一次，读和模拟推送并发，不能推算长期加速倍数。复测时两个域名在默认与显式代理路径上分别用 HTTP/1.1、HTTP/2 请求均返回 200。故障当时的出口缺少记录，事后复测不能还原根因。

### 怎么确认 Git 走了哪条路

1. 查 `git config --get-urlmatch http.proxy https://github.com/`、代理环境变量、系统代理和 TUN 路由。代理 URL 可能含凭据，仅在本地看。默认路径也可能已经走代理。
2. 在 Clash 的连接页筛选 `github.com`，在发请求时观察入站、规则、代理链。短连接可同步采样 Mihomo 的 `/connections`。必要时在本机用 `GIT_TRACE_CURL=1 GIT_TRACE_CURL_NO_DATA=1` 观察连接地址和 ALPN，禁止公开原始跟踪日志、请求头及控制密钥。
3. 这次系统代理与 TUN 均已开启。默认 Git 连接目标公网 IP，路由指向 en0，Mihomo 未观察到对应连接，综合证据支持直出。显式代理时 Git 连接回环地址，Mihomo 同时记录了 HTTPS 入站、DomainSuffix 规则和 MESL → 日本 04。单独查看 TUN 开关或一次连接列表都不够。

**指定端口和指定节点是两件事。** 本例 7897 由 github.com 规则交给 MESL 当前节点。切换共享策略组可能同时影响 RDP。若确实需要独立选节点，可另行评估仅绑定回环地址、指定出站的独立监听端口。本次没有配置或验证独立端口。
