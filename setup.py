#!/usr/bin/python3
"""生成本地独有的凭据和手机配置。不会连接 VPS 或改动 sshd。"""
import argparse
import base64
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import secrets
import shutil
import ssl
import subprocess as sp
import sys

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
os.umask(0o077)


def capture(*cmd):
    return sp.check_output(cmd, text=True).strip()


def setup(host, port, known_hosts):
    if os.geteuid() == 0:
        raise SystemExit('请以桌面普通用户运行，不要 sudo。')
    if not 1 <= port <= 65535:
        raise SystemExit('SSH 端口不正确')
    if len(os.fsencode(ROOT)) > 72 or any(x in str(ROOT) for x in '"%$\\`\n\r'):
        raise SystemExit('请使用简短目录，如 ~/ubuntu-android-remote')
    for name in ('ssh','ssh-keygen','openssl','socat','tigervncpasswd'):
        if not shutil.which(name):
            raise SystemExit('缺少依赖 '+name+'，请先按 README 安装。')
    if not Path('bin/easytier-core').is_file() or not Path('bin/easytier-cli').is_file():
        raise SystemExit('请先执行 bash fetch.sh')
    if any(Path(x).exists() for x in ('private','phone','deploy')):
        raise SystemExit('已有生成的配置，为避免覆盖请先检查或改用全新目录。')
    lookup = host if port==22 else f'[{host}]:{port}'
    matches = sp.run(['ssh-keygen','-F',lookup,'-f',str(known_hosts)],
                     text=True,capture_output=True,check=False)
    keys=[x for x in matches.stdout.splitlines() if x and not x.startswith(('#','@'))]
    if not keys:
        raise SystemExit('未找到已验证的主机公钥。请先人工核对指纹，再通过 SSH 登录一次 VPS。')
    for d in ('runtime','runtime/mesh','private','private/mesh','phone','deploy'):
        Path(d).mkdir(exist_ok=True,mode=0o700)
    def save(name,text):
        Path(name).write_text(text,encoding='utf-8')
    save('private/known_hosts','\n'.join(keys)+'\n')
    fingerprints=['SSH SHA256（核对手机显示的算法对应行）']
    for row in keys:
        _,alg,data=row.split()[:3]
        digest=base64.b64encode(hashlib.sha256(base64.b64decode(data)).digest()).decode().rstrip('=')
        fingerprints.append(alg+' SHA256:'+digest)
    for role,opts in [('desktop',['-t','ed25519']),('android',['-t','ecdsa','-b','256','-m','PEM'])]:
        sp.run(['ssh-keygen','-q',*opts,'-C','avnc-'+role,'-N','','-f','private/'+role],check=True)
    sp.run(['openssl','req','-x509','-newkey','rsa:3072','-nodes','-sha256','-days','730',
            '-subj','/CN=Ubuntu Remote','-addext','subjectAltName=IP:127.0.0.1,IP:10.93.18.1',
            '-keyout','private/desktop.key','-out','private/desktop.crt'],check=True,stderr=sp.DEVNULL)
    cert=ssl.PEM_cert_to_DER_cert(Path('private/desktop.crt').read_text())
    fingerprints.extend(['','VNC 证书 SHA1（对应 AVNC 提示）',hashlib.sha1(cert).digest().hex(' ').upper(),
                         'VNC 证书 SHA256',hashlib.sha256(cert).digest().hex(' ').upper()])
    save('fingerprints.txt','\n'.join(fingerprints)+'\n')
    password=''.join(secrets.choice('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789') for _ in range(8))
    result=sp.run(['tigervncpasswd','-f'],input=(password+'\n').encode(),capture_output=True,check=True)
    if len(result.stdout)!=8:raise SystemExit('VNC 凭据生成失败')
    Path('private/vnc.pass').write_bytes(result.stdout)
    save('private/桌面连接密码.txt',password+'\n')
    endpoint=dict(host=host,port=port,user='avncbridge',forward=46151)
    save('private/endpoint.json',json.dumps(endpoint)+'\n')
    # 两把公钥分别仅有远端监听或本地转发权限，和服务器的 Match User 规则取交集。
    desktop='restrict,port-forwarding,permitlisten="127.0.0.1:46151",permitopen="none.invalid:1",command="/usr/sbin/nologin" '
    mobile='restrict,port-forwarding,permitlisten="localhost:1",permitopen="127.0.0.1:46151",command="/usr/sbin/nologin" '
    save('deploy/authorized_keys',desktop+Path('private/desktop.pub').read_text()+mobile+Path('private/android.pub').read_text())
    profile=dict(name='Ubuntu · SSH 备用',host='127.0.0.1',port=46151,securityType=19,channelType=24,
                 password=password,imageQuality=2,useRawEncoding=False,sshHost=host,sshPort=port,
                 sshUsername='avncbridge',sshAuthType=1,sshPrivateKey=Path('private/android').read_text())
    save('phone/Ubuntu-AVNC.json',json.dumps(dict(version=1,profiles=[profile]),ensure_ascii=False,indent=2)+'\n')
    sp.run([sys.executable,'-B','profiles.py'],check=True)
    shutil.copyfile('private/mesh/relay.toml','deploy/relay.toml')
    for item in Path('server').iterdir():
        if item.is_file():shutil.copyfile(item,Path('deploy')/item.name)
    save('runtime/enabled','off\n')
    save('runtime/status.txt','远控已关闭，登录后保持关闭。\n')
    print('配置完成。按 README 部署 deploy/，再安装图标。只向自己的手机传送 phone/。')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('ipv4',type=ipaddress.IPv4Address)
    ap.add_argument('port',type=int)
    ap.add_argument('--known-hosts',type=Path,default=Path.home()/'.ssh/known_hosts')
    args=ap.parse_args()
    setup(str(args.ipv4),args.port,args.known_hosts)
