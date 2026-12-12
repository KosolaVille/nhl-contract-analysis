#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu 24.04 server. Run as root:
#   curl -fsSL https://raw.githubusercontent.com/KosolaVille/nhl-contract-analysis/main/deploy/server-setup.sh | bash
# or copy the file over and run `bash server-setup.sh`. Safe to run again.
#
# Afterwards: log in as `deploy` with the same SSH key, fill in .env and deploy/certs/
# (docs/deploy.md), and run deploy/deploy.sh once.
set -euo pipefail
REPO=https://github.com/KosolaVille/nhl-contract-analysis.git
APP_DIR=/opt/nhl/nhl-contract-analysis

export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get upgrade -yq
apt-get install -yq ca-certificates curl git ufw unattended-upgrades fail2ban

# Security updates install themselves; the server reboots at 05:30 if one needs it.
cat > /etc/apt/apt.conf.d/52nhl-unattended <<'CONF'
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "05:30";
CONF
dpkg-reconfigure -f noninteractive unattended-upgrades

# Docker from Docker's own apt repository.
if ! command -v docker >/dev/null; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  # shellcheck disable=SC1091
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $VERSION_CODENAME stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi

# A deploy user with the same SSH key as root. It runs Docker, so treat its key like root's.
if ! id deploy >/dev/null 2>&1; then
  useradd --create-home --shell /bin/bash --groups docker deploy
  install -d -m 700 -o deploy -g deploy /home/deploy/.ssh
  install -m 600 -o deploy -g deploy /root/.ssh/authorized_keys /home/deploy/.ssh/authorized_keys
fi

# SSH: keys only, no root login.
cat > /etc/ssh/sshd_config.d/50-nhl.conf <<'CONF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
CONF
systemctl reload ssh

# Host firewall: SSH only. Port 443 is published by Docker, which bypasses ufw, so the
# web port is limited in the Hetzner Cloud Firewall to Cloudflare's addresses and
# Caddy refuses clients without Cloudflare's certificate (docs/deploy.md).
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw --force enable

install -d -o deploy -g deploy /opt/nhl /var/log/nhl /var/backups/nhl
[ -d "$APP_DIR/.git" ] || sudo -u deploy git clone --quiet "$REPO" "$APP_DIR"
install -d -m 700 -o deploy -g deploy "$APP_DIR/deploy/certs"
[ -f "$APP_DIR/.env" ] || install -m 600 -o deploy -g deploy "$APP_DIR/.env.example" "$APP_DIR/.env"

install -m 644 "$APP_DIR"/deploy/systemd/nhl-*.service "$APP_DIR"/deploy/systemd/nhl-*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now nhl-nightly.timer nhl-autodeploy.timer

echo "Server ready. Next: fill in $APP_DIR/.env and $APP_DIR/deploy/certs/, then run deploy/deploy.sh as deploy."
