#!/usr/bin/env bash
# 只下载和校验 Linux x86_64 的 EasyTier，在当前目录解包。
set -euo pipefail
cd "$(dirname "$0")"
umask 077
mkdir -p bin runtime
file=runtime/easytier-linux.zip
curl -fLsS --retry 2 https://github.com/EasyTier/EasyTier/releases/download/v2.7.2/easytier-linux-x86_64-v2.7.2.zip -o "$file"
echo "5778924eea15fc83f5019cbc26f578bb7d20e9e597c9306244d3561304b1329f  $file" |sha256sum -c -
unzip -jo "$file" '*/easytier-core' '*/easytier-cli' -d bin
chmod 700 bin/easytier-core bin/easytier-cli
bin/easytier-core --version
