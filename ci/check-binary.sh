#!/usr/bin/env bash
# Hardening checks for a static musl release binary, with readelf only, so it
# works on binaries for any architecture.
#
# usage: check-binary.sh <stripped-binary> <debug-file> <pie|nopie>
#
# The third argument is what we expect: Rust's aarch64 and armv7 musl targets
# cannot link static-pie, only x86_64 can. The check fails if a binary does not
# match the expectation in either direction, so a change is noticed.
set -euo pipefail

bin="$1"
dbg="$2"
expect_pie="$3"
fail=0

ok()  { echo "  ok    $*"; }
bad() { echo "  FAIL  $*"; fail=1; }

echo "Checking $bin"

header="$(readelf -hW "$bin")"
segments="$(readelf -lW "$bin")"
dynamic="$(readelf -dW "$bin")"
sections="$(readelf -SW "$bin")"
# Read whole tables into variables: piping readelf into grep -q would fail
# under pipefail when grep exits early and readelf gets SIGPIPE.
dbg_sections="$(readelf -SW "$dbg")"

# Static: no program interpreter, no shared library dependencies.
if grep -q 'INTERP' <<<"$segments"; then
    bad "has a program interpreter, not statically linked"
elif grep -q '(NEEDED)' <<<"$dynamic"; then
    bad "has NEEDED shared libraries, not statically linked"
else
    ok "statically linked"
fi

# PIE (ASLR for the binary itself): ELF type DYN for static-pie, EXEC otherwise.
type="$(awk '/Type:/ {print $2}' <<<"$header")"
case "$expect_pie:$type" in
    pie:DYN)    ok "static-pie (ELF type DYN)" ;;
    nopie:EXEC) ok "not PIE (ELF type EXEC), as expected for this target" ;;
    pie:*)      bad "expected static-pie, ELF type is $type" ;;
    nopie:*)    bad "expected a non-PIE binary, ELF type is $type: update the expectation" ;;
    *)          bad "unknown expectation '$expect_pie'" ;;
esac

# RELRO segment; for static-pie also BIND_NOW (full RELRO). A non-PIE static
# binary has no dynamic section and no lazy binding to protect.
if grep -q 'GNU_RELRO' <<<"$segments"; then
    ok "RELRO segment present"
else
    bad "no GNU_RELRO segment"
fi
if [ "$type" = DYN ]; then
    if grep -Eq '\(FLAGS\).*BIND_NOW|\(FLAGS_1\).*NOW' <<<"$dynamic"; then
        ok "BIND_NOW (full RELRO)"
    else
        bad "no BIND_NOW, only partial RELRO"
    fi
fi

# Non-executable stack.
stack="$(grep 'GNU_STACK' <<<"$segments" || true)"
if [ -z "$stack" ]; then
    bad "no GNU_STACK segment, stack may be executable"
elif grep -Eq 'RWE[[:space:]]' <<<"$stack"; then
    bad "executable stack"
else
    ok "non-executable stack"
fi

# The stack protector is not checked here: musl defines __stack_chk_fail in the
# same object as its startup code, so the symbol is always present. CI passes
# -fstack-protector-strong to the C compiler explicitly instead.

# Stripped, with a debuglink to the separate debug file.
if grep -q '\.debug_info' <<<"$sections"; then
    bad "binary still has debug info"
else
    ok "debug info stripped"
fi
if grep -q '\.gnu_debuglink' <<<"$sections"; then
    ok "has .gnu_debuglink to $(basename "$dbg")"
else
    bad "no .gnu_debuglink section"
fi
if grep -q '\.debug_info' <<<"$dbg_sections"; then
    ok "debug file has debug info"
else
    bad "debug file has no .debug_info"
fi

exit "$fail"
