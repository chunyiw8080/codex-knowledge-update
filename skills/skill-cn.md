---
name: docker-knowledge-update
description: 在 Linux 上检查并准备 Docker 环境，使用 OpenVPN 容器按 TXT 清单克隆或快进更新宿主机上的多个 Git 文档仓库。适用于部署、运行和排查 codex-knowledge-update；仅将文档下载到本机，不隐含安装知识库或发布代码。
---

# Docker 文档仓库更新

使用项目 `https://github.com/chunyiw8080/codex-knowledge-update`，在 Linux 容器内连接 OpenVPN 和读取 Git 仓库，将完整工作区保存在 Linux 挂载目录。按用户指定的工作范围执行以下流程；若当前任务只是编写或审阅本技能，不执行部署流程。

## 1. 首先检查 Linux 发行版和架构

先执行只读检查，再选择镜像或安装方式：

```bash
uname -s
cat /etc/os-release
uname -m
```

确认是 Linux，记录发行版、版本和架构。`x86_64` / `amd64` 对应 `linux/amd64`，`aarch64` / `arm64` 对应 `linux/arm64`。当前分支支持这两种架构；不为不支持的环境擅自换运行时、换操作系统或安装模拟器。

## 2. 然后检查 Docker CLI、daemon 和 TUN

```bash
command -v docker
docker --version
docker version
docker info
docker context show
test -c /dev/net/tun
```

分别判断 CLI 缺失、daemon 未启动或不可达、socket 权限不足、Docker context 选错等情况。核实目标 daemon 所在主机和架构，挂载路径以该主机为准。已有可用安装就复用；启动服务或安装 Docker 须符合用户任务范围，不自动改 socket 权限、加用户组、重装或重启其他任务的服务。

启动器需要 `--cap-add NET_ADMIN`、`--device /dev/net/tun:/dev/net/tun`、可写工作目录挂载和 VPN/Git 出站网络。不使用 `--privileged` 或 host 网络。rootless 或受限 daemon 可能无法提供所需设备和能力；应报告实际限制，不能仅凭宿主机 root 身份或 TUN 节点存在判断可用。

若任务包含安装，按检测到的发行版采用 Docker 官方安装方式，验证版本；不套用其他发行版的包管理命令，也不为运行项目替换宿主机网络或 DNS 配置。

## 3. 确定项目路径和本次执行范围

定位用户指定的项目目录。已有工作副本时，读取当前 `README.md`、`run-repos.sh --help`、`run-sync.sh --help`，以实际脚本参数为准；不覆盖已有配置或本地修改。后续所有 `./…` 项目脚本均在该项目根目录执行。

如果用户要求从零部署且没有工作副本，使用 `git clone --branch linux https://github.com/chunyiw8080/codex-knowledge-update.git` 在选定的新目录克隆公开项目。不要为了运行同步而更新或覆盖用户另一个正在使用的副本。

明确使用哪个配置别名、哪个 TXT、哪个本机仓库根目录；复用对话中已经给出的选择。`cn`、`jp` 只是配置别名，不能据名称猜测服务器，也不自动切换配置。

遵守用户已给出的边界：

- “只构建，不启动”：可以使用必要的 BuildKit 构建实例，但不执行目标容器、TUN 运行测试、VPN 连接或远端仓库拉取。
- “先看草稿、不上传”：只准备本地文件，不暂存、提交或推送。
- 用户要求实际同步时，才进入 VPN 和 Git 运行步骤；还未具备配置或网络条件时，继续完成不依赖它们的准备工作。

本流程不隐含创建定时任务、安装宿主机 VPN、推送 Git/镜像，或覆盖已安装的知识库。用户另行要求这些动作时，再按其范围处理。

## 4. 文件准备：先创建目录，再等待用户放入文件

先确认宿主机的 Git、curl、Bash、OpenSSH（`ssh-keygen`）和 Python 3.9+ 可用。镜像使用与目标 Docker 主机一致的原生 `linux/amd64` 或 `linux/arm64`。

**先询问用户：“VPN 配置、凭据和仓库清单要保存在本机哪个目录？请提供绝对路径。”** 已明确给出专用目录时沿用，不重复询问，也不自行猜测。将用户确认的路径赋给 `WORK_DIR`；下文所有命令使用同一个值。项目源码目录与私有工作目录分开，可以使用项目中已忽略的 `.local/`。

取得路径后，先执行：

```bash
./prepare-files.sh --work-dir "$WORK_DIR"
```

脚本创建工作目录及其 `repos/`，新目录权限为 `0700`；已有文件不被覆盖，也不复制示例凭据。`repos/` 是仓库保存位置，配置放在其上一级：

```text
用户指定的目录/
├── repos/
├── repo.txt
├── openvpn-cn.conf       # 选 cn 时需要
├── openvpn-jp.conf       # 选 jp 时需要，另一份可省略
├── vpn.auth
└── known_hosts
```

**创建完成后，把实际绝对路径及以下清单交给用户，明确请用户放好文件后回复。此时等待，不拉取或构建镜像，不启动 VPN 或同步容器。不要将空文件、示例文件或时间流逝当成用户已准备完成。**

| 文件 | 用户需要准备的内容 |
| --- | --- |
| `repo.txt` | 实际仓库 URL，可选分支和目录名，一行一个仓库 |
| `openvpn-cn.conf` 或 `openvpn-jp.conf` | 本次选择的完整 OpenVPN 配置；外部证书/私钥引用需内嵌，或先适配挂载 |
| `vpn.auth` | 两行：VPN 用户名、VPN 密码 |
| `known_hosts` | 通过可信来源核实的 Git 服务器公共主机密钥，可复用已核实的现有记录 |

让用户把文件保存在本机，不要求在聊天中粘贴凭据。SSH 私钥保留在原有位置，通过 `SSH_KEY_PATH` 指定；未指定时检查 `$HOME/.ssh/id_ed25519`。不要为凑齐文件生成新的身份密钥或要求复制私钥到工作目录。

用户回复准备完成后，检查所选文件并将含凭据文件权限设为 `0600`，不打印内容，然后执行离线校验：

```bash
./prepare-files.sh --work-dir "$WORK_DIR" --check --profile cn
```

将 `cn` 换成用户选择的配置。缺失或不合格时，给出待补齐项目并继续等待用户；校验通过后才进入镜像选择和运行阶段。检查通过只证明本机文件可用，VPN、SSH 权限及远端访问仍需运行验证。

兼容已有部署：脚本优先读取 `repo.txt`，缺少时接受 `repositories.txt`；未传 `--work-dir` 时保留 `.local/` 配置和项目下 `repositories/` 的旧默认值。不为迁移而改名、移动或覆盖已有配置。

不要打印 VPN 密码、私钥、内嵌证书内容或带凭据的 URL；不要将这些材料写入 Dockerfile、构建参数、公开示例、提交或镜像层。保留只读凭据挂载和白名单构建上下文。存在 `YOUR_…`、`REPLACE_WITH_…` 等占位符时，不尝试连接，不猜测缺失信息。

从用户提供的可信记录、已核实的现有 `known_hosts` 或管理员处取得主机密钥。`ssh-keyscan` 本身不完成身份核验，不把未经核实的扫描结果直接当作信任依据，不关闭 `StrictHostKeyChecking`。

当前脚本使用无口令 SSH 私钥；若密钥需要交互口令，先确认 SSH agent 方案及所需适配，不移除口令。每次需要批准或验证码的 VPN，不能宣称可以无人值守运行。

离线文件检查通过后、拉取或构建镜像前，增加网络 preflight：

```bash
./prepare-files.sh --work-dir "$WORK_DIR" --check --check-network --profile cn
```

使用实际选择的配置，探测配置中的真实 VPN 目标，不以通用公共服务器代替。检查解析 TCP 远端、协议/端口默认值、connection 块和回退端点，在限时内进行 DNS/TCP 连接，不发送凭据。全部可检查 TCP 目标失败时停止启动；超时本身不能确定是哪一侧网络策略造成。启动器可用 `VPN_PREFLIGHT_TIMEOUT` 设置限时，默认每端点 30 秒、最多 60 秒；独立检查可用 `--network-timeout`。

UDP 或代理、动态配置可能明确标记 `INCONCLUSIVE`，不把 UDP `nc -zvu` 成功当作证明，并保留 UDP 回退给真实握手验证。TCP 成功也不代表 VPN TLS/认证、容器网络或 Git 已验证。公共端口测试服务只可辅助诊断，不能代替配置目标。真实启动器会重复执行这项检查，`--dry-run` 仍离线；当前网络阻断时报告证据，等待用户切换网络后再同步。

TCP 预检失败时，明确报告目标主机/端口、错误码和实际观察到的原因（DNS、超时、拒绝连接、无路由、权限或探针异常）。所有候选 TCP 端点失败即停止；不能仅凭超时断言 Wi-Fi 策略阻断。预检在容器创建前执行，应说明未启动容器。创建后失败由 `scripts/run-container.sh` 保留原始错误/退出码，并只删除本次 `--cidfile` 记录的容器。必须报告清理成功，或在无法确认销毁时反馈 `CONTAINER_CLEANUP_FAILED` 和诊断路径，不删除其他容器、宿主机仓库、日志或镜像。

## 5. 校验 TXT 和本机目标目录

清单格式为：

```text
# URL [branch] [directory-name]
https://git.example.com/team/knowledge-base
https://git.example.com/team/build-tools main tools
```

省略分支时查询远端默认分支，不猜测 `main` 或 `master`。HTTPS URL 会转换为对应的 SSH URL；确认 SSH 身份有读取权限，且所选 VPN 能到达目标 Git 服务器。

本机目标目录默认是 `$WORK_DIR/repos/`，可用 `--repos-dir` 显式覆盖。每个清单条目的目录名必须唯一，不能通过 `..` 或符号链接指向挂载根目录之外。

已有目录必须是对应仓库的普通 Git 工作区；检查 origin、分支、本地改动和同步锁。保留用户文件，不把目录清空以便重新克隆，不执行自动 stash、`reset --hard`、`git clean` 或自动合并分叉历史。当前实现不支持 `.git` 为文件的 linked worktree。

仅做文件和参数预览时，运行：

```bash
./run-repos.sh --work-dir "$WORK_DIR" --profile cn --dry-run
```

将 `cn` 替换为用户实际选择的别名。需要时同时传入 `--repos-file`、`--repos-dir`；配置位于外部目录时设置绝对路径 `VPN_CONFIG_DIR`。

## 6. 选择预构建镜像或本地构建，检查运行能力

让用户从两种方式中选择，沿用已给出的偏好。预构建镜像可用并满足当前接口时，不要求用户在本地构建。

**方式 A：直接拉取 CI 发布的本机架构镜像。** 镜像为 `ghcr.io/chunyiw8080/codex-knowledge-update`，无需本地构建：

```bash
VERSION=88a5fca7-arm64  # 格式示例；替换为 Actions 摘要中的实际标签。
./pull-image.sh "$VERSION"
IMAGE_TAG="ghcr.io/chunyiw8080/codex-knowledge-update:$VERSION" \
  ./run-repos.sh --work-dir "$WORK_DIR" --profile cn
```

拉取命令本身不启动容器或连接 VPN；第二条才同步。使用用户选择的配置，按 x86_64 主机选 `-amd64`、ARM64 主机选 `-arm64`，从 Actions 摘要取得真实标签；示例值仅用于说明格式。前缀是镜像 manifest 实际 SHA-256 摘要的前八位，不是 Git 提交号，也不是 Docker image ID。新发布统一使用 `<前缀>-<架构>`，不再发布无后缀标签或 `latest`。当前 `linux` 分支发布 `-amd64` 和 `-arm64`，`main` 保留 Apple Container 用法。需要严格固定内容时，使用完整 `镜像名@sha256:…`，并设置相同 `IMAGE_TAG`。

记录实际摘要并核对其平台与 Docker 主机一致。构建和拉取默认使用宿主机架构，可用 `IMAGE_ARCH=amd64|arm64` 显式指定。GHCR 拉取被拒绝时核实发布状态和包可见性，需要时使用已授权的 registry 登录，不要求用户粘贴密码，也不擅自改为本地构建。

**方式 B：本地构建。** 用户选择本地构建、修改了镜像内代码或需要离线自维护镜像时，运行 `./build.sh`，随后用默认本地标签 `codex-knowledge-update:debian13` 调用同步脚本。可复用满足要求的已有镜像时不重复构建。

本地构建使用项目脚本的 HTTPS 软件源和公开 CA 引导，不为解决下载失败关闭 TLS 校验。构建中只运行离线测试，不用真实 VPN 或 Git 凭据验证镜像。CI 在 `main`（ARM64）或 `linux`（AMD64、ARM64）上完成测试后发布；PR 只测试、不发布。记录哪些检查已经执行，哪些仍待运行测试。

允许启动目标容器时，确认 Docker 命令授予 `NET_ADMIN` 并映射 `/dev/net/tun`。若需要单独诊断 TUN，使用不挂载凭据、会自动清理的临时测试容器，以 `--entrypoint` 覆盖应用入口，执行：

```bash
test -c /dev/net/tun
ip tuntap add dev tun-check mode tun
ip link show tun-check
ip tuntap del dev tun-check mode tun
```

这些命令在容器内执行。设备节点存在或内核版本号本身不能证明接口可创建；必须以实际创建结果判断。测试接口显示 `DOWN` 是未启用和未配置地址时的正常状态。

`TUNSETIFF: Operation not permitted` 时，先检查创建容器时的 `--cap-add NET_ADMIN`、`--device /dev/net/tun:/dev/net/tun` 和 daemon 限制；容器内 root 不会自动获得全部能力。不要默认授予 `ALL`，也不通过 sudo 或 chmod 假装补齐缺失的 capability。设备或驱动不可用时，先检查实际内核与设备暴露方式，不直接替换内核。

## 7. 连接 VPN 并顺序更新清单中的仓库

确认用户允许连接，且当前网络允许所选 VPN 的真实协议和端口。不要为了“测试”擅自改写 VPN 端口；网络受限时，报告所需条件并等待条件变化。

使用项目入口，不另写一套绕开其检查的 Git 更新流程：

```bash
./run-repos.sh --work-dir "$WORK_DIR" --profile cn
```

使用预构建镜像时设置对应 `IMAGE_TAG`。可按需要设置 `VPN_DNS`、`VPN_TIMEOUT`、`GIT_TIMEOUT`。当前默认 VPN 初始化限时为 90 秒，每次 Git 操作限时为 1800 秒；以所用版本的脚本为准。

逐层确认结果：

1. VPN 初始化完成，容器内存在实际隧道接口。
2. Git 服务器 DNS 可解析，实际路由经过 `tun0`。
3. SSH 主机密钥校验及仓库读取认证通过。
4. 每个仓库首次克隆成功，或现有工作区完成 `git pull --ff-only`。
5. 宿主机挂载目录内文件和 `.git` 可读取，运行报告中的提交与实际 HEAD 一致。

OpenVPN 进程存在、VPN 端口可达或网页返回登录跳转，都不能代替 Git 仓库读取成功。内部 DNS 需要单独检查；必要时使用用户提供的 `VPN_DNS`，不猜测 DNS 地址，不修改宿主机 DNS。

某个仓库失败时保留其本地改动并继续其他仓库；最终任何失败都应体现在非零退出码和逐仓库报告中。认证拒绝、主机密钥不匹配或 TLS 校验失败时，报告具体层次，不降低认证要求或无限重试。只有持续接收数据等证据表明限时过短时，才在授权范围内调整超时并进行有界重试。

## 8. 验收、清理和交付

检查 `$WORK_DIR/output/repos/latest.json` 的整体状态和每项 `cloned`、`updated`、`unchanged`、`failed`。核对每个实际工作区的分支、HEAD 和本地改动状态；首次部署应验证首次克隆及后续更新这两条路径。

确认本次临时同步容器已清理、VPN 不再运行。只恢复本次改变的服务状态；不停止其他任务正在使用的 Docker daemon 或构建器。

向用户报告：

- 实际 Linux、硬件架构、Docker CLI / server 版本及 context，以及完成的准备步骤。
- 使用的配置别名、清单位置和宿主机仓库目录；不披露密码或私钥。
- 每个仓库的结果、分支和提交；失败项的证据与下一步条件。
- 构建或镜像拉取、TUN、VPN、Git、宿主机持久化分别是否实测，不能把“构建或拉取成功”表述为“同步成功”。

如用户选择单仓库文件快照，而非完整 Git 工作区，改用项目支持的 `run-sync.sh --profile … --repo-url … --branch …`；预构建方式同样设置 `IMAGE_TAG`。同时传入 `--work-dir "$WORK_DIR"`，验证 `$WORK_DIR/output/latest/manifest.json` 及文件哈希。快照没有 `.git`，不能直接 `git pull`。

下载仓库不等于完成知识库安装。只有用户明确要求安装时，才按目标知识库的目录、索引、版本记录、备份和校验流程处理；不自行运行上游 `setup.sh`。

## 跨 Agent 使用

本文件只依赖通用 Markdown 和本机 CLI，不依赖 Codex 专用工具或其他技能。支持 `SKILL.md` 的 Agent 可按其技能目录规范加载；其他 Agent 可直接读取本文件执行。所有操作仍受该 Agent 的本机访问能力、权限机制和用户指令约束，技能本身不授予额外权限。

## 参考

- [Linux 分支与当前脚本参数](https://github.com/chunyiw8080/codex-knowledge-update/tree/linux)
- [Docker Engine 安装](https://docs.docker.com/engine/install/)
- [Docker 运行、capability 与设备](https://docs.docker.com/engine/containers/run/)
- [Docker 多架构构建](https://docs.docker.com/build/building/multi-platform/)
