#!/usr/bin/env bash
# 只编译 X11 服务端。保留系统自带程序与 TLS。
set -euo pipefail
cd "$(dirname "$0")/.."
root="$PWD"
umask 077
mkdir -p bin runtime
dir=$(mktemp -d "$root/runtime/zh-build-XXXXXXXX")
cd "$dir"
echo "构建目录 $dir"
url=https://archive.ubuntu.com/ubuntu/pool/universe/t/tigervnc
curl -fsSL --retry 2 "$url/tigervnc_1.13.1+dfsg.orig.tar.xz" -o source.tar.xz
curl -fsSL --retry 2 "$url/tigervnc_1.13.1+dfsg-2build2.debian.tar.xz" -o distro.tar.xz
echo '9a3d26d3c7e51a6809c590a6f61c8cc4a68a001f50852895d45ec67f59a69347  source.tar.xz'|sha256sum -c -
echo '2edf772bdda00c89c969cef549f96b0d9aa8cee85df950d9a61b2b5342c9f141  distro.tar.xz'|sha256sum -c -
mkdir src
tar -xf source.tar.xz -C src --strip-components=1
tar -xf distro.tar.xz -C src
cd src
while read -r change; do
    case "$change" in ""|"#"*) continue;; esac
    patch -s -p1 < "debian/patches/$change"
done < debian/patches/series
patch -s -p1 < "$root/chinese/tigervnc-phone.patch"
cd ..
export CFLAGS="-O2 -fstack-protector-strong -D_FORTIFY_SOURCE=2"
export CXXFLAGS="$CFLAGS"
export LDFLAGS="-Wl,-z,relro,-z,now"
cmake -GNinja -S src -B build -DENABLE_NETTLE=OFF -DENABLE_GNUTLS=ON -DENABLE_NLS=OFF -DBUILD_VIEWER=OFF -DENABLE_H264=OFF -DCMAKE_BUILD_TYPE=Release -DCMAKE_SKIP_RPATH=TRUE
ninja -j4 -C build x0vncserver
install -m700 build/unix/x0vncserver/x0vncserver "$root/bin/X0tigervnc-zh"
