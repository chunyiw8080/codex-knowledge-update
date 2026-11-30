FROM debian:trixie-slim

LABEL org.opencontainers.image.title="vpn-git-sync" \
      org.opencontainers.image.description="One-shot OpenVPN and Git document synchronization"

# bootstrap-ca.pem is a public Mozilla CA bundle downloaded over HTTPS by build.sh.
# It lets apt use HTTPS before Debian's ca-certificates package is installed.
COPY --chmod=0644 bootstrap-ca.pem /etc/ssl/certs/ca-certificates.crt
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && chmod 0755 /etc/ssl /etc/ssl/certs \
    && printf 'Acquire::https::CaInfo "/etc/ssl/certs/ca-certificates.crt";\n' > /etc/apt/apt.conf.d/99-bootstrap-ca \
    && apt-get -o Acquire::Retries=3 -o APT::Update::Error-Mode=any update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       bash ca-certificates openvpn git openssh-client iproute2 \
       curl dnsutils rsync tini python3 util-linux \
    && rm -rf /var/lib/apt/lists/* \
    && rm /etc/apt/apt.conf.d/99-bootstrap-ca \
    && install -d -m 0700 /run/vpn /root/.ssh \
    && install -d /cache /out /usr/local/libexec /usr/local/share/vpn-git-sync \
    && dpkg-query -W -f='${Package}\t${Version}\n' \
       openvpn git openssh-client iproute2 python3 tini \
       > /usr/local/share/vpn-git-sync/packages.txt

COPY entrypoint.sh /usr/local/bin/vpn-git-sync
COPY vpn_helpers.py dns-hook.py sync_repos.py /usr/local/libexec/
COPY tests/ /tmp/vpn-git-sync-tests/
RUN chmod 0755 /usr/local/bin/vpn-git-sync /usr/local/libexec/dns-hook.py \
    && bash -n /usr/local/bin/vpn-git-sync \
    && PYTHONPATH=/usr/local/libexec python3 -m unittest discover -s /tmp/vpn-git-sync-tests -v \
    && openvpn --version > /usr/local/share/vpn-git-sync/openvpn-version.txt \
    && git --version \
    && rm -rf /tmp/vpn-git-sync-tests /usr/local/libexec/__pycache__

WORKDIR /work
ENTRYPOINT ["/usr/bin/tini", "-g", "--", "/usr/local/bin/vpn-git-sync"]
# A bare image run prints help. VPN connections require an explicit profile.
CMD ["--help"]
