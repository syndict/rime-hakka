#!/usr/bin/env bash
# 把 ../dist 的最新方案與詞庫換進整合 APK，重算 checksums.json、對齊、以原金鑰重簽。
# 先跑 ../gen.py；本腳本不重新產生詞庫，也不改 Trime 引擎。
# 默認主題 shared/trime.yaml 換成仿 Gboard（theme/build_theme.py 純文字拼接生成）。
# 別用 YAML 庫讀寫主題再存：顏色 0x… 會變十進制，鍵盤一彈出就崩潰。
# 模擬器測試別用 adb push 往手機 rime 目錄放配置：屬主變 shell，Trime 同步寫不進去會 System.exit(10) 反覆崩。
# 名稱、圖標改在 APK 資源裏（apktool），見 README；本腳本只換資產。
# 用法：./repack.sh
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
DIST="$HERE/../dist"
ASSETS="$HERE/apk-assets/assets"
APK="$HERE/meihui_hakka_trime.apk"
KS="$HERE/../apk/meihui.keystore"
# 密碼不寫進腳本：環境變數 MEIHUI_KS_PASS，或金鑰旁的 meihui.keystore.pass（兩者都不進倉庫）
KS_PASS="${MEIHUI_KS_PASS:-$(cat "$KS.pass" 2>/dev/null || true)}"
[ -n "$KS_PASS" ] || { echo "缺簽名密碼：設 MEIHUI_KS_PASS 或放 $KS.pass"; exit 1; }
BT="${ANDROID_HOME:-/opt/homebrew/share/android-commandlinetools}/build-tools/35.0.0"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

for f in "$BT/zipalign" "$BT/apksigner" "$KS" "$APK"; do
  [ -e "$f" ] || { echo "缺少 $f"; exit 1; }
done

# 方案（客家話 26 鍵／自定義鍵盤、普通話）、詞庫、普通話旁注表、滑行音節表、詞表版本號（App 內“更新詞表”比新舊用）、Lua、授權；gen.py 產生多少個方案就帶多少個
FILES=($(cd "$DIST" && ls meihui_*.schema.yaml) meihui_hakka.dict.yaml $(cd "$DIST" && ls meihui_hakka_*.dict.yaml) meihui_putong_note.txt meihui_glide.txt meihui_qu.txt meihui_dict_version.txt $(cd "$DIST" && ls lua/meihui_*.lua) LICENSE-luna-pinyin.txt)

echo "[1/5] 生成主題、同步 dist → user/、apk-assets/"
python3 "$HERE/theme/build_theme.py"
# 頂欄“拼”的梅惠參考音表（App 內 PinyinTable 開）：從網站拼音資料重新生成；沒有 node 就沿用舊檔
NODE="$(command -v node || ls /opt/homebrew/opt/node@24/bin/node 2>/dev/null)"
if [ -n "$NODE" ]; then "$NODE" "$HERE/pinyin/make_pinyin_page.mjs"; else echo "  沒有 node：kewen_pinyin.html 沿用舊檔"; fi
[ -f "$HERE/apk-assets/assets/kewen_pinyin.html" ] || { echo "缺 apk-assets/assets/kewen_pinyin.html"; exit 1; }
# dist 已沒有的腔調方案（組合改過）從 user/、apk-assets/ 和 checksums 清掉
for d in "$HERE/user" "$ASSETS/shared"; do
  for f in "$d"/meihui_*.schema.yaml "$d"/meihui_*.dict.yaml "$d"/meihui_accent.yaml; do   # meihui_accent.yaml 已撤（i／r 改存設置）；dict：清掉舊檔名
    [ -e "$f" ] && [ ! -e "$DIST/$(basename "$f")" ] && rm -f -- "$f"
  done
done
python3 - "$ASSETS" <<'EOF'
import json, sys
from pathlib import Path
root = Path(sys.argv[1]); path = root / "checksums.json"
data = json.loads(path.read_text(encoding="utf-8"))
data["files"] = {k: v for k, v in data["files"].items()
                 if not ((k.startswith("shared/meihui_") and k.endswith(".yaml") or k.startswith("shared/lua/meihui_")) and not (root / k).is_file())}
data["files"].pop("shared/tongwenfeng.trime.yaml", None)
path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
EOF
for f in "${FILES[@]}"; do
  mkdir -p "$(dirname "$HERE/user/$f")" "$(dirname "$ASSETS/shared/$f")"
  cp "$DIST/$f" "$HERE/user/$f"
  cp "$DIST/$f" "$ASSETS/shared/$f"
done
cp "$DIST/trime.custom.yaml" "$HERE/user/trime.custom.yaml"
cp "$DIST/trime.custom.yaml" "$ASSETS/rime/trime.custom.yaml"
cp "$DIST/default.custom.yaml" "$HERE/user/default.custom.yaml"
cp "$DIST/default.custom.yaml" "$ASSETS/rime/default.custom.yaml"

echo "[2/5] 重算 checksums.json"
python3 - "$ASSETS" <<'EOF'
import hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1])
path = root / "checksums.json"
data = json.loads(path.read_text(encoding="utf-8"))
files = data["files"]
# 新加的檔（各腔調方案等）也要登記，Trime 只複製清單裏有的
for p in sorted(root.rglob("*")):
    if p.is_file() and p.name not in ("checksums.json", "meihui_app_version.txt", "kewen_pinyin.html"):
        files.setdefault(str(p.relative_to(root)), "")
for key in list(files):
    p = root / key
    if p.is_file():
        files[key] = hashlib.sha256(p.read_bytes()).hexdigest()
# 總碼只要內容變就會變，Trime 據此決定是否逐檔比對、覆蓋手機上的舊檔。
data["sha256"] = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
EOF

echo "[3/5] 重打手動套用包 meihui_hakka_trime_config.zip"
rm -f "$HERE/meihui_hakka_trime_config.zip"
(cd "$HERE/user" && zip -q -X "$HERE/meihui_hakka_trime_config.zip" \
  "${FILES[@]}" trime.custom.yaml default.custom.yaml)

echo "[4/5] 換入 APK 資產、對齊"
cp "$APK" "$WORK/unsigned.apk"
zip -q -d "$WORK/unsigned.apk" 'META-INF/MEIHUI.SF' 'META-INF/MEIHUI.RSA' 'META-INF/MANIFEST.MF' 2>/dev/null || true   # apktool 剛重打的包沒有舊簽名，刪不到不算錯
zip -q -d "$WORK/unsigned.apk" 'assets/shared/meihui_*.schema.yaml' 'assets/shared/meihui_*.dict.yaml' 'assets/shared/meihui_accent.yaml' 'assets/shared/lua/meihui_*.lua' >/dev/null 2>&1 || true
zip -q -d "$WORK/unsigned.apk" 'assets/shared/backgrounds/*' >/dev/null 2>&1 || true
# 只留本站主題：Trime 自帶的“标准”（tongwenfeng）不要（2026-12-20 用戶），checksums 裏也刪掉
zip -q -d "$WORK/unsigned.apk" 'assets/shared/tongwenfeng.trime.yaml' >/dev/null 2>&1 || true   # 背景圖曾錯放 shared（Trime 不在那找）   # 舊方案先刪，下面再放進當前這批
# App 版本號（設置頁“軟件更新”比網站 /shuru/app.json 用）：“版本名 打包時間”，如 0.5 20261220-1530；
# 版本名＝VERSION（給人看），比新舊只看打包時間。放 assets/ 根，不進 checksums（Trime 不複製它）
VER_NAME="$(tr -d '[:space:]' < "$HERE/VERSION")"
APK_VER_NAME="$("$BT/aapt2" dump badging "$APK" | sed -n "s/.*versionName='\([^']*\)'.*/\1/p")"
[ "$VER_NAME" = "$APK_VER_NAME" ] || { echo "APK 的 versionName 是 $APK_VER_NAME，VERSION 是 $VER_NAME：先跑 ./patch_engine.sh"; exit 1; }
echo "$VER_NAME ${BUILD_ID:-$(date +%Y%m%d-%H%M)}" > "$HERE/apk-assets/assets/meihui_app_version.txt"
(cd "$HERE/apk-assets" && zip -q -X "$WORK/unsigned.apk" assets/meihui_app_version.txt assets/kewen_pinyin.html assets/checksums.json assets/rime/trime.custom.yaml assets/rime/default.custom.yaml assets/shared/trime.yaml $(ls assets/rime/backgrounds/*.png) \
  $(for f in "${FILES[@]}"; do echo "assets/shared/$f"; done))
"$BT/zipalign" -f -p 4 "$WORK/unsigned.apk" "$WORK/aligned.apk"

echo "[5/5] 簽章、驗證"
"$BT/apksigner" sign --ks "$KS" --ks-key-alias meihui --ks-pass "pass:$KS_PASS" --key-pass "pass:$KS_PASS" \
  --v1-signing-enabled true --v2-signing-enabled true --v3-signing-enabled true \
  --out "$WORK/signed.apk" "$WORK/aligned.apk"
"$BT/apksigner" verify -v "$WORK/signed.apk" | grep -E "^Verified using v[123] "
"$BT/zipalign" -c -p 4 "$WORK/signed.apk"
cp "$APK" "$APK.bak"
mv "$WORK/signed.apk" "$APK"
rm -f "$APK.idsig"
for f in "${FILES[@]}"; do
  unzip -p "$APK" "assets/shared/$f" | cmp -s - "$DIST/$f" || { echo "APK 內 $f 與 dist 不符"; exit 1; }
done
echo "完成：${APK}（舊包留在 ${APK}.bak）"
