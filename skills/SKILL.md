---
name: docker-knowledge-update
description: Inspect Linux architecture and Docker CLI/daemon access, then use an OpenVPN container to clone or fast-forward multiple host Git documentation repositories from a TXT list. Use to deploy, run, or troubleshoot codex-knowledge-update; downloading repositories does not imply installing a knowledge base or publishing code.
---

# Update Documentation Repositories with Docker

Use `https://github.com/chunyiw8080/codex-knowledge-update` to connect OpenVPN and read Git repositories inside a Linux container, keeping complete checkouts in mounted Linux directories. Follow the user's requested scope. If the current task is only to write or review this skill, do not execute its deployment workflow.

## 1. First inspect the Linux distribution and architecture

Run read-only checks before choosing images or installation steps:

```bash
uname -s
cat /etc/os-release
uname -m
```

Confirm Linux and record the distribution, version, and architecture. Map `x86_64` / `amd64` to `linux/amd64`, and `aarch64` / `arm64` to `linux/arm64`. This branch supports these two architectures. Do not substitute another runtime, change the OS, or install emulation for an unsupported host without the user's instruction.

## 2. Then check Docker CLI, daemon access, and TUN

```bash
command -v docker
docker --version
docker version
docker info
docker context show
test -c /dev/net/tun
```

Distinguish a missing CLI, a stopped or unreachable daemon, socket permission errors, and an unsuitable Docker context. Verify the intended daemon host and its architecture; bind-mount paths refer to that host. Reuse an existing usable installation. Starting a service or installing Docker must fit the user's authorized task; do not change socket permissions, add users to groups, reinstall, or restart other tasks' services automatically.

The launchers need `--cap-add NET_ADMIN` and `--device /dev/net/tun:/dev/net/tun`, a writable bind-mounted workspace, and outbound VPN/Git connectivity. Do not use `--privileged` or host networking. A rootless or restricted daemon may not provide the required device/capability access; report the actual restriction rather than assuming host root or a TUN node alone proves support.

When installation is within scope, follow the official Docker instructions for the detected distribution and verify the installed version. Do not apply another distribution's package commands or replace host networking/DNS configuration to make this project run.

## 3. Establish the project location and scope

Locate the user-selected project directory. For an existing checkout, read its current `README.md`, `run-repos.sh --help`, and `run-sync.sh --help`; actual script parameters are authoritative. Preserve existing configuration and local changes. Run all subsequent `./...` project scripts from that project root.

If a fresh deployment is requested and no checkout exists, clone the public project with `git clone --branch linux https://github.com/chunyiw8080/codex-knowledge-update.git` into the chosen new directory. Do not update or overwrite another working copy merely to run synchronization.

Determine the profile alias, TXT file, and host checkout root. Reuse choices already provided in the conversation. `cn` and `jp` are aliases; do not infer servers from those names or switch profiles automatically.

Honor existing boundaries:

- **Build only, do not start:** necessary BuildKit build instances are allowed, but do not execute the target container, runtime TUN tests, VPN connections, or remote repository fetches.
- **Review a draft, do not upload:** prepare local files only; do not stage, commit, or push.
- Proceed to VPN and Git execution only when actual synchronization is requested. If configuration or network prerequisites are missing, continue independent preparation work.

This workflow does not implicitly authorize creating schedules, installing a host VPN, pushing Git or images, or overwriting an installed knowledge base. Handle those separately if the user requests them.

## 4. Prepare files: create the workspace, then wait for the user

First verify host Git, curl, Bash, OpenSSH (`ssh-keygen`), and Python 3.9+. Use a native `linux/amd64` or `linux/arm64` image matching the intended Docker host.

**Ask first: “Which local directory should hold the VPN configuration, credentials, and repository list? Please provide an absolute path.”** Reuse a dedicated location already specified; do not ask again or guess one. Set `WORK_DIR` to the confirmed path and use that same value in subsequent commands. Keep private workspace data separate from public source files; the checkout's ignored `.local/` is also suitable.

After receiving the path, run:

```bash
./prepare-files.sh --work-dir "$WORK_DIR"
```

This creates the workspace and its `repos/` directory, using mode `0700` for new directories. It preserves existing files and does not copy example credentials. Checkouts belong in `repos/`; configuration belongs in its parent:

```text
user-selected-directory/
├── repos/
├── repo.txt
├── openvpn-cn.conf       # required when choosing cn
├── openvpn-jp.conf       # required when choosing jp; the other profile is optional
├── vpn.auth
└── known_hosts
```

**Then show the actual absolute path and the checklist below. Ask the user to place the files there and reply when ready. Wait at this handoff; do not pull or build an image, start VPN, or launch the synchronization container. Empty files, examples, and elapsed time do not establish readiness.**

| File | What the user supplies |
| --- | --- |
| `repo.txt` | Actual repository URLs, optionally branches and directory names, one repository per line |
| `openvpn-cn.conf` or `openvpn-jp.conf` | Complete selected OpenVPN profile; inline external certificate/key references or adapt mounts first |
| `vpn.auth` | Two lines: VPN username, then password |
| `known_hosts` | Git server public host keys verified through trusted sources; existing verified records may be reused |

Ask the user to save credentials locally, without pasting them into chat. Keep the SSH private key in its existing location and select it using `SSH_KEY_PATH`; the default is `$HOME/.ssh/id_ed25519`. Do not create another identity key or request a private-key copy just to complete this directory.

Once the user reports readiness, inspect the selected files, set credential-bearing files to mode `0600` without printing their contents, and run the offline check:

```bash
./prepare-files.sh --work-dir "$WORK_DIR" --check --profile cn
```

Replace `cn` with the selected alias. If inputs are missing or unsuitable, report the remaining items and wait for the user. Continue to image selection and execution only after this check passes. Passing establishes local file readiness; VPN, SSH authorization, and remote access still require runtime verification.

Existing deployments remain supported: `repo.txt` takes precedence, with `repositories.txt` accepted as a fallback. Without `--work-dir`, configuration still defaults to `.local/` and checkouts to the project's `repositories/`. Do not rename, move, or overwrite existing configuration just to migrate.

Do not print VPN passwords, private keys, inline certificates, or credential-bearing URLs. Do not place them in Dockerfiles, build arguments, public examples, commits, or image layers. Preserve read-only secret mounts and the allowlisted build context. Do not connect with `YOUR_...` or `REPLACE_WITH_...` placeholders or guess missing information.

Obtain host keys from trusted user records, verified existing `known_hosts`, or administrators. `ssh-keyscan` alone does not authenticate a server; do not automatically trust unverified scan output or disable `StrictHostKeyChecking`.

Current scripts use an unencrypted SSH private key. For a passphrase-protected key, establish a usable SSH agent approach and required adaptation; do not remove its passphrase. A VPN requiring fresh manual approval or verification codes cannot be claimed to run unattended.

Before pulling/building an image, run the explicit network preflight after the offline file check:

```bash
./prepare-files.sh --work-dir "$WORK_DIR" --check --check-network --profile cn
```

Use the selected profile. Probe the actual VPN endpoint, not a general public server. The check reads direct TCP remotes, transport/port defaults, connection blocks, and fallback endpoints, using a bounded DNS/TCP connect without credentials. All direct TCP candidates failing stops the launch; timeout alone does not establish which network device or policy caused it. `VPN_PREFLIGHT_TIMEOUT` controls launch-time checks (default 30 seconds per endpoint, maximum 60); standalone checks accept `--network-timeout`.

UDP and proxy/dynamic configurations may be explicitly `INCONCLUSIVE`; do not treat UDP `nc -zvu` success as proof. Preserve UDP fallbacks for runtime handshake verification. Successful TCP connect still does not prove VPN TLS/authentication, container reachability, or Git access. Public port testers are optional diagnostics and never replace the configured VPN target. Real launcher invocations repeat this check; `--dry-run` stays offline. If the current network blocks the VPN endpoint, report the evidence and wait for the user to change networks before starting synchronization.

For failed TCP preflight, report the configured host/port, error code and observed cause (DNS, timeout, refusal, no route, denied permission, or probe failure). Treat all candidate TCP endpoints failing as a hard stop; never infer Wi-Fi blocking from timeout alone. Preflight runs before container creation, so report that no container was started. For failures after creation, `scripts/run-container.sh` retains the original error/exit status and removes only the ID recorded by this run's `--cidfile`. Report cleanup success, or `CONTAINER_CLEANUP_FAILED` with its diagnostic path if removal could not be verified. Do not delete other containers, host repositories, logs, or images to satisfy cleanup.

## 5. Validate the TXT list and host destinations

List format:

```text
# URL [branch] [directory-name]
https://git.example.com/team/knowledge-base
https://git.example.com/team/build-tools main tools
```

If a branch is omitted, discover the remote default branch rather than guessing `main` or `master`. HTTPS URLs are converted to SSH. Verify that the SSH identity can read each repository and the selected VPN can reach its Git server.

The host checkout root defaults to `$WORK_DIR/repos/`; override it explicitly with `--repos-dir` when needed. Destination names must be unique and must not escape the mounted root through `..` or symlinks.

Existing destinations must be regular Git checkouts of the corresponding repositories. Check origin, branch, local changes, and synchronization locks. Preserve user files. Do not clear a directory to clone again, automatically stash, run `reset --hard` or `git clean`, or merge divergent histories. Linked worktrees with a `.git` file are currently unsupported.

For an input and command preview only:

```bash
./run-repos.sh --work-dir "$WORK_DIR" --profile cn --dry-run
```

Replace `cn` with the chosen alias. Supply `--repos-file` and `--repos-dir` when needed; set an absolute `VPN_CONFIG_DIR` for external configuration.

## 6. Choose a prebuilt image or local build, then check runtime support

Offer both methods and preserve the user's preference. When a compatible prebuilt image is available, do not require a local build.

**Method A: pull the CI-published native image.** The image is `ghcr.io/chunyiw8080/codex-knowledge-update`; a local build is not needed:

```bash
VERSION=88a5fca7-arm64  # Replace with an actual tag from the Actions summary.
./pull-image.sh "$VERSION"
IMAGE_TAG="ghcr.io/chunyiw8080/codex-knowledge-update:$VERSION" \
  ./run-repos.sh --work-dir "$WORK_DIR" --profile cn
```

The pull command does not start a container or connect VPN; the second command performs synchronization. Use the selected profile. Choose `-amd64` for an x86_64 host and `-arm64` for an ARM64 host. Obtain a real architecture-matching tag from the Actions summary; example tags only demonstrate the format. The prefix is the first eight hexadecimal characters of the actual image manifest SHA-256 digest, not a Git commit or Docker image ID. New releases use `<prefix>-<architecture>` and do not publish bare prefixes or `latest`. This `linux` branch publishes both `-amd64` and `-arm64`; `main` retains Apple Container instructions. For exact content pinning, use a full `image@sha256:...` reference and the same `IMAGE_TAG`.

Record the actual digest and verify the platform matches the target Docker host. `IMAGE_ARCH=amd64|arm64` explicitly selects the build/pull architecture; otherwise the scripts use the host architecture. For denied GHCR pulls, check publication and visibility, then use authorized registry login if required; do not request password text or silently switch to local builds.

**Method B: build locally.** When the user chooses a local build, changes image-internal code, or needs a self-maintained offline image, run `./build.sh`. Then use the default local tag `codex-knowledge-update:debian13` with the synchronization scripts. Reuse an already compatible local image when possible.

Local builds use the project scripts' HTTPS package sources and public CA bootstrap. Do not disable TLS verification to work around download errors. Build-time tests stay offline and do not use real VPN or Git credentials. CI publishes after tests pass on `main` (ARM64) or `linux` (AMD64 and ARM64); pull requests test without publishing. Distinguish checks already executed from pending runtime tests.

When starting the target container is allowed, verify `NET_ADMIN` and the TUN device mapping in the Docker command. If separate TUN diagnosis is needed, use a disposable container without secret mounts, override the application entrypoint with `--entrypoint`, and run:

```bash
test -c /dev/net/tun
ip tuntap add dev tun-check mode tun
ip link show tun-check
ip tuntap del dev tun-check mode tun
```

Run these commands inside the container. A device node or kernel version alone does not establish that a TUN interface can be created; use the actual creation result. `DOWN` is normal for an interface that has not been enabled or assigned an address.

For `TUNSETIFF: Operation not permitted`, first check `--cap-add NET_ADMIN`, the `--device /dev/net/tun:/dev/net/tun` mapping, and daemon restrictions at container creation. Container root does not automatically receive all capabilities. Do not default to `ALL` or pretend that sudo or chmod can add a missing capability. If the device or driver is unavailable, inspect the actual kernel and device exposure before considering kernel changes.

## 7. Connect VPN and process repositories sequentially

Confirm that connection is authorized and the current network permits the selected VPN's actual protocol and port. Do not rewrite its port merely to test connectivity. If the network blocks it, report the prerequisite and wait for a change.

Use the project entrypoint rather than a separate Git update flow that bypasses its checks:

```bash
./run-repos.sh --work-dir "$WORK_DIR" --profile cn
```

Set `IMAGE_TAG` for the prebuilt method. Other supported settings include `VPN_DNS`, `VPN_TIMEOUT`, and `GIT_TIMEOUT`. Current defaults are 90 seconds for VPN initialization and 1800 seconds per Git operation; inspect the actual script version.

Verify each layer:

1. VPN initialization completes and an actual tunnel interface exists inside the container.
2. Git server DNS resolves and the actual route traverses `tun0`.
3. SSH host-key verification and repository read authentication succeed.
4. Each missing checkout is cloned, or each existing checkout completes `git pull --ff-only`.
5. Files and `.git` are readable on the host mount, and reported commits match actual HEAD values.

An OpenVPN process, an accessible VPN port, or a web login redirect does not prove Git repository access. Check internal DNS separately. Use user-provided `VPN_DNS` when necessary; do not guess DNS addresses or modify host DNS.

Preserve local changes when one repository fails and continue the remaining list. Any failure must appear in a nonzero exit status and per-repository report. For rejected authentication, host-key mismatches, or TLS verification failures, identify the failing layer without weakening authentication or retrying indefinitely. Adjust operation timeouts and retry within scope only when evidence such as continued data arrival indicates that the previous limit was too short.

## 8. Verify, clean up, and report

Inspect overall and per-repository `cloned`, `updated`, `unchanged`, or `failed` states in `$WORK_DIR/output/repos/latest.json`. Verify actual branches, HEAD values, and local changes. For a fresh deployment, test both the initial clone and subsequent update paths.

Confirm that this run's temporary containers are removed and its VPN is stopped. Restore only service state changed by this task. Do not stop the Docker daemon or a builder if another task is using it. Do not disrupt other tasks.

Report:

- Actual Linux, hardware architecture, Docker CLI/server versions and context, and preparation completed.
- Selected profile, list location, and host checkout directories, without exposing passwords or private keys.
- Each repository's result, branch, and commit; evidence and next prerequisites for failures.
- Whether build or image pull, TUN, VPN, Git, and host persistence were actually tested. Do not equate a successful build or pull with successful synchronization.

If the user wants a file snapshot without `.git`, use `run-sync.sh --profile ... --repo-url ... --branch ...` instead, setting `IMAGE_TAG` when using a prebuilt image. Also pass `--work-dir "$WORK_DIR"` and verify `$WORK_DIR/output/latest/manifest.json` and file hashes. A snapshot has no `.git` and cannot be updated directly with `git pull`.

Downloading repositories is separate from installing a knowledge base. Install only when explicitly requested, using the destination's directory, index, version records, backup, and validation procedure. Do not run an upstream `setup.sh` on your own.

## Use across agents

This file relies only on Markdown and local CLI tools, not Codex-specific tools or other skills. Agents supporting `SKILL.md` may load the selected language according to their own skill-directory convention; other agents may read this file directly. All operations remain subject to that agent's host access, permission mechanisms, and user instructions. This skill grants no additional permissions.

## References

- [Linux branch and current parameters](https://github.com/chunyiw8080/codex-knowledge-update/tree/linux)
- [Docker Engine installation](https://docs.docker.com/engine/install/)
- [Docker run, capabilities and devices](https://docs.docker.com/engine/containers/run/)
- [Docker multi-platform builds](https://docs.docker.com/build/building/multi-platform/)
