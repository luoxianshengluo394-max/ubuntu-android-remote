#!/usr/bin/python3
"""安装两个用户级应用入口和按上次开关状态恢复的登录入口。"""
import os
from pathlib import Path
import subprocess as sp
root=Path(__file__).resolve().parent
os.umask(0o077)
if os.geteuid()==0 or not (root/'private/endpoint.json').is_file():
    raise SystemExit('请使用桌面普通用户先运行 setup.py')
for name in ('start','stop','restore'):
    d=Path.home()/('.config/autostart' if name=='restore' else '.local/share/applications')
    d.mkdir(exist_ok=True,parents=True)
    target=d/('ubuntu-avnc-'+name+'.desktop')
    s=(root/(target.name+'.in')).read_text().replace('@ROOT@',str(root))
    if target.is_symlink() or (target.exists() and target.read_text()!=s):
        raise SystemExit('已有其他版本的入口，未覆盖 '+str(target))
    target.write_text(s)
    target.chmod(0o700)
    sp.run(['desktop-file-validate',str(target)],check=True)
    print(target.name)
