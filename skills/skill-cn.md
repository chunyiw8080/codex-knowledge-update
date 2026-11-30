---
name: apple-container-knowledge-update
description: 在 macOS 上检查并准备 Apple Container 环境，使用 OpenVPN 容器按 TXT 清单克隆或快进更新宿主机上的多个 Git 文档仓库。适用于部署、运行和排查 codex-knowledge-update；仅将文档下载到本机，不隐含安装知识库或发布代码。
---

# Apple Container 文档仓库更新

使用项目 `https://github.com/chunyiw8080/codex-knowledge-update`，在 Linux 容器内连接 OpenVPN 和读取 Git 仓库，将完整工作区保存在 macOS 挂载目录。按用户指定的工作范围执行以下流程；若当前任务只是编写或审阅本技能，不执行部署流程。

## 1. 首先检查 macOS 版本与架构

先运行只读检查，再决定后续操作：

```bash
uname -s
sw_vers -productVersion
sw_vers -buildVersion
uname -m
sysctl -n hw.optional.arm64 2>/dev/null || true
sysctl -in sysctl.proc_translated 2>/dev/null || true
```

- 确认操作系统是 Darwin/macOS，并记录实际版本与硬件架构。
- Apple Container 当前上游支持环境为 Apple Silicon、macOS 26 或更高版本；同时核对准备使用的具体发行版本要求。
- `uname -m` 为 `x86_64` 时，结合 `hw.optional.arm64` 和 `sysctl.proc_translated` 区分 Intel Mac 与 Rosetta 转译进程。Apple Silicon 上优先使用原生 ARM64 工具链。
- 当前主机不满足要求时，说明具体不匹配项并停止此部署路径。不要自行升级 macOS，或改用 Docker Desktop、Podman 等替代产品。

版本要求来源：[Apple Container 官方 README](https://github.com/apple/container#requirements)。后续执行时重新核对，不把本技能的核对日期当作永久版本保证。

## 2. 然后检查 Apple Container 是否安装

```bash
command -v container
test -x /usr/local/bin/container && /usr/local/bin/container --version
```

如果在 PATH 中找到命令，执行：

```bash
container --version
container system status
container run --help
container build --help
```

分别处理以下情况：

- **已安装并可用**：记录 CLI 和服务端版本，检查实际 CLI 是否提供 `--cap-add`、目录挂载及 `--entrypoint` 等所需参数，继续使用现有安装。
- **已安装但不在 PATH**：核实 `/usr/local/bin/container`，在本次会话使用绝对路径或补充 PATH；不因 PATH 问题重复安装。
- **服务未运行**：若用户授权部署或执行同步，可运行 `container system start`；启动前记录现有服务、容器和构建实例状态。
- **命令被执行环境拒绝**：`Operation not permitted` 等错误可能来自 Agent 沙箱或本机服务访问权限。按当前工具机制处理必要权限，不把它直接判定为“未安装”或“服务损坏”。
- **确实未安装或版本不兼容**：仅在用户任务包含环境准备时进行安装或适配。只读检查任务不包含安装授权。

需要安装时，从 [官方 Releases](https://github.com/apple/container/releases) 选择与主机及项目兼容的正式 ARM64 安装包，记录版本和来源。安装前使用 `pkgutil --check-signature` 核验包签名；若发行版提供校验值，同时核对校验值。按当前环境的权限流程安装；管理员密码或必须由用户完成的系统交互交还用户处理，不索取密码文本。

不自动卸载、重置或升级可用的 Container 安装，不停止其他任务的容器。

## 3. 确定项目路径和本次执行范围

定位用户指定的项目目录。已有工作副本时，读取当前 `README.md`、`run-repos.sh --help`、`run-sync.sh --help`，以实际脚本参数为准；不覆盖已有配置或本地修改。后续所有 `./…` 项目脚本均在该项目根目录执行。

如果用户要求从零部署且没有工作副本，在选定的新目录克隆公开项目。不要为了运行同步而更新或覆盖用户另一个正在使用的副本。

明确使用哪个配置别名、哪个 TXT、哪个本机仓库根目录；复用对话中已经给出的选择。`cn`、`jp` 只是配置别名，不能据名称猜测服务器，也不自动切换配置。

遵守用户已给出的边界：

- “只构建，不启动”：可以使用必要的 BuildKit 构建实例，但不执行目标容器、TUN 运行测试、VPN 连接或远端仓库拉取。
- “先看草稿、不上传”：只准备本地文件，不暂存、提交或推送。
- 用户要求实际同步时，才进入 VPN 和 Git 运行步骤；还未具备配置或网络条件时，继续完成不依赖它们的准备工作。

本流程不隐含创建定时任务、安装宿主机 VPN、推送 Git/镜像，或覆盖已安装的知识库。用户另行要求这些动作时，再按其范围处理。

## 4. 检查依赖并准备私有配置

确认宿主机的 Git、curl、Bash 和 Python 3.9+ 可用，读取项目实际依赖要求。选择原生 `linux/arm64` 镜像，不默认使用 x86 仿真。

真实配置放入项目下被 Git 忽略的 `.local/`，或用户指定的独立目录。先检查现有文件；缺少文件时才从根目录示例复制，不覆盖已经填写的配置。

| 配置 | 内容 |
| --- | --- |
| `repositories.txt` | 仓库 URL，可选分支和目录名 |
| `openvpn-cn.conf` / `openvpn-jp.conf` | 实际使用的 OpenVPN 配置 |
| `vpn.auth` | 两行：VPN 用户名、VPN 密码 |
| `known_hosts` | 已通过可信来源核实的 Git 服务器公共主机密钥 |

配置目录权限使用 `0700`，含凭据文件使用 `0600`。SSH 私钥通过 `SSH_KEY_PATH` 指定，未指定时检查项目默认的 `$HOME/.ssh/id_ed25519` 是否适用于目标仓库。

不要打印 VPN 密码、私钥、内嵌证书内容或带凭据的 URL；不要将这些材料写入 Dockerfile、构建参数、公开示例、提交或镜像层。保留项目的只读凭据挂载和白名单构建上下文。

根目录文件只是示例。存在 `YOUR_…`、`REPLACE_WITH_…` 等占位符时，不尝试实际连接。不要猜测缺失的服务器、密码、DNS 或仓库权限。

从用户提供的可信记录、已核实的现有 `known_hosts` 或管理员处获取服务器主机密钥。`ssh-keyscan` 本身不完成身份核验，不能把未经核实的扫描结果直接当作信任依据；不关闭 `StrictHostKeyChecking`。

当前脚本使用无口令 SSH 私钥；若实际密钥需要交互口令，先确认可用的 SSH agent 方案及是否需要适配脚本，不移除私钥口令。需要每次手动批准或输入验证码的 VPN，不应宣称能够无人值守运行。

## 5. 校验 TXT 和本机目标目录

清单格式为：

```text
# URL [branch] [directory-name]
https://git.example.com/team/knowledge-base
https://git.example.com/team/build-tools main tools
```

省略分支时查询远端默认分支，不猜测 `main` 或 `master`。HTTPS URL 会转换为对应的 SSH URL；确认 SSH 身份有读取权限，且所选 VPN 能到达目标 Git 服务器。

本机目标目录由 `--repos-dir` 指定，默认是项目下的 `repositories/`。每个清单条目的目录名必须唯一，不能通过 `..` 或符号链接指向挂载根目录之外。

已有目录必须是对应仓库的普通 Git 工作区；检查 origin、分支、本地改动和同步锁。保留用户文件，不把目录清空以便重新克隆，不执行自动 stash、`reset --hard`、`git clean` 或自动合并分叉历史。当前实现不支持 `.git` 为文件的 linked worktree。

仅做文件和参数预览时，运行：

```bash
./run-repos.sh --profile cn --dry-run
```

将 `cn` 替换为用户实际选择的别名。需要时同时传入 `--repos-file`、`--repos-dir`；配置位于外部目录时设置绝对路径 `VPN_CONFIG_DIR`。

## 6. 选择预构建镜像或本地构建，检查运行能力

让用户从两种方式中选择，沿用已给出的偏好。预构建镜像可用并满足当前接口时，不要求用户在本地构建。

**方式 A：直接拉取 CI 发布的 ARM64 镜像。** 镜像为 `ghcr.io/chunyiw8080/codex-knowledge-update`，无需启动本机 BuildKit：

```bash
./pull-image.sh latest
IMAGE_TAG=ghcr.io/chunyiw8080/codex-knowledge-update:latest \
  ./run-repos.sh --profile cn
```

拉取命令本身不启动容器或连接 VPN；第二条才执行同步。将 `cn` 替换为用户选择的配置。可把 `latest` 替换为 CI 摘要中提供的 8 位 tag；tag 是镜像实际 SHA-256 摘要去掉 `sha256:` 后的前 8 位，不是 Git 提交号。需要严格固定内容时，使用完整的 `镜像名@sha256:…` 引用并设置同一个 `IMAGE_TAG`。

记录拉取后的实际镜像摘要及 `linux/arm64` 平台，并核对其来源与脚本接口。`latest` 是可变别名。GHCR 新包默认私有：匿名拉取被拒绝时，核实是否已发布及包的可见性；需要时由包所有者在 GitHub Package settings 中改为 Public，或在用户授权下进行 registry 登录。不因此要求用户提供密码文本或擅自改用本地构建。

**方式 B：本地构建。** 用户选择本地构建、修改了镜像内代码或需要离线自维护镜像时，运行 `./build.sh`，随后用默认本地标签 `codex-knowledge-update:debian13` 调用同步脚本。可复用满足要求的已有镜像时不重复构建。

本地构建使用项目脚本的 HTTPS 软件源和公开 CA 引导，不为解决下载失败关闭 TLS 校验。构建中只运行离线测试，不用真实 VPN 或 Git 凭据验证镜像。CI 在 `main` 上完成测试后构建发布；PR 只测试、不发布。记录哪些检查已经执行，哪些仍待运行测试。

允许启动目标容器时，确认脚本授予 `NET_ADMIN`。若需要单独诊断 TUN，使用不挂载凭据、会自动清理的临时测试容器，以 `--entrypoint` 覆盖应用入口，执行：

```bash
test -c /dev/net/tun
ip tuntap add dev tun-check mode tun
ip link show tun-check
ip tuntap del dev tun-check mode tun
```

这些命令在容器内执行。设备节点存在或内核版本号本身不能证明接口可创建；必须以实际创建结果判断。测试接口显示 `DOWN` 是未启用和未配置地址时的正常状态。

`TUNSETIFF: Operation not permitted` 时，先检查创建容器时的 `--cap-add NET_ADMIN`；容器内 root 不会自动获得全部能力。不要默认授予 `ALL`，也不通过 sudo 或 chmod 假装补齐缺失的 capability。设备或驱动不可用时，先检查实际内核与设备暴露方式，不直接替换内核。

## 7. 连接 VPN 并顺序更新清单中的仓库

确认用户允许连接，且当前网络允许所选 VPN 的真实协议和端口。不要为了“测试”擅自改写 VPN 端口；网络受限时，报告所需条件并等待条件变化。

使用项目入口，不另写一套绕开其检查的 Git 更新流程：

```bash
./run-repos.sh --profile cn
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

检查 `output/repos/latest.json` 的整体状态和每项 `cloned`、`updated`、`unchanged`、`failed`。核对每个实际工作区的分支、HEAD 和本地改动状态；首次部署应验证首次克隆及后续更新这两条路径。

确认本次临时同步容器已清理、VPN 不再运行。只恢复本次改变的服务状态；如果本次启动了原本停止的 BuildKit，确认没有其他构建使用它后才停止，不影响其他任务。

向用户报告：

- 实际 macOS、硬件架构和 Container 版本，以及完成的准备步骤。
- 使用的配置别名、清单位置和宿主机仓库目录；不披露密码或私钥。
- 每个仓库的结果、分支和提交；失败项的证据与下一步条件。
- 构建或镜像拉取、TUN、VPN、Git、宿主机持久化分别是否实测，不能把“构建或拉取成功”表述为“同步成功”。

如用户选择单仓库文件快照，而非完整 Git 工作区，改用项目支持的 `run-sync.sh --profile … --repo-url … --branch …`；预构建方式同样设置 `IMAGE_TAG`。验证 `output/latest/manifest.json` 及文件哈希。快照没有 `.git`，不能直接 `git pull`。

下载仓库不等于完成知识库安装。只有用户明确要求安装时，才按目标知识库的目录、索引、版本记录、备份和校验流程处理；不自行运行上游 `setup.sh`。

## 跨 Agent 使用

本文件只依赖通用 Markdown 和本机 CLI，不依赖 Codex 专用工具或其他技能。支持 `SKILL.md` 的 Agent 可按其技能目录规范加载；其他 Agent 可直接读取本文件执行。所有操作仍受该 Agent 的本机访问能力、权限机制和用户指令约束，技能本身不授予额外权限。

## 参考

- [项目说明与当前脚本参数](https://github.com/chunyiw8080/codex-knowledge-update)
- [Apple Container 安装及系统要求](https://github.com/apple/container)
- [Apple Container CLI 参考](https://github.com/apple/container/blob/main/docs/command-reference.md)
- [Linux capability 配置](https://github.com/apple/container/blob/main/docs/runtime-configuration.md#control-linux-capabilities)
