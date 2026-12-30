#!/usr/bin/env bash
# 用一次性测试公钥和保留地址检查配置，绝不自动连接服务器或打开用户桌面。
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
mkdir -p runtime
tmp=$(mktemp -d "${TMPDIR:-/tmp}/XXXXX")
echo "本次隔离测试目录 $tmp"
mkdir "$tmp/home"
cp -r -- *.py *.in server icons bin "$tmp/"
cd "$tmp"
export HOME="$tmp/home"
ssh-keygen -q -t ed25519 -N '' -C sample -f mockhost
echo "192.0.2.1 $(cat mockhost.pub)" > sample_hosts
/usr/bin/python3 -B setup.py 192.0.2.1 22 --known-hosts sample_hosts
/usr/bin/python3 -B install-desktop.py
/usr/bin/python3 -B - <<'PY'
import json,tomllib,stat,subprocess
from pathlib import Path as P
a,b,c=[tomllib.loads(P(n).read_text()) for n in ('private/mesh/desktop.toml','phone/AVNC-Link.toml','deploy/relay.toml')]
assert a['network_identity']==b['network_identity']==c['network_identity']
assert a['flags']['no_tun'] and not b['flags']['no_tun']
assert a['flags']['private_mode'] and a['secure_mode']['enabled']
ssh,p2p=[json.loads(P('phone/'+n+'.json').read_text())['profiles'][0] for n in ('Ubuntu-AVNC','Ubuntu-P2P')]
assert ssh['port']==46151 and p2p['port']==46153 and ssh['channelType']==24 and p2p['channelType']==1
assert ssh['password']==p2p['password'] and ssh['securityType']==p2p['securityType']==19
assert ssh['sshPrivateKey']==P('private/android').read_text()
assert 'sshPrivateKey' not in p2p
assert all(stat.S_IMODE(p.stat().st_mode)==0o600 for p in P('phone').iterdir())
assert P('runtime/enabled').read_text().strip()=='off'
assert len(P('deploy/authorized_keys').read_text().splitlines())==2
assert len(list(P('home/.local/share/applications').glob('*.desktop')))==2
assert len(list(P('home/.config/autostart').glob('*.desktop')))==1
print('PASS credentials, ACL, endpoint files, two launchers and OFF state')
PY
