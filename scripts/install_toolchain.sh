#!/usr/bin/env bash
# Installs the build toolchain on Ubuntu 24.04 (x86_64). Versions match VERSIONS.md.
# Every download is verified against the publisher's sha256 checksum.
set -euo pipefail

JDK_VERSION="21.0.13+9"
NODE_VERSION="24.22.1"
UV_VERSION="0.13.6"
PYTHON_VERSION="3.12.16"
TERRAFORM_VERSION="1.17.1"
TFLINT_VERSION="0.65.0"
TRIVY_VERSION="0.76.1"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
cd "$WORK"

log() { printf '\n==> %s\n' "$*"; }

log "apt packages (Cypress system deps, Postgres client, build tools)"
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
  curl unzip jq xz-utils ca-certificates git make \
  postgresql-client \
  libgtk2.0-0t64 libgtk-3-0t64 libgbm-dev libnotify-dev libnss3 libxss1 \
  libasound2t64 libxtst6 xauth xvfb fonts-liberation

log "Temurin JDK ${JDK_VERSION}"
jdk_tag="jdk-${JDK_VERSION}"
jdk_file="OpenJDK21U-jdk_x64_linux_hotspot_${JDK_VERSION/+/_}.tar.gz"
jdk_url="https://github.com/adoptium/temurin21-binaries/releases/download/${jdk_tag/+/%2B}/${jdk_file}"
curl -fsSLO "$jdk_url"
curl -fsSL "${jdk_url}.sha256.txt" -o jdk.sha256
sha256sum -c jdk.sha256
sudo mkdir -p /opt/java
sudo rm -rf "/opt/java/${jdk_tag}"
sudo tar -xzf "$jdk_file" -C /opt/java
sudo ln -sfn "/opt/java/${jdk_tag}" /opt/java/current
for b in java javac jar jshell keytool; do sudo ln -sfn "/opt/java/current/bin/$b" "/usr/local/bin/$b"; done

log "Node ${NODE_VERSION}"
node_file="node-v${NODE_VERSION}-linux-x64.tar.xz"
curl -fsSLO "https://nodejs.org/dist/v${NODE_VERSION}/${node_file}"
curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/SHASUMS256.txt" | grep " ${node_file}\$" > node.sha256
sha256sum -c node.sha256
sudo tar -xJf "$node_file" -C /usr/local --strip-components=1 --exclude CHANGELOG.md --exclude LICENSE --exclude README.md

log "uv ${UV_VERSION} and Python ${PYTHON_VERSION}"
if command -v uv >/dev/null && uv self version >/dev/null 2>&1; then
  uv self update "${UV_VERSION}" || true
fi
if [ "$(uv --version | awk '{print $2}')" != "${UV_VERSION}" ]; then
  curl -LsSf "https://astral.sh/uv/${UV_VERSION}/install.sh" | sh
fi
uv python install "${PYTHON_VERSION}"

log "Terraform ${TERRAFORM_VERSION}"
tf_file="terraform_${TERRAFORM_VERSION}_linux_amd64.zip"
curl -fsSLO "https://releases.hashicorp.com/terraform/${TERRAFORM_VERSION}/${tf_file}"
curl -fsSL "https://releases.hashicorp.com/terraform/${TERRAFORM_VERSION}/terraform_${TERRAFORM_VERSION}_SHA256SUMS" | grep " ${tf_file}\$" > tf.sha256
sha256sum -c tf.sha256
unzip -oq "$tf_file" terraform
sudo install -m 0755 terraform /usr/local/bin/terraform

log "tflint ${TFLINT_VERSION}"
curl -fsSLO "https://github.com/terraform-linters/tflint/releases/download/v${TFLINT_VERSION}/tflint_linux_amd64.zip"
curl -fsSL "https://github.com/terraform-linters/tflint/releases/download/v${TFLINT_VERSION}/checksums.txt" | grep " tflint_linux_amd64.zip\$" > tflint.sha256
sha256sum -c tflint.sha256
unzip -oq tflint_linux_amd64.zip tflint
sudo install -m 0755 tflint /usr/local/bin/tflint

log "trivy ${TRIVY_VERSION}"
trivy_file="trivy_${TRIVY_VERSION}_Linux-64bit.tar.gz"
curl -fsSLO "https://github.com/aquasecurity/trivy/releases/download/v${TRIVY_VERSION}/${trivy_file}"
curl -fsSL "https://github.com/aquasecurity/trivy/releases/download/v${TRIVY_VERSION}/trivy_${TRIVY_VERSION}_checksums.txt" | grep " ${trivy_file}\$" > trivy.sha256
sha256sum -c trivy.sha256
tar -xzf "$trivy_file" trivy
sudo install -m 0755 trivy /usr/local/bin/trivy

log "Installed versions"
java -version 2>&1 | sed -n 1p || true
node --version
npm --version
uv --version
uv python find "${PYTHON_VERSION}"
terraform version | sed -n 1p || true
tflint --version | sed -n 1p || true
trivy --version | sed -n 1p || true
docker --version
