#!/usr/bin/python3
"""开启后保持私有网络，手机退出只回收桌面连接，不重建组网。"""
import asyncio
import contextlib
import json
import os
from pathlib import Path
import signal
import sys
import time
from local_bridge import serve

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT/'private/mesh/desktop.toml'
RPC = '127.0.0.1:37145'
PORT = 46153
PHONE = '10.93.18.2'
os.umask(0o077)

def route(peers):
    online = any(row.get('hostname')=='relay' and row.get('cost')=='p2p' for row in peers)
    for row in peers:
        if str(row.get('ipv4','')).split('/')[0]!=PHONE:
            continue
        if row['cost']=='p2p':
            protocols=row.get('tunnel_proto','').lower().split(',')
            if all(proto.strip().endswith('6') for proto in protocols):
                return 'IPv6 直连'
            return 'P2P 直连'
        if row['cost'].startswith('relay('):
            return 'VPS 中继'
    return '已组网' if online else '连接中'

async def peers():
    check = await asyncio.create_subprocess_exec(
        str(ROOT/'bin/easytier-cli'),'-p',RPC,'-o','json','peer',
        stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL)
    try:
        data,_=await asyncio.wait_for(check.communicate(),3)
        if check.returncode:return []
        rows=json.loads(data)
        return rows if isinstance(rows,list) else []
    except (ValueError,asyncio.TimeoutError):
        return []
    finally:
        if check.returncode is None:
            with contextlib.suppress(ProcessLookupError):check.kill()
            await check.wait()

async def run(sock,config=PRIVATE,state=ROOT/'runtime/mesh'):
    state.mkdir(exist_ok=True,mode=0o700)
    stopping=asyncio.Event()
    for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):
        asyncio.get_running_loop().add_signal_handler(sig,stopping.set)
    core=await asyncio.create_subprocess_exec(
        str(ROOT/'bin/easytier-core'),'-c',str(config),'--state-dir',str(state),
        '-r',RPC,'--disable-env-parsing','--console-log-level','error',
        cwd=state,stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL)
    bridge=None
    accepted=False
    def connected():
        nonlocal accepted
        accepted=True
        print('MESH_ACCEPTED',flush=True)
    last=''
    missing_since=None
    async def wait_for_phones():
        nonlocal accepted,missing_since
        while True:
            try:
                await serve(sock,PORT,connected)
            except (PermissionError,ConnectionError):
                # SSH 正在使用桌面或手机提前取消，保持组网等待下一次接入。
                await asyncio.sleep(.15)
            finally:
                accepted=False
                missing_since=None
    try:
        # 只让本机回环地址接触桌面。网络内再通过 ACL 和白名单限制为手机访问此端口。
        bridge=asyncio.create_task(wait_for_phones())
        while not stopping.is_set() and core.returncode is None and not bridge.done():
            label=route(await peers())
            if core.returncode is not None:break
            if label!=last:
                print('PATH '+label,flush=True)
                last=label
            if accepted and label in ('连接中','已组网'):
                if missing_since is None:missing_since=time.monotonic()
                if time.monotonic()-missing_since>50:
                    bridge.cancel()
                    await asyncio.gather(bridge,return_exceptions=True)
                    bridge=asyncio.create_task(wait_for_phones())
            else:missing_since=None
            try:await asyncio.wait_for(stopping.wait(),2 if accepted else 3)
            except asyncio.TimeoutError:pass
        if bridge and bridge.done():bridge.result()
    finally:
        if bridge:
            bridge.cancel()
            await asyncio.gather(bridge,return_exceptions=True)
        if core.returncode is None:
            with contextlib.suppress(ProcessLookupError):core.terminate()
            try:await asyncio.wait_for(core.wait(),3)
            except asyncio.TimeoutError:
                core.kill()
                await core.wait()

if __name__=='__main__':
    asyncio.run(run(Path(sys.argv[1])))
