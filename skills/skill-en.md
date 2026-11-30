---
name: apple-container-knowledge-update
description: Inspect and prepare Apple Container on macOS, then use an OpenVPN container to clone or fast-forward multiple host Git documentation repositories from a TXT list. Use to deploy, run, or troubleshoot codex-knowledge-update; downloading repositories does not imply installing a knowledge base or publishing code.
---

# Update Documentation Repositories with Apple Container

Use `https://github.com/chunyiw8080/codex-knowledge-update` to connect OpenVPN and read Git repositories inside a Linux container, keeping complete checkouts in mounted macOS directories. Follow the user's requested scope. If the current task is only to write or review this skill, do not execute its deployment workflow.

## 1. First inspect the macOS version and architecture

Run these read-only checks before deciding what to do next:

```bash
uname -s
sw_vers -productVersion
sw_vers -buildVersion
uname -m
sysctl -n hw.optional.arm64 2>/dev/null || true
sysctl -in sysctl.proc_translated 2>/dev/null || true
```

- Confirm Darwin/macOS and record the actual OS version and hardware architecture.
- Upstream Apple Container currently supports Apple Silicon and macOS 26 or later. Also verify requirements for the specific release you intend to use.
- If `uname -m` reports `x86_64`, use `hw.optional.arm64` and `sysctl.proc_translated` to distinguish an Intel Mac from a translated Rosetta process. Prefer native ARM64 tooling on Apple Silicon.
- If the host is unsupported, explain the exact mismatch and stop this deployment path. Do not upgrade macOS or substitute Docker Desktop, Podman, or another product on your own.

Source: [Apple Container requirements](https://github.com/apple/container#requirements). Recheck when executing this skill; its review date is not a permanent compatibility guarantee.

## 2. Then check whether Apple Container is installed

```bash
command -v container
test -x /usr/local/bin/container && /usr/local/bin/container --version
```

If the command is on PATH, run:

```bash
container --version
container system status
container run --help
container build --help
```

Handle these cases separately:

- **Installed and usable:** record CLI and server versions. Check actual CLI support for `--cap-add`, bind mounts, `--entrypoint`, and other required options. Reuse the existing installation.
- **Installed but absent from PATH:** verify `/usr/local/bin/container`; use its absolute path or adjust PATH for this session. Do not reinstall because of a PATH issue.
- **Service stopped:** if deployment or synchronization is authorized, run `container system start`. Record existing service, container, and builder state first.
- **Execution environment denies access:** errors such as `Operation not permitted` can originate from the agent sandbox or host service access restrictions. Use the environment's permission mechanism; do not immediately conclude that Container is missing or broken.
- **Actually missing or incompatible:** install or adapt only when environment preparation is within the user's task. A read-only inspection does not authorize installation.

When installation is needed, choose a compatible official ARM64 release from [Releases](https://github.com/apple/container/releases), recording its version and source. Check the package signature with `pkgutil --check-signature`; verify published checksums when provided. Follow the current environment's permission process. Let the user handle administrator passwords or required system interactions; do not request password text.

Do not automatically uninstall, reset, or upgrade a usable installation. Do not stop other tasks' containers.

## 3. Establish the project location and scope

Locate the user-selected project directory. For an existing checkout, read its current `README.md`, `run-repos.sh --help`, and `run-sync.sh --help`; actual script parameters are authoritative. Preserve existing configuration and local changes. Run all subsequent `./...` project scripts from that project root.

If a fresh deployment is requested and no checkout exists, clone the public project into the chosen new directory. Do not update or overwrite another working copy merely to run synchronization.

Determine the profile alias, TXT file, and host checkout root. Reuse choices already provided in the conversation. `cn` and `jp` are aliases; do not infer servers from those names or switch profiles automatically.

Honor existing boundaries:

- **Build only, do not start:** necessary BuildKit build instances are allowed, but do not execute the target container, runtime TUN tests, VPN connections, or remote repository fetches.
- **Review a draft, do not upload:** prepare local files only; do not stage, commit, or push.
- Proceed to VPN and Git execution only when actual synchronization is requested. If configuration or network prerequisites are missing, continue independent preparation work.

This workflow does not implicitly authorize creating schedules, installing a host VPN, pushing Git or images, or overwriting an installed knowledge base. Handle those separately if the user requests them.

## 4. Check dependencies and prepare private configuration

Verify host Git, curl, Bash, and Python 3.9+, consulting the project's actual requirements. Select native `linux/arm64` images rather than defaulting to x86 emulation.

Store real configuration in the Git-ignored `.local/` directory or another user-selected private directory. Inspect existing files first; copy root examples only when a file is missing, without overwriting completed configuration.

| Configuration | Contents |
| --- | --- |
| `repositories.txt` | Repository URLs, with optional branches and directory names |
| `openvpn-cn.conf` / `openvpn-jp.conf` | Actual OpenVPN profiles |
| `vpn.auth` | Two lines: VPN username, then password |
| `known_hosts` | Git server public host keys verified through trusted sources |

Use mode `0700` for the configuration directory and `0600` for credential-bearing files. Select the SSH private key with `SSH_KEY_PATH`; otherwise check that the default `$HOME/.ssh/id_ed25519` is appropriate for the repositories.

Do not print VPN passwords, private keys, inline certificate contents, or credential-bearing URLs. Do not place them in Dockerfiles, build arguments, public examples, commits, or image layers. Preserve read-only secret mounts and the allowlisted build context.

Root files are examples. If `YOUR_...`, `REPLACE_WITH_...`, or other placeholders remain, do not attempt real connections. Do not guess missing servers, passwords, DNS addresses, or repository permissions.

Obtain server host keys from trusted user-supplied records, verified existing `known_hosts`, or administrators. `ssh-keyscan` alone does not authenticate a server; do not trust unverified scan output automatically or disable `StrictHostKeyChecking`.

Current scripts use an unencrypted SSH private key. If the real key requires a passphrase, establish a usable SSH agent approach and any required script adaptation; do not remove the key's passphrase. Do not claim unattended operation for a VPN that requires manual approval or a fresh interactive verification code each time.

## 5. Validate the TXT list and host destinations

List format:

```text
# URL [branch] [directory-name]
https://git.example.com/team/knowledge-base
https://git.example.com/team/build-tools main tools
```

If a branch is omitted, discover the remote default branch rather than guessing `main` or `master`. HTTPS URLs are converted to SSH. Verify that the SSH identity can read each repository and the selected VPN can reach its Git server.

`--repos-dir` selects the host checkout root, defaulting to `repositories/` under the project. Destination names must be unique and must not escape the mounted root through `..` or symlinks.

Existing destinations must be regular Git checkouts of the corresponding repositories. Check origin, branch, local changes, and synchronization locks. Preserve user files. Do not clear a directory to clone again, automatically stash, run `reset --hard` or `git clean`, or merge divergent histories. Linked worktrees with a `.git` file are currently unsupported.

For an input and command preview only:

```bash
./run-repos.sh --profile cn --dry-run
```

Replace `cn` with the chosen alias. Supply `--repos-file` and `--repos-dir` when needed; set an absolute `VPN_CONFIG_DIR` for external configuration.

## 6. Choose a prebuilt image or local build, then check runtime support

Offer both methods and preserve the user's preference. When a compatible prebuilt image is available, do not require a local build.

**Method A: pull the CI-published ARM64 image.** The image is `ghcr.io/chunyiw8080/codex-knowledge-update`; local BuildKit is not needed:

```bash
./pull-image.sh latest
IMAGE_TAG=ghcr.io/chunyiw8080/codex-knowledge-update:latest \
  ./run-repos.sh --profile cn
```

The pull command does not start a container or connect VPN; the second command performs synchronization. Replace `cn` with the chosen profile. Replace `latest` with an 8-character tag from the CI summary when needed. This tag is the first eight hexadecimal characters of the actual image SHA-256 digest after removing `sha256:`, not a Git commit identifier. For exact content pinning, use a full `image@sha256:...` reference and set the same `IMAGE_TAG`.

Record the pulled image's actual digest and `linux/arm64` platform; check its source and script interface. `latest` is a moving alias. GHCR packages initially default to private: if anonymous pulls are denied, check publication and package visibility. The owner may need to set the package to Public in GitHub Package settings, or authorize registry login. Do not request password text or silently switch to a local build.

**Method B: build locally.** When the user chooses a local build, changes image-internal code, or needs a self-maintained offline image, run `./build.sh`. Then use the default local tag `codex-knowledge-update:debian13` with the synchronization scripts. Reuse an already compatible local image when possible.

Local builds use the project scripts' HTTPS package sources and public CA bootstrap. Do not disable TLS verification to work around download errors. Build-time tests stay offline and do not use real VPN or Git credentials. CI publishes only after tests pass on `main`; pull requests test without publishing. Distinguish checks already executed from pending runtime tests.

When starting the target container is allowed, verify that the launcher grants `NET_ADMIN`. If separate TUN diagnosis is needed, use a disposable container without secret mounts, override the application entrypoint with `--entrypoint`, and run:

```bash
test -c /dev/net/tun
ip tuntap add dev tun-check mode tun
ip link show tun-check
ip tuntap del dev tun-check mode tun
```

Run these commands inside the container. A device node or kernel version alone does not establish that a TUN interface can be created; use the actual creation result. `DOWN` is normal for an interface that has not been enabled or assigned an address.

For `TUNSETIFF: Operation not permitted`, first check `--cap-add NET_ADMIN` at container creation. Container root does not automatically receive all capabilities. Do not default to `ALL` or pretend that sudo or chmod can add a missing capability. If the device or driver is unavailable, inspect the actual kernel and device exposure before considering kernel changes.

## 7. Connect VPN and process repositories sequentially

Confirm that connection is authorized and the current network permits the selected VPN's actual protocol and port. Do not rewrite its port merely to test connectivity. If the network blocks it, report the prerequisite and wait for a change.

Use the project entrypoint rather than a separate Git update flow that bypasses its checks:

```bash
./run-repos.sh --profile cn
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

Inspect overall and per-repository `cloned`, `updated`, `unchanged`, or `failed` states in `output/repos/latest.json`. Verify actual branches, HEAD values, and local changes. For a fresh deployment, test both the initial clone and subsequent update paths.

Confirm that this run's temporary containers are removed and its VPN is stopped. Restore only service state changed by this task. If the task started a previously stopped BuildKit instance, stop it only after confirming no other build is using it. Do not disrupt other tasks.

Report:

- Actual macOS, hardware architecture, Container versions, and preparation completed.
- Selected profile, list location, and host checkout directories, without exposing passwords or private keys.
- Each repository's result, branch, and commit; evidence and next prerequisites for failures.
- Whether build or image pull, TUN, VPN, Git, and host persistence were actually tested. Do not equate a successful build or pull with successful synchronization.

If the user wants a file snapshot without `.git`, use `run-sync.sh --profile ... --repo-url ... --branch ...` instead, setting `IMAGE_TAG` when using a prebuilt image. Verify `output/latest/manifest.json` and file hashes. A snapshot has no `.git` and cannot be updated directly with `git pull`.

Downloading repositories is separate from installing a knowledge base. Install only when explicitly requested, using the destination's directory, index, version records, backup, and validation procedure. Do not run an upstream `setup.sh` on your own.

## Use across agents

This file relies only on Markdown and local CLI tools, not Codex-specific tools or other skills. Agents supporting `SKILL.md` may load the selected language according to their own skill-directory convention; other agents may read this file directly. All operations remain subject to that agent's host access, permission mechanisms, and user instructions. This skill grants no additional permissions.

## References

- [Project documentation and current parameters](https://github.com/chunyiw8080/codex-knowledge-update)
- [Apple Container installation and requirements](https://github.com/apple/container)
- [Apple Container CLI reference](https://github.com/apple/container/blob/main/docs/command-reference.md)
- [Linux capability configuration](https://github.com/apple/container/blob/main/docs/runtime-configuration.md#control-linux-capabilities)
