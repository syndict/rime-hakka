#!/usr/bin/env bash
# 改 Trime 引擎本身（apktool 解包→改→重打），之後要再跑 ./repack.sh 換資產並簽名。可重複跑。
# 改動：
#   1. 長按彈出面板每排最多 5 個 → 8 個（PopupKeyboardUi 的常數 5.0f），句號長按才排得出 Gboard 那樣的 2×8。
#   2. 系統“選擇輸入法”框：主標題取 subtype 標籤、副標題取輸入法服務名。
#      原本主標題“Rime引擎”、副標題“客文輸入法”，方向反了 → 主標題“客文輸入法”（取各語言的 app_name_release，簡體系統顯示“客文输入法”）、副標題“Rime引擎”。
#      副作用：系統設定的鍵盤列表裏，本輸入法的名字也顯示“Rime引擎”（App 名稱、桌面圖標名不變）。
#   4. 換包名 com.syndict.kewen（見 [3b]），不和別人的同文衝突。
#   3. emoji 面板每格原本固定 single_width 寬，顏文字被縮得很小 → 改成最小 single_width、按內容加寬。
#   5. 鍵上方小字、底部小字分開配色（見 [2c]），26 鍵“ng 4”才能 ng 淡紅、4 灰。
#   6. engine/Kewen.java（見 [2d]）：主字 \n 換行、分段淡色，小字按腔調藏 zh ch sh，emoji 膚色隱藏分頁、26 鍵滑行輸入。
#      編成 dex 另放一個 classesN.dex，引擎原有代碼只加幾處 invoke-static。
#   7. engine/DictUpdate.java（見 [3c]）：設置頁“詞表”卡打開的對話框，從網站 /shuru/dict/ 下載新詞表、重新部署，
#      不用重裝 App。為此 manifest 加 INTERNET 權限（更新詞表點了才連；詞頻採集勾了才傳）。
#   8. engine/WordFreq.java：設置頁“詞頻採集”（默認關，見 [2d]）；頂欄 ToolButton 圓角寫負數時只圓半邊（Kewen.toolCorners）、PNG 前景照樣著色。
#  10. engine/PinyinTable.java：頂欄“拼”打開的梅惠參考音表（WebView 開 assets/kewen_pinyin.html，不連網）。
#  11. engine/Weather.java：設置頁“天氣”勾了，頂欄“拼”改成天氣、溫度、溼度輪流（Open-Meteo，手機大致位置）；manifest 加 ACCESS_COARSE_LOCATION。
#   9. engine/AppUpdate.java：設置頁“軟件更新”，比網站 /shuru/app.json，下載新 APK 用 PackageInstaller 覆蓋安裝；
#      manifest 加 REQUEST_INSTALL_PACKAGES 權限（Android 8 起還要用戶在系統裏允許“安裝未知應用”）。
#  10. 版本號（見 [3d]）：versionName＝rime-android/VERSION（2026-12-20 用戶定 0.5，說 1.0 才到 1.0），
#      versionCode＝跑本腳本的日期（只能升不能降，同號可覆蓋安裝）。改了 VERSION 要重跑本腳本，repack.sh 會查。
# 用法：./patch_engine.sh && ./repack.sh
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
APK="$HERE/meihui_hakka_trime.apk"
NEW_PKG=com.syndict.kewen
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "[1/4] 解包"
apktool d -q -f -o "$WORK/src" "$APK"
S="$WORK/src"

echo "[2/4] 長按面板每排 8 個"
SMALI="$(grep -rl '^\.class .*Lcom/osfans/trime/ime/popup/PopupKeyboardUi;' "$S"/smali*/com/osfans/trime/ime/popup/)"
python3 - "$SMALI" <<'EOF'
import sys, re
from pathlib import Path
p = Path(sys.argv[1]); s = p.read_text()
five = re.findall(r"const/high16 p2, 0x40a00000    # 5\.0f", s)
eight = re.findall(r"const/high16 p2, 0x41000000    # 8\.0f", s)
if eight and not five:
    print("  已是 8，跳過"); sys.exit()
assert len(five) == 1, f"找到 {len(five)} 處 5.0f，引擎版本變了？先看 PopupKeyboardUi 再改"
p.write_text(s.replace(five[0], "const/high16 p2, 0x41000000    # 8.0f"))
print("  5.0f → 8.0f")
EOF

echo "[2b/4] emoji 面板格寬：最小 single_width，內容長就自動加寬（顏文字才不會縮成一團）"
SMALI="$(grep -rl '^\.class .*Lcom/osfans/trime/ime/symbol/LiquidAdapter;' "$S"/smali*/com/osfans/trime/ime/symbol/)"
python3 - "$SMALI" <<'EOF'
import sys, re
from pathlib import Path
p = Path(sys.argv[1]); s = p.read_text()
if "setMinWidth(I)V" in s:
    print("  已改過，跳過"); sys.exit()
pat = re.compile(r"(    float-to-int p1, v0\n)((?:\s*\.line \d+\n)*)(    iput p1, v1, Landroid/view/ViewGroup\$LayoutParams;->width:I\n)")
assert len(pat.findall(s)) == 1, "LiquidAdapter 結構變了，先看 onCreateViewHolder 再改"
s = pat.sub(r"\1\n    invoke-virtual {v2, p1}, Landroid/widget/TextView;->setMinWidth(I)V\n\n    const/4 p1, -0x2\n\2\3", s)
p.write_text(s)
print("  width＝WRAP_CONTENT，minWidth＝single_width")
EOF

echo "[2c/4] 鍵上兩處小字分開配色：上方小字（label_symbol）用 hilited_key_symbol_color，底部小字（hint）用 key_symbol_color"
# 原本兩處同一個色（鍵按下時才換 hilited_*），26 鍵 q r j x 要“ng 4”：ng 淡紅、4 照常灰，只能拆開。
# 改法：KeyView.drawSymbol 普通外觀那段原本按 isPressed 選色，改成按“畫的是上方小字還是 hint”（參數 p3）選色。
# 代價：普通鍵按下時小字不再換色（主題兩個色本來就設成一樣）。
SMALI="$(grep -rl '^\.class .*Lcom/osfans/trime/ime/keyboard/KeyView;' "$S"/smali*/com/osfans/trime/ime/keyboard/)"
python3 - "$SMALI" <<'EOF'
import sys, re
from pathlib import Path
p = Path(sys.argv[1]); s = p.read_text()
i = s.index(".method public final drawSymbol(")
j = s.index(".end method", i)
body = s[i:j]
pat = re.compile(r"(invoke-virtual \{v4\}, Lcom/osfans/trime/ime/keyboard/Key;->getAppearanceType\(\)I\n(?:.*\n){0,40}?\s*if-eq v5, v8, :cond_3\n(?:\s*\.line \d+\n|\s*\n)*\s*)if-eq([zn]) (v6|p3), :cond_2\n")
m = pat.search(body)
assert m, "drawSymbol 結構變了，先看 KeyView.smali 再改"
if m.group(3) == "p3":
    print("  已改過，跳過"); sys.exit()
assert m.group(2) == "z"
body = body[:m.start()] + m.group(1) + "if-eqz p3, :cond_2\n" + body[m.end():]
p.write_text(s[:i] + body + s[j:])
print("  isPressed → 上方小字／hint")
EOF

echo "[2d/4] engine/*.java：Kewen（主字換行、emoji 膚色分頁、滑行輸入）、DictUpdate（更新詞表）"
BT="${ANDROID_HOME:-/opt/homebrew/share/android-commandlinetools}/build-tools/35.0.0"
AJAR="${ANDROID_HOME:-/opt/homebrew/share/android-commandlinetools}/platforms/android-35/android.jar"
mkdir -p "$WORK/kcls" "$WORK/kdex"
javac -nowarn -source 8 -target 8 -cp "$AJAR" -d "$WORK/kcls" "$HERE"/engine/*.java 2>&1 | grep -iv "warning\|bootstrap\|^注" || true
[ -f "$WORK/kcls/com/syndict/kewen/Kewen.class" ] && [ -f "$WORK/kcls/com/syndict/kewen/DictUpdate.class" ] && [ -f "$WORK/kcls/com/syndict/kewen/WordFreq.class" ] && [ -f "$WORK/kcls/com/syndict/kewen/AppUpdate.class" ] && [ -f "$WORK/kcls/com/syndict/kewen/PinyinTable.class" ] && [ -f "$WORK/kcls/com/syndict/kewen/Weather.class" ] || { echo "engine/*.java 編譯失敗"; exit 1; }
"$BT/d8" --min-api 21 --lib "$AJAR" --output "$WORK/kdex" $(find "$WORK/kcls" -name '*.class')
# 上次放進去的舊版（apktool 解成 smali_classesN/com/syndict）先清掉，打包後再放新 dex
for d in "$S"/smali_classes*; do
  [ -d "$d/com/syndict" ] || continue
  rm -rf "$d/com/syndict"
  [ -n "$(find "$d" -name '*.smali' -print -quit)" ] || rm -rf "$d"
done
python3 - "$S" <<'EOF'
import sys
from pathlib import Path
root = Path(sys.argv[1])
def cls(name):
    hits = [f for f in root.glob("smali*/" + name + ".smali")]
    assert len(hits) == 1, f"找不到 {name}"
    return hits[0]
K = "Lcom/syndict/kewen/Kewen;"

# 主字：KeyView.onDraw 畫 label 那一下 drawText 換成 Kewen.drawLabel（支持 \n）
f = cls("com/osfans/trime/ime/keyboard/KeyView"); s = f.read_text()
old = "invoke-virtual {v1, v2, v6, v4, v3}, Landroid/graphics/Canvas;->drawText(Ljava/lang/String;FFLandroid/graphics/Paint;)V"
if K in s:
    print("  KeyView 已改過，跳過")
else:
    assert s.count(old) == 1, "KeyView 畫主字那處變了"
    s = s.replace(old, f"invoke-static {{v1, v2, v6, v4, v3}}, {K}->drawLabel(Landroid/graphics/Canvas;Ljava/lang/String;FFLandroid/graphics/Paint;)V")
    f.write_text(s); print("  KeyView 主字換行")

# 小字：drawSymbol 逐行畫那一下換成 Kewen.drawSymbol（腔調沒有翹舌音時不畫 j q x 上的 zh ch sh）
s = f.read_text()
old = "invoke-virtual {p1, v9, v5, v8, v3}, Landroid/graphics/Canvas;->drawText(Ljava/lang/String;FFLandroid/graphics/Paint;)V"
if f"{K}->drawSymbol(" in s:
    print("  KeyView 小字已改過，跳過")
else:
    assert s.count(old) == 1, "KeyView 畫小字那處變了"
    s = s.replace(old, f"invoke-static {{p1, v9, v5, v8, v3}}, {K}->drawSymbol(Landroid/graphics/Canvas;Ljava/lang/String;FFLandroid/graphics/Paint;)V")
    f.write_text(s); print("  KeyView 小字按腔調藏 zh ch sh")

# emoji 頁籤：頁籤欄不列隱藏分頁；切頁時按記住的膚色轉頁、頁籤亮對應的普通頁
f = cls("com/osfans/trime/ime/symbol/LiquidWindow"); s = f.read_text()
if K in s:
    print("  LiquidWindow 已改過，跳過")
else:
    a = s.index(".method public final onCreateView()Landroid/view/View;")
    sub = "invoke-virtual {v3, v2}, Lcom/osfans/trime/ime/symbol/LiquidTabsUi$adapter$2$1;->submitList(Ljava/util/List;)V"
    b = s.index(sub, a)
    s = s[:b] + f"invoke-static {{v2}}, {K}->visibleTabs(Ljava/util/List;)Ljava/util/List;\n\n    move-result-object v2\n\n    " + s[b:]
    a = s.index(".method public final setDataByIndex(I)V")
    e = s.index(".end method", a)
    m = s[a:e]
    # v7 拿來放“頁籤亮哪一格”：原代碼在頁籤那段（:goto_0 之前）沒用 v7，後面才當臨時寄存器先寫後讀
    assert ".locals 8" in m and " v7" not in m[:m.index(":goto_0")], "setDataByIndex 寄存器變了"
    first = "invoke-virtual {v0}, Lcom/osfans/trime/data/theme/model/LiquidKeyboard;->getTagList()Ljava/util/ArrayList;"
    i = m.index("move-result-object v0", m.index(first)) + len("move-result-object v0")
    m = m[:i] + (f"\n\n    invoke-static {{v0, p1}}, {K}->redirectTab(Ljava/util/List;I)I\n\n    move-result p1\n\n"
                 f"    invoke-static {{v0, p1}}, {K}->displayTab(Ljava/util/List;I)I\n\n    move-result v7") + m[i:]
    reps = [("if-ne p1, v4, :cond_0", "if-ne v7, v4, :cond_0"),
            ("iput p1, v3, Lcom/osfans/trime/ime/symbol/LiquidTabsUi$adapter$2$1;->selected:I",
             "iput v7, v3, Lcom/osfans/trime/ime/symbol/LiquidTabsUi$adapter$2$1;->selected:I"),
            ("invoke-virtual {v5, p1, v6, v2}, Landroidx/recyclerview/widget/RecyclerView$AdapterDataObservable;->notifyItemRangeChanged",
             "invoke-virtual {v5, v7, v6, v2}, Landroidx/recyclerview/widget/RecyclerView$AdapterDataObservable;->notifyItemRangeChanged"),
            ("invoke-direct {v4, v1, p1, v5}, Lcom/osfans/trime/ime/symbol/LiquidTabsUi$$ExternalSyntheticLambda0;-><init>",
             "invoke-direct {v4, v1, v7, v5}, Lcom/osfans/trime/ime/symbol/LiquidTabsUi$$ExternalSyntheticLambda0;-><init>")]
    for o, n in reps:
        assert m.count(o) == 1, f"setDataByIndex 變了：{o}"
        m = m.replace(o, n)
    s = s[:a] + m + s[e:]
    # emoji 格子：系統字體畫不出的不列（兩處 submitList：最近用過、各分頁）
    sub = "invoke-virtual {p1, v0}, Lcom/chad/library/adapter4/BaseQuickAdapter;->submitList(Ljava/util/List;)V"
    assert s.count(sub) == 2, "LiquidWindow 的 emoji submitList 變了"
    s = s.replace(sub, f"invoke-static {{v0}}, {K}->dropMissingGlyphs(Ljava/util/List;)Ljava/util/List;\n\n    move-result-object v0\n\n    " + sub)
    f.write_text(s); print("  LiquidWindow 膚色分頁、去掉畫不出的 emoji")

# 滑行：KeyboardView 先過 Kewen.onTouch；畫完鍵再畫軌跡
f = cls("com/osfans/trime/ime/keyboard/KeyboardView"); s = f.read_text()
if K in s:
    print("  KeyboardView 已改過，跳過")
else:
    assert "dispatchTouchEvent" not in s and "dispatchDraw" not in s, "KeyboardView 已有 dispatchTouchEvent／dispatchDraw"
    s += f"""
.method public dispatchTouchEvent(Landroid/view/MotionEvent;)Z
    .locals 1

    invoke-static {{p0, p1}}, {K}->onTouch(Landroid/view/ViewGroup;Landroid/view/MotionEvent;)Z

    move-result v0

    if-eqz v0, :cond_kewen

    const/4 v0, 0x1

    return v0

    :cond_kewen
    invoke-super {{p0, p1}}, Landroid/widget/FrameLayout;->dispatchTouchEvent(Landroid/view/MotionEvent;)Z

    move-result v0

    return v0
.end method

.method protected dispatchDraw(Landroid/graphics/Canvas;)V
    .locals 0

    invoke-super {{p0, p1}}, Landroid/widget/FrameLayout;->dispatchDraw(Landroid/graphics/Canvas;)V

    invoke-static {{p0, p1}}, {K}->drawTrail(Landroid/view/ViewGroup;Landroid/graphics/Canvas;)V

    return-void
.end method
"""
    f.write_text(s); print("  KeyboardView 滑行")

# 頂欄：圓角寫負數時只圓半邊（光標左右兩鈕拼成一個膠囊）
f = cls("com/osfans/trime/ime/bar/ui/ToolButton"); s = f.read_text()
if K in s:
    print("  ToolButton 已改過，跳過")
else:
    old = "invoke-virtual {v1, p2}, Landroid/graphics/drawable/GradientDrawable;->setCornerRadius(F)V"
    assert s.count(old) == 1, "ToolButton 設圓角那處變了"
    s = s.replace(old, old + f"\n\n    invoke-static {{v1, p2}}, {K}->toolCorners(Landroid/graphics/drawable/GradientDrawable;F)V")
    # 圖片前景（光標鍵的細箭頭 PNG）原本不着色，改成和圖標字一樣按 candidate_text_color 着色，深色主題才看得見
    import re
    pat = re.compile(r"(invoke-virtual \{v7, v1\}, Landroid/widget/ImageView;->setImageDrawable\(Landroid/graphics/drawable/Drawable;\)V\n(?:\s*\.line \d+\n|\n)*)    if-nez v2, :cond_3\n")
    assert len(pat.findall(s)) == 1, "ToolButton.updateContent 著色那處變了"
    s = pat.sub(r"\1", s)
    f.write_text(s); print("  ToolButton 半邊圓角、圖片前景著色")

# 詞頻採集：Rime 上屏（CommitProto.getText → commitText）先交給 WordFreq.onCommit；剪貼板、符號頁上屏不走這裏
W = "Lcom/syndict/kewen/WordFreq;"
f = cls("androidx/paging/ChannelFlowCollector"); s = f.read_text()
if W in s:
    print("  Rime 上屏已改過，跳過")
else:
    import re
    pat = re.compile(r"(invoke-virtual \{p1\}, Lcom/osfans/trime/core/CommitProto;->getText\(\)Ljava/lang/String;\n(?:\s*\.line \d+\n)*\s*move-result-object p1\n(?:\s*\.line \d+\n)*)"
                     r"(    invoke-virtual \{v6, p1\}, Lcom/osfans/trime/ime/core/TrimeInputMethodService;->commitText\(Ljava/lang/String;\)V)")
    assert len(pat.findall(s)) == 1, "Rime 上屏那處（ChannelFlowCollector）變了"
    s = pat.sub(lambda m: m.group(1) + f"    invoke-static {{v6, p1}}, {W}->onCommit(Landroid/inputmethodservice/InputMethodService;Ljava/lang/String;)V\n\n" + m.group(2), s)
    f.write_text(s); print("  Rime 上屏 → WordFreq.onCommit")

# 黑屏保險：覆蓋安裝後第一次彈鍵盤時主題還沒載入，onCreateInputView 跳過不建鍵盤，之後也沒補建，
# 整個鍵盤窗口空着、蓋住應用（切別的輸入法再切回來才好）。onStartInputView 開頭交給 Kewen.ensureInputView：
# 沒有鍵盤就等主題好了補建（2026-12-21 模擬器重現：dump 出的視圖樹裏沒有 InputView）
f = cls("com/osfans/trime/ime/core/TrimeInputMethodService"); s = f.read_text()
if f"{K}->ensureInputView(" in s:
    print("  onStartInputView 已改過，跳過")
else:
    head = ".method public final onStartInputView(Landroid/view/inputmethod/EditorInfo;Z)V\n    .locals 6\n"
    assert s.count(head) == 1, "onStartInputView 開頭變了"
    s = s.replace(head, head + f"\n    invoke-static {{p0}}, {K}->ensureInputView(Landroid/inputmethodservice/InputMethodService;)V\n")
    f.write_text(s); print("  onStartInputView → Kewen.ensureInputView（補建鍵盤）")
EOF

echo "[3/4] 選擇輸入法框的主、副標題"
python3 - "$S" <<'EOF'
import sys, re
from pathlib import Path
root = Path(sys.argv[1])
for d in sorted(root.glob("res/values*/")):
    f = d / "strings.xml"
    if not f.exists() or "trime_app_slogan" not in f.read_text():
        continue
    s = f.read_text()
    m = re.search(r'<string name="app_name_release">(.*?)</string>', s)
    title = m.group(1) if m else "客文輸入法"
    s = re.sub(r'\n    <string name="ime_picker_title">.*?</string>', "", s)
    s = s.replace("</resources>", f'    <string name="ime_picker_title">{title}</string>\n</resources>')
    f.write_text(s)
# res/xml-v30/method.xml 才是 Android 11 起實際讀的那份，兩份都要改
ms = sorted(root.glob("res/xml*/method.xml")); assert ms
for m in ms:
    s = re.sub(r'(<subtype android:label=")@string/[a-z_]+(")', r"\1@string/ime_picker_title\2", m.read_text())
    assert "@string/ime_picker_title" in s, m; m.write_text(s)
man = root / "AndroidManifest.xml"; s = man.read_text()
s, n = re.subn(r'(<service [^>]*?android:label=")@string/[a-z_]+("[^>]*?TrimeInputMethodService)',
               r"\1@string/trime_app_slogan\2", s)
assert n == 1, "找不到輸入法服務"; man.write_text(s)
print("  subtype→ime_picker_title，服務名→trime_app_slogan")
EOF

echo "[3b/4] 包名 com.osfans.trime → ${NEW_PKG}"
# 手機上已有別人發佈的同文（Trime，同包名、不同簽名）就裝不上（報簽名不一致／應用未安裝）。
# 換成本站自己的包名，和任何版本的同文並存。代價：裝過本站舊版的人要當新應用裝一次（舊的可卸）。
# 類名不動（smali 仍是 com/osfans/trime/…），只換應用 ID、provider authority、自定權限和兩處寫死的字串。
python3 - "$S" "$NEW_PKG" <<'EOF'
import sys, re
from pathlib import Path
root, new = Path(sys.argv[1]), sys.argv[2]
old = "com.osfans.trime"
man = root / "AndroidManifest.xml"; s = man.read_text()
s = s.replace(f'package="{old}"', f'package="{new}"')
for suf in ("fileprovider", "androidx-startup", "provider"):
    s = s.replace(f'android:authorities="{old}.{suf}"', f'android:authorities="{new}.{suf}"')
s = s.replace(f"{old}.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION", f"{new}.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION")
assert f'package="{new}"' in s and f'authorities="{old}.' not in s, "manifest 結構變了"
man.write_text(s)
# 代碼裏寫死的：設定頁“瀏覽資料夾”用的 provider authority；設置嚮導判斷“本輸入法已啟用”比的包名
hits = 0
for f in root.glob("smali*/**/*.smali"):
    t = f.read_text()
    u = t.replace(f'const-string v0, "{old}.provider"', f'const-string v0, "{new}.provider"')
    if f.name == "SetupPage.smali":
        u = re.sub(rf'(const-string v\d+, )"{re.escape(old)}"$', rf'\1"{new}"', u, flags=re.M)
    if u != t:
        hits += 1; f.write_text(u)
left = [str(f) for f in root.glob("smali*/**/*.smali")
        if re.search(rf'const-string [vp]\d+, "{re.escape(old)}(\.provider)?"$', f.read_text(), re.M)]
assert not left, f"還有寫死的舊包名：{left}"
print(f"  manifest＋{hits} 個 smali 檔")
EOF

echo "[3c/4] 更新詞表：INTERNET 權限、DictUpdate 對話框"
python3 - "$S" <<'EOF'
import sys
from pathlib import Path
man = Path(sys.argv[1]) / "AndroidManifest.xml"; s = man.read_text()
perm = '<uses-permission android:name="android.permission.INTERNET"/>'
if perm not in s:
    anchor = '<uses-permission android:name="android.permission.ACCESS_NETWORK_STATE"/>'
    assert anchor in s, "manifest 權限段變了"
    s = s.replace(anchor, perm + "\n    " + anchor)
act = ('<activity android:excludeFromRecents="true" android:exported="false" android:launchMode="singleTask" '
       'android:name="com.syndict.kewen.DictUpdate" android:taskAffinity="" '
       'android:theme="@android:style/Theme.Translucent.NoTitleBar"/>')
if "com.syndict.kewen.DictUpdate" not in s:
    anchor = '<activity android:exported="false" android:name="com.osfans.trime.ui.setup.SetupActivity"/>'
    assert anchor in s, "manifest activity 段變了"
    s = s.replace(anchor, anchor + "\n        " + act)
wf = act.replace("com.syndict.kewen.DictUpdate", "com.syndict.kewen.WordFreq")
if "com.syndict.kewen.WordFreq" not in s:
    anchor = '<activity android:exported="false" android:name="com.osfans.trime.ui.setup.SetupActivity"/>'
    assert anchor in s, "manifest activity 段變了"
    s = s.replace(anchor, anchor + "\n        " + wf)
au = act.replace("com.syndict.kewen.DictUpdate", "com.syndict.kewen.AppUpdate")
if "com.syndict.kewen.AppUpdate" not in s:
    anchor = '<activity android:exported="false" android:name="com.osfans.trime.ui.setup.SetupActivity"/>'
    assert anchor in s, "manifest activity 段變了"
    s = s.replace(anchor, anchor + "\n        " + au)
pt = act.replace("com.syndict.kewen.DictUpdate", "com.syndict.kewen.PinyinTable")
if "com.syndict.kewen.PinyinTable" not in s:
    anchor = '<activity android:exported="false" android:name="com.osfans.trime.ui.setup.SetupActivity"/>'
    assert anchor in s, "manifest activity 段變了"
    s = s.replace(anchor, anchor + "\n        " + pt)
wa = act.replace("com.syndict.kewen.DictUpdate", "com.syndict.kewen.Weather")
if "com.syndict.kewen.Weather" not in s:
    anchor = '<activity android:exported="false" android:name="com.osfans.trime.ui.setup.SetupActivity"/>'
    assert anchor in s, "manifest activity 段變了"
    s = s.replace(anchor, anchor + "\n        " + wa)
loc = '<uses-permission android:name="android.permission.ACCESS_COARSE_LOCATION"/>'   # 頂欄天氣（勾了才問）
if loc not in s:
    s = s.replace(perm, perm + "\n    " + loc)
inst = '<uses-permission android:name="android.permission.REQUEST_INSTALL_PACKAGES"/>'
if inst not in s:
    s = s.replace(perm, perm + "\n    " + inst)
man.write_text(s)
print("  INTERNET、ACCESS_COARSE_LOCATION、REQUEST_INSTALL_PACKAGES＋com.syndict.kewen.DictUpdate、WordFreq、AppUpdate、PinyinTable、Weather")
EOF

echo "[3d/4] 版本號：versionName $(cat "$HERE/VERSION")、versionCode $(date +%Y%m%d)"
python3 - "$S/apktool.yml" "$(tr -d '[:space:]' < "$HERE/VERSION")" "$(date +%Y%m%d)" <<'EOF'
import re, sys
from pathlib import Path
p, name, code = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
s = p.read_text()
assert re.search(r"(?m)^  versionName: ", s) and re.search(r"(?m)^  versionCode: ", s), "apktool.yml 沒有 versionInfo"
s = re.sub(r"(?m)^  versionName: .*$", f"  versionName: '{name}'", s)
s = re.sub(r"(?m)^  versionCode: .*$", f"  versionCode: {code}", s)
p.write_text(s)
EOF

echo "[4/4] 重打（未簽名，repack.sh 會簽）"
apktool b -q -o "$WORK/out.apk" "$S"
N=$(( $(unzip -Z1 "$WORK/out.apk" | grep -c '^classes[0-9]*\.dex$') + 1 ))
cp "$WORK/kdex/classes.dex" "$WORK/classes$N.dex"
(cd "$WORK" && zip -q out.apk "classes$N.dex")
echo "  Kewen → classes$N.dex"
cp "$APK" "$APK.bak-engine"
cp "$WORK/out.apk" "$APK"
echo "完成：${APK}（舊包 ${APK}.bak-engine）。接着跑 ./repack.sh"
