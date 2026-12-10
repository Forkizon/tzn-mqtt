#!/usr/bin/env bash
# Split debug info out of a release binary.
#
# usage: split-debug.sh <objcopy> <input-binary> <output-dir>
#
# Writes <output-dir>/<name> (stripped, with a .gnu_debuglink) and
# <output-dir>/<name>.debug. gdb finds the debug file through the debuglink
# when it sits next to the binary or under /usr/lib/debug.
set -euo pipefail

objcopy="$1"
in="$2"
out="$3"
name="$(basename "$in")"

mkdir -p "$out"
"$objcopy" --only-keep-debug --compress-debug-sections=zlib "$in" "$out/$name.debug"
"$objcopy" --strip-debug --strip-unneeded "$in" "$out/$name"
# --add-gnu-debuglink resolves the file by path, so run it from the output dir.
(cd "$out" && "$objcopy" --add-gnu-debuglink="$name.debug" "$name")
