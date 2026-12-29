#!/bin/sh
set -eu

# /node is the official Node image's read-only /usr/local directory.
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    libstdc++6 libatomic1 git git-lfs ripgrep \
    curl wget ca-certificates openssl openssh-client jq sqlite3 \
    zip unzip 7zip xz-utils bzip2 zstd \
    tree file less rsync fd-find xxd dos2unix \
    procps psmisc lsof time iproute2 dnsutils netcat-openbsd iputils-ping net-tools \
    build-essential pkg-config patch shellcheck bc nano vim-tiny tmux fzf
rm -rf /var/lib/apt/lists/*
ln -s /usr/bin/fdfind /usr/local/bin/fd

# Debian's yq is a different CLI. Pin Mike Farah's binary for each guest architecture.
arch=$(dpkg --print-architecture)
case "$arch" in
    amd64) sha=6e92be74575f4a03255b0aff9f7fcba37071a26c955387d4f62ca21ed4e190e9 ;;
    arm64) sha=69d0349df0e6b6bcedc7261d4672c09169505fbbbce277e4a20dcec8ee7580e9 ;;
    *) echo "Unsupported sandbox architecture: $arch" >&2; exit 1 ;;
esac
curl -fsSL --retry 3 "https://github.com/mikefarah/yq/releases/download/v4.55.1/yq_linux_$arch" -o /usr/local/bin/yq
echo "$sha  /usr/local/bin/yq" | sha256sum -c -
chmod 755 /usr/local/bin/yq

cp /node/bin/node /usr/local/bin/node
cp -a /node/lib/node_modules /usr/local/lib/
ln -sf ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm
ln -sf ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx
PIP_ROOT_USER_ACTION=ignore python -m pip install --no-cache-dir 'ipython==9.18.1' 'uv==0.14.0'
mkdir -p /workspace

python -c 'import sys; assert sys.prefix == sys.base_prefix'
python -m pip check
git --version
rg --version
ipython --version
node --version
npm --version
npx --version
curl --version
uv --version
printf 'ok: true\n' | yq -o=json '.' | jq -e '.ok'
for tool in wget openssl ssh sqlite3 zip unzip 7z xz bzip2 zstd tree file less rsync fd xxd dos2unix \
    ps pstree lsof /usr/bin/time ip ss dig nc ping netstat gcc g++ make pkg-config patch git-lfs \
    shellcheck bc nano vi tmux fzf; do
    command -v "$tool"
done
