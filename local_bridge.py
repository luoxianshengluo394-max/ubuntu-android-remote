"""仅为已认证的本机组网客户端提供一次回环转接。VNC 的 TLS 始终终止在 TigerVNC。"""
import asyncio
from pathlib import Path
import socket
import sys

async def pump(reader, writer):
    while True:
        data = await reader.read(65536)
        if not data:
            return
        writer.write(data)
        await writer.drain()

async def serve(path, port, connected=None):
    if not path.is_socket() or not 1024 <= port <= 65535:
        raise ValueError("无效的本地套接字或端口")
    loop = asyncio.get_running_loop()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.setblocking(False)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(('127.0.0.1', port))
        listener.listen(1)
        print('READY',flush=True)
        client, _ = await loop.sock_accept(listener)
    with client:
        client.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        client.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 30)
        client.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 8)
        client.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)
        rx,tx = await asyncio.open_connection(sock=client)
        local_rx,local_tx = await asyncio.open_unix_connection(str(path))
        if connected is not None:
            connected()
        try:
            tasks = [asyncio.create_task(pump(rx,local_tx)), asyncio.create_task(pump(local_rx,tx))]
            await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            local_tx.close()
            tx.close()
            await asyncio.gather(local_tx.wait_closed(),tx.wait_closed(),return_exceptions=True)

if __name__ == '__main__':
    asyncio.run(serve(Path(sys.argv[1]),int(sys.argv[2])))
