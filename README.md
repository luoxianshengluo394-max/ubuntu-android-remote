# 用 Android 远控 Ubuntu 桌面

[个人主页](https://heisenbergrv.com/#projects) · [下载工具包](https://github.com/luoxianshengluo394-max/ubuntu-android-remote/releases/latest/download/ubuntu-android-remote.zip) · [AVNC](https://github.com/gujjwal00/avnc/releases/tag/v3.3.1) · [EasyTier](https://github.com/EasyTier/EasyTier/releases/tag/v2.7.2)

我想出门后用手机看看电脑上正在跑的任务，给 Codex 发一整段中文，等任务结束再关机。这套工具会接回已经登录的桌面。手机退出后电脑继续等待，下一次登录会恢复上次的开关状态。

![开启远控](icons/enable.svg) ![关闭远控](icons/disable.svg)

## 适用范围与限制

| 设备 | 使用条件 |
| --- | --- |
| 电脑 | Ubuntu 24.04 LTS、x86_64、GNOME 46、Xorg、Python 3.12。需要已登录的图形会话和用户级 systemd。 |
| 手机 | Android，示例用 ARM64。AVNC 3.3.1 负责查看和操作，EasyTier 2.7.2 负责智能直连。 |
| 中继 | 自己管理的 Ubuntu 22.04 或 24.04 x86_64 VPS，固定公网 IPv4，可管理 SSH、systemd 和防火墙。建议先用干净的测试机。 |

不适用于 Wayland、iOS 或无人登录的开机界面。休眠和断电会中断远控。手机解锁后电脑旁的人能看到屏幕，离开会话前请锁屏。软件使用自有服务器，服务器租金和流量仍由提供商计费。

| 想做什么 | 点哪个连接 |
| --- | --- |
| 减少绕路 | 先在手机启动 EasyTier，再点 AVNC 的「Ubuntu · 智能直连」。优先尝试 IPv6 或 IPv4 点对点连接，不通时自动改走自己的 VPS 中继。 |
| 保留手机原来的 VPN，或者不运行 EasyTier | 在 AVNC 点「Ubuntu · SSH 备用」。这个入口固定经 VPS。两种入口之间需手动切换。 |

这套配置面向一台电脑和一部手机，同一时间接收一个会话。默认使用 10.93.18.0/24 虚拟网段，部署前请检查与已有路由是否冲突。配置过程需要你自己的服务器。仓库不附带任何已配对文件。第一次部署约需完成下列五步，后续只用点桌面图标和手机上保存的连接。

## 1　准备电脑

在 Ubuntu 终端检查以下输出。第一行应为 x11，第二行应为 x86_64。若为 Wayland，请保存工作并注销，在登录界面的齿轮里选 Ubuntu on Xorg。

```bash
echo "$XDG_SESSION_TYPE"
uname -m
sudo apt update
sudo apt install git python3 python3-gi gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1 \
  gnome-shell-extension-appindicator desktop-file-utils libnotify-bin \
  openssh-client openssl iproute2 socat curl unzip tigervnc-scraping-server tigervnc-tools
git clone https://github.com/luoxianshengluo394-max/ubuntu-android-remote.git ~/ubuntu-android-remote
cd ~/ubuntu-android-remote
bash fetch.sh
```

使用 ZIP 的读者跳过 git clone，将解压后的文件夹放到 ~/ubuntu-android-remote。请使用简短的本地私有目录，完整路径最多 72 字节，避免超过 Unix 套接字路径限制。以下命令除了 VPS 安装和 apt 安装以外，都用电脑的普通桌面用户执行。

fetch.sh 从官方发布页下载 EasyTier x86_64 压缩包，验证 SHA-256 后仅在 bin/ 解包。先确认 GNOME 的 Ubuntu AppIndicators 扩展已启用。可选运行 `bash tests/smoke.sh` 检查配置生成和图标，不使用真实服务器。

## 2　只在电脑上配对

在 VPS 控制台查看 SSH 主机公钥指纹，例如 sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub。将下面的文档示例地址、端口、管理员用户名换成自己的。首次登录提示的算法和指纹必须与控制台一致。验证后退出 SSH，再在电脑本地运行生成器。

```bash
VPS=192.0.2.1
PORT=22
ADMIN=ubuntu
ssh -p "$PORT" "$ADMIN@$VPS"
# 退出远程 shell 后继续
/usr/bin/python3 setup.py "$VPS" "$PORT"
```

setup.py 使用本机已核验的 known_hosts，生成两把不同的转发密钥、本地 VNC 证书、VNC 密码和私网密钥。已有配置不会被覆盖。VNC 密码受协议长度限制，仅与加密通道和证书校验一起使用。拒绝未知证书或意外变化的指纹。

| 生成物 | 去向 |
| --- | --- |
| private/ | 永远留在电脑，包括桌面私钥。 |
| fingerprints.txt | 留在电脑，首次手机连接时核对。 |
| deploy/ | 只通过已验证的 SSH 传给自己的 VPS，含两把公钥、私网密钥和安装脚本。 |
| phone/ | 只传给自己的手机，含自动登录所需的明文密码和手机专用私钥。 |

不要上传运行过的目录、截图或导出的服务器配置。更换设备时重新配对，并在 VPS 撤销旧公钥及旧组网密钥。

## 3　部署自己的中继

先阅读 server/install.sh、server/avncbridge.conf 和 server/avnc-relay.service。需要 VPS 已安装 curl、unzip、openssh-server、iproute2、systemd。保留原有管理员连接，确认另有控制台可用。下面的目录须为新目录。

```bash
ssh -p "$PORT" "$ADMIN@$VPS" 'umask 077 && mkdir avnc-deploy'
scp -P "$PORT" deploy/* "$ADMIN@$VPS:avnc-deploy/"
ssh -t -p "$PORT" "$ADMIN@$VPS" 'cd avnc-deploy && sudo bash install.sh'
```

脚本会创建 avncbridge 受限账户、安装 SSH 规则，校验配置和 root 有效规则后重载 SSH，启动 avnc-relay.service 并设为开机启动。账户禁止执行命令，手机和电脑的密钥只允许各自方向的转发。脚本遇到已有目录、用户名或端口冲突会停止，先检查冲突，不要盲目重跑。在新终端验证管理员仍可登录。

- 在云安全组和主机防火墙中放行 **37142/TCP 和 37142/UDP** 的 IPv4 入站，保留原有 SSH 访问。脚本不修改防火墙。
- 若 VPS 已启用 UFW，可在 VPS 执行下面命令。未启用时不要直接开启 UFW，以免断开管理通道。
- 37145 是管理端口，46151 是 SSH 回环转发，46153 是电脑本地转接。不要将这些端口、5900 或 3389 开放到公网。

```bash
sudo ufw allow in proto tcp from 0.0.0.0/0 to any port 37142
sudo ufw allow in proto udp from 0.0.0.0/0 to any port 37142
systemctl is-active avnc-relay
```

## 4　安装开关与中文输入

在 Ubuntu 电脑的项目目录运行以下命令。第二组是针对中文整句输入的可选构建，建议中文用户执行。它使用固定版本 Ubuntu 源包和补丁，在本目录编译，不覆盖系统 TigerVNC。后续需自行跟进安全更新。

```bash
/usr/bin/python3 install-desktop.py

sudo apt install build-essential cmake ninja-build patch pkg-config xz-utils \
  libgtk-3-dev libgnutls28-dev libpam0g-dev libpixman-1-dev libjpeg-dev zlib1g-dev \
  libxtst-dev libxdamage-dev libxfixes-dev libxrandr-dev libx11-dev libxext-dev
bash chinese/build.sh
```

搜索「开启远控」，点击后等待顶栏变绿。重复点击不会创建第二个服务。点击「关闭远控」或用顶栏菜单确认关闭，将立即断开并停止等待。图标保存在 ~/.local/share/applications，登录恢复入口位于 ~/.config/autostart。首次默认关闭。手机退出不会锁屏，也不会清除开启状态。新构建在下一次开启时生效。

## 5　安装安卓端并连接

从上方 GitHub 官方发布页获取 AVNC-3.3.1.apk 和 EasyTier 的 app-arm64-release.apk。其他 CPU 请按架构选择。用 USB 传送自己的 phone/ 三个配置文件。

| 文件 | 怎么用 |
| --- | --- |
| AVNC-Link.toml | EasyTier → 本地管理 → 创建网络 → Import Config → Save Config → Run Network。允许安卓 VPN 请求，等待 desktop 出现。 |
| Ubuntu-P2P.json | AVNC → Settings → Tools → Import/Export servers → Import。点「Ubuntu · 智能直连」。 |
| Ubuntu-AVNC.json | 用同一菜单再导入一次，保留已有条目，点「Ubuntu · SSH 备用」。 |

首次连接用 fingerprints.txt 核对服务器 SSH 指纹和 VNC 证书。新配置会提交 VNC 密码，电脑锁屏仍需自己的 Ubuntu 登录密码。不要在 AVNC 中输入服务器管理员密码。导入文件含敏感凭据，请在自用设备上妥善保管并开启手机锁屏。

## 日常使用

- **看线路**　电脑顶栏显示 IPv6 直连、P2P 直连、VPS 中继或 SSH 中继。在 EasyTier 查看 desktop 的连接状态。relay 那一行显示 P2P 只表示手机连上了中继。NAT、防火墙与网络环境会决定能否穿透。
- **发中文**　在远程桌面点选聊天框。电脑端选英文 US，手机用中文输入法。滑到 AVNC 虚拟按键栏的文字框，在手机选好整句并提交。确认文字进入电脑后再点发送。补丁会临时使用电脑剪贴板，并尝试恢复原文字或图片。富文本和文件列表可能丢失，历史记录软件也可能保存文本，不建议输入秘密。
- **退出和重连**　保存工作，先在电脑锁屏，再用安卓返回键离开 AVNC。电脑重新等待，可重复连接。切到后台可能不会断开。若要关机，用 Ubuntu 右上角的电源菜单并确认。下次登录 Xorg 后恢复上次的开关状态。
- **VPN 共存**　电脑端免 TUN，SSH 绑定默认物理网卡，特别的网络策略仍可能影响连接。安卓 EasyTier 通常会占用系统 VPN，保留手机原 VPN 时直接用 SSH 备用。自建组网仍可能使用公共 STUN 服务探测公网地址。

## 排障和停用

| 现象 | 先检查 |
| --- | --- |
| 图标没出现 | 登录 Xorg，启用 AppIndicators，检查 runtime/status.txt 和 systemctl --user status ubuntu-android-remote.service。 |
| 手机看不到 desktop | 检查电脑是否开启、手机 EasyTier 是否运行、VPS 两个协议是否放行，确认未被手机省电策略暂停。 |
| 智能入口失败 | 用 SSH 备用区分桌面问题和组网问题。检查 sshd 的 Include、AllowUsers 以及 46151 是否被占用。 |
| 仍显示中继 | 保持连接等自动切换，换 Wi-Fi 或 5G 比较。没有公网 IPv6 或遇到严格 NAT 时可能一直经中继。 |
| 中文丢失 | 确认 bin/X0tigervnc-zh 可执行，重新关闭并开启远控，先取消电脑上的拼音候选，再用侧滑框。若要回退，创建 private/use-stock-vnc 空文件后重启远控。 |

停止电脑端可在项目目录执行 /usr/bin/python3 tunnel.py stop。要撤销登录恢复，停用 ~/.config/autostart/ubuntu-avnc-restore.desktop。VPS 端可执行 sudo systemctl disable --now avnc-relay，再撤销专用公钥和 37142 防火墙规则。SSH 转发与 EasyTier 相互独立，泄露时两条入口都要撤销。

## 验证范围与来源

原型已在 Ubuntu 24.04 GNOME X11 与 Android 上实际连接，测试过 IPv6 直连、SSH 备用、中文整句、重复连接和登录状态恢复。公开版重新生成端口、密钥与路径，使用隔离目录检查导入配置及启动器。公开版已在隔离目录编译中文补丁。未在一台全新的 VPS 上完整实装公开版，也未逐一验证不同安卓品牌的后台策略。

第三方应用采用各自的许可协议。本仓库不分发 APK、运行中的配置或第三方预编译程序。TigerVNC 的修改以补丁形式提供，附原项目 GPL 许可文本。参考 [TigerVNC](https://github.com/TigerVNC/tigervnc)、[EasyTier 配置说明](https://easytier.cn/guide/network/configurations.html) 和 [AVNC](https://github.com/gujjwal00/avnc)。
