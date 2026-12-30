#!/usr/bin/env bash
# 在独立的 Ubuntu VPS 上以 root 运行。先核对本目录文件和指纹。
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] || { echo '请在 VPS 上使用 sudo bash install.sh'; exit 1; }
[ "$(uname -m)" = x86_64 ]
for cmd in sshd ss curl unzip systemctl useradd; do command -v "$cmd" >/dev/null; done
sshd -t
for f in relay.toml authorized_keys avncbridge.conf avnc-relay.service; do test -s "$f"; done
if getent passwd avncbridge >/dev/null || getent group avncbridge >/dev/null; then echo '已存在 avncbridge，请检查现有部署。'; exit 1; fi
cfg=/etc/ssh/sshd_config.d/80-avncbridge.conf
for f in /opt/avnc-relay /var/lib/avncbridge "$cfg" /etc/systemd/system/avnc-relay.service; do
  if [ -e "$f" ] || [ -L "$f" ]; then echo "路径已存在 $f"; exit 1; fi
done
[ -z "$(ss -Hlnut '( sport = :37142 or sport = :37145 or sport = :46151 )')" ] || { echo '端口冲突'; exit 1; }
before=$(sshd -T -C user=root,host=localhost,addr=127.0.0.1|sha256sum)
install -d -m 755 /opt/avnc-relay
zip=/opt/avnc-relay/official.zip
curl -fsSL --retry 2 https://github.com/EasyTier/EasyTier/releases/download/v2.7.2/easytier-linux-x86_64-v2.7.2.zip -o "$zip"
echo "5778924eea15fc83f5019cbc26f578bb7d20e9e597c9306244d3561304b1329f  $zip"|sha256sum -c -
unzip -j "$zip" '*/easytier-core' -d /opt/avnc-relay
chmod 755 /opt/avnc-relay/easytier-core
install -m600 relay.toml /opt/avnc-relay/relay.toml
/opt/avnc-relay/easytier-core -c /opt/avnc-relay/relay.toml --check-config >/dev/null 2>&1
useradd -r -M -U -d /var/lib/avncbridge -s /usr/sbin/nologin avncbridge
install -d -m750 -o root -g avncbridge /var/lib/avncbridge /var/lib/avncbridge/.ssh
install -m640 -o root -g avncbridge authorized_keys /var/lib/avncbridge/.ssh/authorized_keys
install -m600 avncbridge.conf "$cfg"
trap 'mv "$cfg" /opt/avnc-relay/sshd.disabled' EXIT
sshd -t
[ "$before" = "$(sshd -T -C user=root,host=localhost,addr=127.0.0.1|sha256sum)" ]
effective=$(sshd -T -C user=avncbridge,host=localhost,addr=127.0.0.1)
for setting in 'maxsessions 0' 'permitlisten 127.0.0.1:46151' 'permitopen 127.0.0.1:46151' 'clientaliveinterval 15' 'allowstreamlocalforwarding no' 'passwordauthentication no'; do
  grep -Fx "$setting" <<<"$effective"
done
systemctl reload ssh
trap - EXIT
install -m644 avnc-relay.service /etc/systemd/system/avnc-relay.service
systemctl daemon-reload
systemctl enable --now avnc-relay.service
sleep 3
systemctl is-active avnc-relay
ss -lntH 'sport = :37142' | grep -q 37142
echo '中继启动成功。请在主机防火墙和云安全组放行 IPv4 的 37142/TCP 与 UDP。'
