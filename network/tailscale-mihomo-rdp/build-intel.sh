#!/bin/bash
# Intel macOS only. Build in a scratch directory and keep only the two binaries.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
if [[ "$(uname -sm)" != "Darwin x86_64" ]]; then
  echo "This recipe targets Intel macOS." >&2
  exit 1
fi
xcode-select -p >/dev/null
command -v python3 >/dev/null
if [[ -e bin || -L bin ]]; then
  echo "bin already exists. Use a fresh checkout or reuse the current build." >&2
  exit 1
fi
work=$(mktemp -d /private/tmp/rdp-build.XXXXXXXX)
cleanup() {
  if [[ "$work" == /private/tmp/rdp-build.???????? && -d "$work" ]]; then
    chmod -R u+w "$work"
    rm -rf -- "$work"
  fi
}
trap cleanup EXIT
export HOME="$work/home" TMPDIR="$work/tmp" GOROOT="$work/go" GOPATH="$work/gopath"
export GOCACHE="$work/cache" GOMODCACHE="$work/gopath/pkg/mod" GOENV=off GOTOOLCHAIN=local
export GOMAXPROCS=2 GOPROXY=https://proxy.golang.org GOSUMDB=sum.golang.org
export GONOSUMDB=none GONOPROXY=none GOPRIVATE='' GOWORK=off GOFLAGS='' LC_ALL=C
mkdir -p "$HOME" "$TMPDIR" "$work/out"
archive=go1.26.12.darwin-amd64.tar.gz
checksum=2fe7122cfcb50fd1e41e804402900c9ff142bd00aa9e4ffaa0de4f0340b0b5e6
curl -q -fsSL --proto '=https' --proto-redir '=https' --retry 2 --max-time 300 \
  "https://go.dev/dl/$archive" -o "$work/$archive"
printf '%s  %s\n' "$checksum" "$work/$archive" | shasum -a 256 -c -
tar -xzf "$work/$archive" -C "$work"
export PATH="$GOROOT/bin:$PATH"
go version
go telemetry off
go mod download -json tailscale.com@v1.102.4 > "$work/module.json"
python3 - "$work/module.json" <<'PY'
import json, sys
with open(sys.argv[1]) as src:
    data = json.load(src)
if data.get("Sum") != "h1:FcAkb7MgfFFUIUASg18Mv5cAiraxb+eMgOQaOKqKyPo=":
    raise SystemExit("Unexpected Tailscale module hash")
PY
(
  cd "$GOMODCACHE/tailscale.com@v1.102.4"
  go build -mod=readonly -trimpath -buildvcs=false -ldflags="-s -w" \
    -o "$work/out/" ./cmd/tailscaled ./cmd/tailscale
  go mod verify
)
mkdir -m 700 bin
install -m 700 "$work/out/tailscale" "$work/out/tailscaled" bin/
echo "Ready: bin/tailscale and bin/tailscaled"
