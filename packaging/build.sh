#!/bin/sh
# AppBuilder's optional build hook: Python source needs no native compilation.
set -eu
cd "$(dirname "$0")/.."
exec python3 tools/build_package.py --check
