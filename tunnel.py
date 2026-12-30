#!/usr/bin/python3
"""远控开关。登录时按上次选择恢复，手机退出后继续等待。"""
import fcntl, json, os, re, selectors, signal, subprocess as sp, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
STATE=ROOT/'runtime'
PRIVATE=ROOT/'private'
ENDPOINT=json.loads((PRIVATE/'endpoint.json').read_text())
UNIT='ubuntu-android-remote.service'
VNC=ROOT/'bin/X0tigervnc-zh'
if not os.access(VNC,os.X_OK) or (PRIVATE/'use-stock-vnc').exists():
    VNC=Path('/usr/bin/X0tigervnc')
os.umask(0o077)

def ssh_cmd(key):
    route=sp.check_output(['/usr/sbin/ip','-4','route','show','default'],text=True)
    if 'dev ' not in route:raise ConnectionError()
    iface=route.split('dev ')[1].split()[0]
    if not re.fullmatch(r'[a-zA-Z0-9_.-]+',iface):raise RuntimeError('interface')
    # 将 SSH 连接绑定到默认网卡。
    return ['/usr/bin/ssh','-F','/dev/null','-nT','-v','-p',str(ENDPOINT['port']),
            '-i',str(PRIVATE/key),'-o','IdentitiesOnly=yes','-o','IdentityAgent=none',
            '-o','BatchMode=yes','-o','ConnectionAttempts=1','-o','ConnectTimeout=12',
            '-o','ServerAliveInterval=12','-o','ServerAliveCountMax=3',
            '-o','ExitOnForwardFailure=yes','-o','StrictHostKeyChecking=yes',
            '-o','UserKnownHostsFile="'+str(PRIVATE/'known_hosts')+'"','-o','UpdateHostKeys=no',
            '-o','ProxyCommand=/usr/bin/socat STDIO TCP4:%h:%p,so-bindtodevice='+iface+',connect-timeout=10',
            ENDPOINT['user']+'@'+ENDPOINT['host']]

def notify(msg):
    try:
        sp.run(['/usr/bin/notify-send','-a','手机远控','-i','preferences-desktop-remote-desktop','手机远控',msg],
               stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=3,check=False)
    except (OSError,sp.TimeoutExpired):
        pass

def enabled():
    try:return (STATE/'enabled').read_text().strip()=='on'
    except FileNotFoundError:return False

def remember(value):
    # 只有显式点击开关才能更改偏好。关机、注销或网络中断都保留原值。
    tmp=STATE/'enabled.new'
    with tmp.open('w') as f:
        f.write('on\n' if value else 'off\n')
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(STATE/'enabled')

def run():
    lock=open(STATE/'session.lock','a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    parts=[]
    sock=STATE/('session-%d.sock'%os.getpid())
    session=False
    testing=os.getenv('AVNC_TEST')=='1'
    ssh_ready=False
    via_mesh=False
    path='连接中'
    last_status=''
    def status(msg,show=False):
        nonlocal last_status
        if msg==last_status:return
        last_status=msg
        (STATE/'status.txt').write_text(msg+'\n')
        print(msg,flush=True)
        if show and not testing:notify(msg)
    def update(show=False):
        if session:
            kind=path if via_mesh else 'SSH 中继'
            if kind in ('已组网','连接中'):kind='正在确认路径'
            status(f'手机已接入 · {kind}。断开后继续等待。')
        elif path in ('IPv6 直连','P2P 直连','VPS 中继'):
            status(f'已就绪，等待手机连接。智能入口可用 · {path}。',show)
        elif path=='已组网' or ssh_ready:
            note={'已组网':'智能入口已就绪','连接中':'智能入口连接中','不可用':'智能入口不可用'}.get(path,path)
            status('已就绪，等待手机连接。'+note+('，SSH 可用。' if ssh_ready else '，SSH 等待中。'),show)
        else:
            status('尚未接入手机，等待网络恢复后重试。可点击「关闭远控」停止。',show)
    stopping=False
    def stop(*args):
        # selectors 会吞掉 InterruptedError，改用明确的退出标志。
        nonlocal stopping
        stopping=True
    for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):signal.signal(sig,stop)
    def start(cmd):
        p=sp.Popen(cmd,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.STDOUT,env=dict(os.environ,LC_ALL='C'))
        parts.append(p)
        return p
    result='远控已停止。'
    rc=0
    try:
        if not os.getenv('DISPLAY') or os.getenv('XDG_SESSION_TYPE')=='wayland':
            raise RuntimeError('请在 Ubuntu 的 Xorg 桌面启动。')
        status('正在连接私人服务器…')
        panel=None
        if not testing:
            # 顶栏随本轮服务运行，不参与 SSH 和桌面连接的生命周期判断。
            try:
                panel=sp.Popen(['/usr/bin/python3','-B',str(ROOT/'indicator.py'),str(os.getpid())],
                               stdin=sp.DEVNULL)
            except OSError:
                print('顶栏指示器启动失败，仍可再次点击应用查看状态。',flush=True)
        vnc=start([str(VNC),'-display',os.environ['DISPLAY'],
                   '-desktop','Ubuntu','-rfbport','-1','-rfbunixpath',str(sock),'-rfbunixmode','0600',
                   '-SecurityTypes','X509Vnc','-X509Key',str(PRIVATE/'desktop.key'),
                   '-X509Cert',str(PRIVATE/'desktop.crt'),'-PasswordFile',str(PRIVATE/'vnc.pass'),
                   '-FrameRate','15','-PollingCycle','30','-CompareFB','1','-MaxProcessorUsage','25',
                   '-NeverShared=1','-DisconnectClients=0','-AcceptSetDesktopSize=0'])
        for _ in range(100):
            if sock.is_socket():break
            if vnc.poll() is not None:raise RuntimeError('桌面启动失败，请检查 X11 显示会话。')
            time.sleep(.05)
        if not sock.is_socket():raise RuntimeError('未找到桌面套接字。')
        sel=selectors.DefaultSelector()
        sel.register(vnc.stdout,selectors.EVENT_READ,vnc)
        buffers={vnc:b''}
        mesh=None
        want_mesh=not testing or os.getenv('AVNC_MESH_TEST')=='1'
        mesh_retry=0
        if not want_mesh:path='不可用'
        relay=None
        retry=0
        identify_at=None
        while not stopping:
            if identify_at is not None and time.monotonic()>=identify_at:
                identify_at=None
                if session:update()
            if want_mesh and mesh is None and time.monotonic()>=mesh_retry:
                mesh=start(['/usr/bin/python3','-B',str(ROOT/'mesh.py'),str(sock)])
                sel.register(mesh.stdout,selectors.EVENT_READ,mesh)
                buffers[mesh]=b''
            if relay is None and time.monotonic()>=retry:
                try:
                    relay=start(ssh_cmd('desktop')+['-N','-R',f"127.0.0.1:{ENDPOINT['forward']}:{sock}"])
                    sel.register(relay.stdout,selectors.EVENT_READ,relay)
                    buffers[relay]=b''
                except ConnectionError:
                    update(retry==0)
                    retry=time.monotonic()+12
            for key,_ in sel.select(.12 if identify_at else .4):
                if stopping:break
                proc=key.data
                data=os.read(key.fd,65536)
                if not data:
                    if proc is relay or proc is mesh:
                        sel.unregister(proc.stdout)
                        proc.stdout.close()
                        proc.wait(timeout=3)
                        parts.remove(proc)
                        buffers.pop(proc)
                        if proc is mesh:
                            mesh=None
                            path='不可用'
                            mesh_retry=time.monotonic()+10
                        else:
                            ssh_ready=False
                            relay=None
                            retry=time.monotonic()+12
                        update()
                        continue
                    raise RuntimeError('桌面服务异常退出，正在恢复。')
                lines=(buffers[proc]+data).split(b'\n')
                buffers[proc]=lines.pop()
                for line in lines:
                    if proc is mesh:
                        if line==b'MESH_ACCEPTED':
                            via_mesh=True
                            identify_at=None
                            if session:update()
                        elif line.startswith(b'PATH '):
                            value=line[5:].decode('utf-8','replace')
                            if value in ('已组网','IPv6 直连','P2P 直连','VPS 中继','连接中'):
                                path=value
                                if path!='连接中' or session or ssh_ready:update()
                    elif proc is relay:
                        if b'remote forward success' in line:
                            retry=0
                            ssh_ready=True
                            if not session:
                                update(True)
                        elif b'Permission denied (publickey' in line or b'Host key verification failed' in line:
                            print('SSH 认证失败，请检查密钥和服务器指纹。',flush=True)
                    elif b'Connections:' in line and b'accepted:' in line:
                        if session:continue
                        session=True
                        # 只允许当前手机操作。连接关闭后恢复套接字权限。
                        sock.chmod(0)
                        # 组网转接和 VNC 分别报告同一事件，等来源确认再显示线路。
                        if via_mesh or mesh is None:update()
                        else:identify_at=time.monotonic()+.1
                    elif b'Connections:' in line and b'closed:' in line:
                        session=False
                        identify_at=None
                        via_mesh=False
                        sock.chmod(0o600)
                        update()
    except (InterruptedError,KeyboardInterrupt):
        pass
    except RuntimeError as exc:
        result=str(exc);rc=1
    except Exception as exc:
        result='远控异常，正在恢复。错误类型 '+type(exc).__name__;rc=1
    finally:
        for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):signal.signal(sig,signal.SIG_IGN)
        for p in parts[::-1]:
            if p.poll() is None:p.terminate()
        for p in parts:
            try:p.communicate(timeout=7)
            except sp.TimeoutExpired:p.kill();p.communicate(timeout=3)
        if sock.is_socket():
            sp.run(['gio','trash',str(sock)],check=False)
        if rc and not testing:result='尚未接入手机，'+result
        status(result,rc!=0)
    return rc

def launch(action='start',expected_pid=None):
    with (STATE/'switch.lock').open('a') as guard:
        fcntl.flock(guard,fcntl.LOCK_EX)
        if action=='restore' and not enabled():return 0
        control=['systemctl','--user']
        info=sp.run(control+['show',UNIT,'-p','ActiveState','-p','MainPID'],
                    text=True,capture_output=True)
        fields=dict(line.split('=',1) for line in info.stdout.splitlines() if '=' in line)
        state=fields.get('ActiveState','inactive')
        if action=='stop':
            if expected_pid and fields.get('MainPID')!=str(expected_pid):return 1
            remember(False)
            if state not in ('inactive','failed'):
                # 顶栏进程属于本服务，不能等待自身退出。
                args=['--no-block'] if expected_pid else []
                if sp.run(control+args+['stop',UNIT]).returncode:
                    notify('未能停止，请检查顶栏状态。')
                    return 1
            if not expected_pid:
                (STATE/'status.txt').write_text('远控已关闭，登录后保持关闭。\n')
                notify('远控已关闭，登录后保持关闭。')
            return 0
        if not os.getenv('DISPLAY') or os.getenv('XDG_SESSION_TYPE')=='wayland':
            notify('请登录 Ubuntu 的 Xorg 桌面后开启远控。')
            return 1
        if state in ('active','activating','reloading'):
            if action=='start':
                remember(True)
                notify('远控已开启。手机断开后仍可再次连接。')
            return 0
        if state=='deactivating':
            sp.run(control+['stop',UNIT],check=True)
        r=sp.run(['systemd-run','--user','--quiet','--collect','--unit='+UNIT,
                  '--property=PartOf=graphical-session.target','--property=Restart=on-failure',
                  '--property=RestartSec=6s','--property=StartLimitIntervalSec=0',
                  '--property=TimeoutStopSec=12s','--property=UMask=0077',
                  '--setenv=DISPLAY='+os.environ.get('DISPLAY',''),
                  '--setenv=XAUTHORITY='+os.environ.get('XAUTHORITY',str(Path.home()/'.Xauthority')),
                  '--setenv=XDG_SESSION_TYPE='+os.environ.get('XDG_SESSION_TYPE',''),
                  '/usr/bin/python3','-B',str(ROOT/'tunnel.py'),'serve'])
        if r.returncode:notify('未能启动，请稍后再试。')
        elif action=='start':remember(True)
        return r.returncode

if __name__=='__main__':
    args=sys.argv[1:]
    if args==['serve']:sys.exit(run())
    if args in ([],['start'],['stop'],['restore']):sys.exit(launch(*args))
    sys.exit(2)
