#!/usr/bin/env bash
# 26 鍵 j q x r 上的小字 zh ch sh ng：按腔調題選項讀音推出該不該畫（oracle.py），對照引擎 Kewen.hideHint，詩四×香寫×一姨影 全組合。
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
AJAR="${ANDROID_HOME:-/opt/homebrew/share/android-commandlinetools}/platforms/android-35/android.jar"
W="$(mktemp -d)"; trap 'rm -rf "$W"' EXIT
python3 "$HERE/oracle.py" "$HERE/../../gen.py" > "$W/cases.json"
javac -nowarn -source 8 -target 8 -cp "$AJAR" -d "$W" "$HERE"/../engine/*.java "$HERE/HintTest.java" 2>&1 | grep -v 'warning\|bootstrap\|^注\|^Note' || true
java -cp "$W:$AJAR" HintTest "$W/cases.json"
