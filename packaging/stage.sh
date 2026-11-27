#!/bin/sh
# AppBuilder exports STAGE for a temporary package root. This never installs.
set -eu
: "${STAGE:?AppBuilder must provide a temporary STAGE directory}"
cd "$(dirname "$0")/.."
exec python3 tools/build_package.py --stage "$STAGE"
