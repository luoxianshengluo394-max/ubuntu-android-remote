"""生成本机、手机和中继的隔离组网配置。重新执行保留已配对的共享密钥。"""
from pathlib import Path
import json, secrets, uuid, os, tomllib, subprocess as sp, ipaddress
base=Path(__file__).resolve().parent
os.chdir(base)
os.umask(0o077)
private=base/'private/mesh'
phone=base/'phone'
host=str(ipaddress.IPv4Address(json.loads(Path('private/endpoint.json').read_text())['host']))
paths=[private/'desktop.toml',phone/'AVNC-Link.toml',private/'relay.toml']
if paths[0].exists():
    identity=tomllib.loads(paths[0].read_text())['network_identity']
else:
    identity={'network_name':'avnc-'+secrets.token_hex(6),'network_secret':secrets.token_hex(32)}
for n,path in enumerate(paths):
    name=['desktop','phone','relay'][n]
    tag=tomllib.loads(path.read_text())['instance_id'] if path.exists() else str(uuid.uuid4())
    common={'instance_name':'AVNC-'+name,'hostname':name,'instance_id':tag,
            'listeners':['tcp://0.0.0.0:37142','udp://0.0.0.0:37142'] if n==2 else ['tcp://0.0.0.0:37143','udp://0.0.0.0:37143','tcp://[::]:37144','udp://[::]:37144']}
    flags=dict(private_mode=True,enable_encryption=True,enable_ipv6=n!=2,no_tun=n!=1,
               enable_exit_node=False,disable_upnp=True,accept_dns=False,mtu=1280,
               disable_sym_hole_punching=n==2,relay_network_whitelist=identity['network_name'],
               disable_kcp_input=True,disable_quic_input=True)
    if n!=2:
        common['ipv4']=f'10.93.18.{n+1}/24'
        common['dhcp']=False
        flags.update(latency_first=False,disable_p2p=False,lazy_p2p=False)
    else:
        common['stun_servers']=[]
        common['stun_servers_v6']=[]
        flags.update(disable_p2p=True,disable_udp_hole_punching=True,disable_tcp_hole_punching=True)
    if n==0:
        flags['bind_device']=True
        common['tcp_whitelist']=['46153']
        common['udp_whitelist']=['1']
    def table(d):
        return ''.join(f'{k} = {json.dumps(v)}\n' for k,v in d.items())
    cfg=table(common)+'\n[network_identity]\n'+table(identity)+'\n[secure_mode]\nenabled = true\n'
    if n!=2:
        for protocol in ('udp','tcp'):
            cfg+=f'\n[[peer]]\nuri = "{protocol}://{host}:37142"\n'
    cfg+='\n[flags]\n'+table(flags)
    if n!=1:
        cfg+='''
[[acl.acl_v1.chains]]
name = "private-input"
chain_type = 1
enabled = true
default_action = 2
'''
    if n==0:
        cfg+='''
[[acl.acl_v1.chains.rules]]
name = "phone-only"
priority = 100
enabled = true
source_ips = ["10.93.18.2/32"]
destination_ips = ["10.93.18.1/32"]
protocol = 1
ports = ["46153"]
action = 1
'''
    path.write_text(cfg);path.chmod(0o600)
    r=sp.run(['bin/easytier-core','-c',str(path),'--state-dir','runtime/check','--check-config'],capture_output=True,text=True)
    print(name, r.returncode)
    if r.returncode:
        raise SystemExit('EasyTier 配置检查失败，请检查版本和参数')
p=json.loads(Path('phone/Ubuntu-AVNC.json').read_text())['profiles'][0]
profile={'name':'Ubuntu · 智能直连','host':'10.93.18.1','port':46153,'securityType':19,'channelType':1,'imageQuality':2,'useRawEncoding':False,'password':p['password']}
(phone/'Ubuntu-P2P.json').write_text(json.dumps(dict(version=1,profiles=[profile]),indent=2,ensure_ascii=False)+'\n')
