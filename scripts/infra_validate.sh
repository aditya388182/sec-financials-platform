#!/usr/bin/env bash
# terraform fmt -check, terraform validate (both stacks, no backend, no AWS calls), tflint (AWS ruleset), trivy config.
set -euo pipefail
cd "$(dirname "$0")/../infra"
echo "## terraform fmt -check"; terraform fmt -check -recursive && echo "ok"
for d in bootstrap app; do
  echo "## terraform validate ($d)"
  (cd "$d" && terraform init -backend=false -input=false >/dev/null && terraform validate -no-color)
done
echo "## tflint (recommended preset + tflint-ruleset-aws 0.50.0)"
tflint --init --config "$PWD/.tflint.hcl" >/dev/null
for d in bootstrap app modules/*; do
  tflint --chdir="$d" --config "$PWD/.tflint.hcl" --format compact && echo "ok: $d"
done
echo "## trivy config (justified exceptions are #trivy:ignore comments next to each resource)"
trivy config --quiet --exit-code 1 . && echo "ok: 0 failures"
