#!/bin/sh
# xedit/tools — the macOS Vision helpers as universal binaries (Apple silicon + Intel) that run on macOS 12 and later:
#   textbox     text lines of frames (the R7/R8 text-on-flat gate, xedit/framegate.py)
#   subjectcut  a picture's subject on a transparent ground (removebg.py's last remover)
set -e
cd "$(dirname "$0")"
for t in textbox subjectcut; do
    swiftc -O -target arm64-apple-macos12.0 "$t.swift" -o "$t.arm64"
    swiftc -O -target x86_64-apple-macos12.0 "$t.swift" -o "$t.x86_64"
    lipo -create -output "$t" "$t.arm64" "$t.x86_64"
    rm -f "$t.arm64" "$t.x86_64"
done
