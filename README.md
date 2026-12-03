# Codex Knowledge Update

使用 Docker 在隔离的 Linux 容器中运行 OpenVPN 和 Git，一次连接 VPN，按 TXT 清单更新宿主机上的多个文档仓库。适合由 Codex 定时任务或本机脚本调用。

容器负责 VPN、Git 认证和更新，宿主机保留完整 Git 工作区。程序不会执行所拉取仓库中的安装脚本，也不会直接安装或覆盖现有知识库。

## 环境要求

- Linux 主机（AMD64 或 ARM64），以及已安装并可访问的 Docker Engine。
- 宿主机有 Bash、Python 3.9+、Git、curl 和 OpenSSH（`ssh-keygen`）。
- 可用于 Linux OpenVPN 客户端的 VPN 配置及凭据。
- 可读取目标仓库的无口令 SSH 私钥，以及通过可信渠道核实的 Git 服务器主机密钥。

镜像基于 `debian:trixie-slim`，支持 `linux/amd64` 和 `linux/arm64`，包含 OpenVPN、Git、OpenSSH、iproute2、DNS 工具、Python 和 tini。运行时授予 `NET_ADMIN` 并映射 `/dev/net/tun`，要求宿主 Linux 内核提供可用的 TUN 设备。

## 快速开始

先确定一个用于存放私有配置和仓库的**绝对路径**。由 Agent 协助时，应先询问用户保存位置，再创建目录；不要自行选择路径或先启动镜像。

```bash
git clone --branch linux https://github.com/chunyiw8080/codex-knowledge-update.git
cd codex-knowledge-update

# 将路径改为自己选定的专用目录；后续命令沿用这个值。
WORK_DIR="$HOME/Documents/knowledge-sync"
./prepare-files.sh --work-dir "$WORK_DIR"
```

脚本只创建工作目录及 `repos/`，不覆盖现有文件、不复制示例、不连接网络。**此时由用户把以下文件放到工作目录，完成后再继续。** Agent 应列出实际路径和清单，等待用户回复。

```text
knowledge-sync/
├── repos/                # 仓库自动克隆、更新到这里
├── repo.txt
├── openvpn-cn.conf       # cn / jp 只需准备本次选择的一份
├── openvpn-jp.conf
├── vpn.auth
└── known_hosts
```

| 文件 | 需要准备的内容 |
| --- | --- |
| `repo.txt` | 实际仓库 URL，可指定分支和本机目录名 |
| `openvpn-cn.conf` / `openvpn-jp.conf` | 真实 OpenVPN 配置，`cn`、`jp` 只是配置别名 |
| `vpn.auth` | 第一行 VPN 用户名，第二行 VPN 密码 |
| `known_hosts` | 已通过可信渠道核实的目标 Git 服务器 SSH 公共主机密钥 |

根目录配置仅供参考，不能用于真实连接；不要直接修改公开模板。真实 `.ovpn` 文件可保存为对应的 `openvpn-*.conf`；外部证书、私钥引用需要改为内嵌内容，或先适配挂载。`known_hosts` 可复用已核实的现有记录，`ssh-keyscan` 的输出本身不代表完成身份核验。

SSH 私钥保留在原位置，默认使用 `$HOME/.ssh/id_ed25519`，可通过 `SSH_KEY_PATH=/绝对路径/私钥` 指定。不需要把私钥复制到工作目录，也不需要在聊天中发送凭据。

文件就绪后，将所选配置和凭据权限设为 `0600`，然后离线检查（示例使用 `cn`）：

```bash
chmod 600 "$WORK_DIR/openvpn-cn.conf" "$WORK_DIR/vpn.auth" "$WORK_DIR/known_hosts" "$WORK_DIR/repo.txt"
./prepare-files.sh --work-dir "$WORK_DIR" --check --profile cn
```

检查会一次列出缺失文件，并校验清单、占位符、SSH 密钥可用性和主机密钥记录；不连接 VPN 或 Git。失败时补齐文件再检查，通过后再选择镜像和启动同步。

已有部署继续兼容：优先使用 `repo.txt`，不存在时读取 `repositories.txt`；不传 `--work-dir` 时保留项目下 `.local/` 和 `repositories/` 的旧布局。`VPN_CONFIG_DIR`、`--repos-file`、`--repos-dir` 可显式覆盖相应位置。

## VPN 网络 preflight

文件准备和网络检查分两步；原有 `--check` 与 `--dry-run` 保持离线。文件校验通过后、拉取或构建镜像前，可以执行：

```bash
./prepare-files.sh --work-dir "$WORK_DIR" --check --check-network --profile cn
```

实际启动 `run-repos.sh` / `run-sync.sh` 也会自动执行这项检查，在容器创建前发现 TCP 连接问题。脚本使用 Python socket，效果类似 TCP `nc -vz`，不要求额外安装 netcat。默认每个端点约 30 秒，包括 DNS 解析；启动器可通过 `VPN_PREFLIGHT_TIMEOUT` 配置（大于 0，不超过 60 秒），独立检查可传 `--network-timeout`。

检查由宿主机上的 `scripts/vpn_preflight.py` 处理，读取选定 VPN 配置中的 `remote`、`proto`、`port` / `rport` 和 `<connection>`，保留多个端点的回退关系：至少一个 TCP 端点可达时通过；所有可检查的 TCP 端点均失败时提前退出，区分 DNS 失败、超时和连接拒绝。超时可能来自网络策略、路由或服务端，并不能只凭它判定 Wi-Fi 限制。

UDP 无法用 `nc -zvu` 可靠确认，脚本明确标记 `INCONCLUSIVE`，交给真实 OpenVPN 握手验证。包含代理、外部配置或动态传输选项等无法可靠静态判断的设置也标记为无法预判，避免把代理后的远端直连失败误判为不可用。有 UDP 回退时，不能仅因 TCP 失败而阻断全部回退路径。无法预判不等于 VPN 已验证。

网络检查失败时会逐项输出目标地址、端口和错误分类：`VPN_DNS_TIMEOUT`（DNS 解析超时）、`VPN_DNS_FAILED`（DNS 解析失败）、`VPN_TCP_TIMEOUT`（限时内未连接）、`VPN_TCP_REFUSED`（连接拒绝）、`VPN_NO_ROUTE`（主机/网络不可达）、`VPN_PERMISSION_DENIED`（本地策略拒绝）或 `VPN_PROBE_ERROR`（探针执行异常）。全部候选 TCP 目标失败后输出 `VPN_PORT_UNREACHABLE` 并返回非零；启动器追加 `SYNC_ABORTED`，说明容器未创建、VPN/Git 未开始。

容器启动由宿主机的 `scripts/run-container.sh` 包装：保留 `--rm`，另用私有 `--cidfile` 记录本次创建的容器 ID。正常退出或运行失败后检查并删除该 ID 对应的残留容器，反馈 `CONTAINER_REMOVED`；创建未发生则反馈 `CONTAINER_NOT_CREATED`。只清理本次容器，不按名字猜测删除已有容器，也不执行全局 prune。原始失败原因与非零退出码保留；如果 runtime 不可达或强制删除失败，会明确输出 `CONTAINER_CLEANUP_FAILED` 及日志路径，不声称销毁成功。诊断日志、宿主机仓库和镜像不因容器删除而清空。

TCP 握手通过只表示当前执行检查的主机能连接该端口；它不验证 OpenVPN TLS、凭据、隧道路由或 Git，也不保证容器网络完全相同。检查不发送 VPN 用户名、密码或证书。

手动检查实际 VPN 目标：

```bash
# macOS：-G 设置 TCP 连接超时。
nc -vz -G 5 VPN_HOST VPN_PORT
# Linux：常见 OpenBSD netcat 用 -w 设置超时。
nc -vz -w 5 VPN_HOST VPN_PORT
```

公共探针可辅助对照，例如 [Portquiz HTTPS tester](https://portquiz.takao-tech.com/) 提供 TCP 端口测试；但公共探针可达不能代替实际 VPN 端点可达，也不自动作为项目启动依赖。

## 选择镜像来源

### 方式 A：直接拉取 CI 镜像，无需本地构建

镜像：`ghcr.io/chunyiw8080/codex-knowledge-update`，平台为 `linux/amd64` 或 `linux/arm64`，按宿主机架构选择。

```bash
VERSION=88a5fca7-arm64  # 格式示例；请替换为 Actions 摘要中的实际标签
./pull-image.sh "$VERSION"
IMAGE_TAG="ghcr.io/chunyiw8080/codex-knowledge-update:$VERSION" \
  ./run-repos.sh --work-dir "$WORK_DIR" --profile cn
```

第一条只拉取镜像，不启动容器或 VPN；第二条执行同步。本方式不需要本地构建。脚本默认选择宿主机架构，`IMAGE_ARCH` 可显式指定；异架构运行须先确认运行环境支持，不自动安装模拟器。

新发布的镜像标签统一为 `<镜像 SHA-256 前八位>-<架构>`，例如 `88a5fca7-arm64` 或 `88a5fca7-amd64`。示例标签只说明格式，实际值请从 [Actions 构建摘要](https://github.com/chunyiw8080/codex-knowledge-update/actions) 获取；它不是 Git commit，也不是本地 Docker image ID。发布前会检查镜像实际架构与后缀一致，之后不再生成无架构后缀的标签或 `latest`。

本分支使用 Linux + Docker：`uname -m` 为 `x86_64` 时选择 `-amd64`，为 `aarch64` / `arm64` 时选择 `-arm64`。Apple Container 用法保留在 [main 分支](https://github.com/chunyiw8080/codex-knowledge-update/tree/main)。两个分支的容器内 VPN/Git 程序保持一致。

需要完整内容固定时，可使用 `./pull-image.sh sha256:完整64位摘要`，并设置 `IMAGE_TAG=ghcr.io/chunyiw8080/codex-knowledge-update@sha256:完整64位摘要`。

GHCR 首次创建的包默认私有。包所有者需在 [Package settings](https://github.com/users/chunyiw8080/packages/container/codex-knowledge-update/settings) 中将可见性设为 Public，其他用户才能匿名拉取。私有包则需要另行授权 registry 登录；Git 仓库的 SSH 私钥不等同于 GHCR 登录凭据。

### 方式 B：保留本地构建

希望自行构建或修改镜像内代码时：

```bash
./build.sh
```

构建使用临时白名单上下文，仅传入 Dockerfile、程序和离线测试。公开 CA bundle 在构建时经 HTTPS 获取，Debian 软件源也使用 HTTPS。构建不会连接 VPN 或私有 Git 仓库。

本地构建完成后，先预览启动命令，再执行同步：

```bash
./run-repos.sh --work-dir "$WORK_DIR" --profile cn --dry-run
./run-repos.sh --work-dir "$WORK_DIR" --profile cn
# 或选择另一份配置
./run-repos.sh --work-dir "$WORK_DIR" --profile jp
```

## TXT 仓库列表

格式：`URL [branch] [directory-name]`。支持空行、`#` 注释，以及 HTTPS、`git@host:group/repo.git`、标准 SSH URL。

```text
# 读取远端默认分支，目录名由仓库名决定。
https://git.example.com/team/knowledge-base

# 指定分支与本机目录名。
https://git.example.com/team/build-tools main tools

# 用 - 表示读取远端默认分支。
git@git.example.com:team/handbook.git - handbook
```

HTTPS URL 会转换为对应服务器的 SSH 地址，复用 SSH 私钥。默认支持 SSH 22 端口；不会关闭主机密钥检查。不同服务器需要分别配置可信的主机密钥，且所选 VPN 必须提供通向它们的路由。

每个仓库的目录名必须唯一。修改 `$WORK_DIR/repo.txt` 后，下次启动生效，无需重新构建。

## 更新和输出

完整工作区默认保存到 `$WORK_DIR/repos/<directory-name>/`，包括 `.git`。

- 目标目录不存在：先克隆到临时目录，成功后发布为正式目录；初始采用单分支浅克隆。
- 已存在普通 Git 工作区：检查 origin、分支和本地改动，再执行 `git pull --ff-only`。
- 有本地改动、分支不符、历史分叉或权限错误：记录失败，继续处理其他仓库；不会自动 stash、reset 或删除本地修改。
- 全部成功退出码为 `0`；任意仓库失败退出码为 `1`。
- 每个仓库结果写入 `$WORK_DIR/output/repos/latest.json`，历史结果保存在同目录。

每次运行只连接一次 VPN。结束后关闭 VPN 并清理临时容器。脚本提供同步锁；请避免同时在宿主机对同一工作区执行其他 Git 写操作。

自定义清单或宿主机仓库根目录：

```bash
./run-repos.sh --work-dir "$WORK_DIR" --profile cn \
  --repos-file /绝对路径/repositories.txt \
  --repos-dir /绝对路径/仓库根目录
```

已有目录必须是普通 Git 克隆，当前版本不支持 `.git` 为文件的 linked worktree。

## 单仓库快照模式

如果需要无 `.git` 的文件快照，可明确指定仓库和分支：

```bash
./run-sync.sh --work-dir "$WORK_DIR" --profile cn \
  --repo-url https://git.example.com/team/knowledge-base \
  --branch main
```

结果位于 `$WORK_DIR/output/latest/repository/`，文件哈希、分支和精确提交记录在 `$WORK_DIR/output/latest/manifest.json`。已有成功快照会保留到下一次完整导出成功；缓存对应不同仓库时会停止，不会覆盖原缓存。

## 可选环境变量

| 变量 | 默认值 / 用途 |
| --- | --- |
| `VPN_CONFIG_DIR` | `--work-dir` 指定的目录；未指定时为项目下 `.local` |
| `SSH_KEY_PATH` | `$HOME/.ssh/id_ed25519` |
| `KNOWN_HOSTS_PATH` | 配置目录下的 `known_hosts` |
| `IMAGE_ARCH` | 构建和拉取时默认宿主机架构，可设 `amd64` / `arm64` |
| `IMAGE_TAG` | `codex-knowledge-update:debian13` |
| `VPN_PREFLIGHT_TIMEOUT` | 启动前 TCP 端点检查限时，默认 30 秒 / 端点；包括 DNS |
| `VPN_TIMEOUT` | VPN 初始化限时，默认 90 秒 |
| `GIT_TIMEOUT` | 每次 Git 操作限时，默认 1800 秒 |
| `VPN_DNS` | 可选的 VPN DNS IP，多个 IP 用空格分隔 |

VPN 推送的 DNS 由容器内脚本处理，仅影响该 Linux 容器。如果 VPN 不推送内部 DNS，可显式设置 `VPN_DNS`。

## 测试与发布检查

```bash
PYTHONPATH=. python3 -m unittest discover -s tests -v
bash -n prepare-files.sh build.sh pull-image.sh run-repos.sh run-sync.sh entrypoint.sh scripts/*.sh
python3 scripts/check_public_files.py
```

离线测试使用临时本地 Git 仓库验证克隆、快进更新、保留本地改动、拒绝历史分叉、列表校验和失败后继续等行为，不访问 VPN 或真实 Git 服务。

`.gitignore` 排除 `.local/`、真实主机密钥、`repos/` 及其他仓库工作区、缓存、日志、镜像包和本机测试报告。Docker 构建采用独立白名单，与 Git 忽略规则分开控制。

## GitHub Actions / CI/CD

编排文件：`.github/workflows/build-image.yml`。

- Pull request：公开文件检查、Shell 检查、离线测试、原生 ARM64 镜像构建，以及无网络的入口帮助测试；不发布镜像。
- `main` / `linux` 推送或在对应分支手动运行：上述检查通过后，使用仓库内置的 `GITHUB_TOKEN` 发布 GHCR；无需配置 VPN 或 SSH Secrets。
- 镜像先按实际摘要推送，通过入口测试后生成 `<SHA-256 前八位>-<架构>` 标签，并验证其摘要与原镜像一致。
- CI 构建和本机构建复用 `scripts/prepare-build-context.sh`，只传入明确列出的程序、离线测试与公开 CA bundle，不传入私有配置和文档仓库。

GitHub Actions 按分支选择原生 runner：`main` 使用 `ubuntu-24.04-arm` 构建 `linux/arm64`；`linux` 同时使用该 runner 和 `ubuntu-24.04`，分别构建 `linux/arm64` 与 `linux/amd64`。发布仅在这两个分支执行，发布任务拥有 `packages: write` 权限；PR 的验证任务只有代码读取权限。

首次发布后如无法匿名下载，检查 GHCR 包可见性和组织策略，不需要重新构建镜像来改变可见性。

## 中英文 Agent Skill

- [中文操作技能](skills/skill-cn.md)
- [English agent skill](skills/SKILL.md)

两个版本都从 Linux 发行版、硬件架构和 Docker CLI / daemon 检查开始，先询问文件保存位置、创建 `repos/`、等待用户准备文件并离线校验，再选择预构建镜像或本地构建。英文版已采用标准文件名 `skills/SKILL.md`。支持自动发现 `SKILL.md` 的 Agent，可按其目录规范加载；如选择中文版，可在安装到 Agent 技能目录时将副本重命名为 `SKILL.md`。也可直接让任何具备本机 CLI 能力的 Agent 阅读对应文件。

## 用于定时任务

定时任务调用 `./run-repos.sh --work-dir "$WORK_DIR" --profile cn` 并检查退出码及 JSON 报告即可。实际更新已安装知识库时，可在拉取成功后另行执行备份、索引更新和完整性校验。

本机执行要求 Linux 主机和 Docker daemon 可用；可由用户授权的调度器调用脚本。需要每次手动输入验证码或批准的 VPN 认证方式，不能仅靠本脚本实现无人值守连接。

## Docker 运行注意事项

启动器使用默认隔离网络，不发布服务端口；VPN 和 Git 都是主动出站连接。`--cap-add NET_ADMIN` 用于管理隧道和路由，`--device /dev/net/tun:/dev/net/tun` 暴露 TUN；不需要 `--privileged` 或 host 网络。容器以 root 运行，写入宿主机的文件可能归 root 所有，应按本机权限安排工作目录。

宿主机仍需 Python 3.9+、Git、OpenSSH 和 curl 等依赖。Docker daemon 无法访问、权限不足、TUN 不可用应分别诊断，不自动扩大权限或修改系统设置。
