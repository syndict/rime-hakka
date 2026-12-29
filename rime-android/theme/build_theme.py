"""把仿 Gboard 主題拼成 Trime 默認主題 trime.yaml（純文字拼接，不經 YAML 庫，顏色 0x… 保持原樣）。

底本：SoknyArtemis/Trime_Theme_like_Gboard_Colemak（MIT，2026-10 版，Gboard 亮色／深色配色）。
它的 default 鍵盤是 Colemak，換回上游 RzdPai/Trime_Theme 的 QWERTY default。
輸出：../apk-assets/assets/shared/trime.yaml
"""
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
fork = (HERE / "like_gboard_colemak.trime.yaml").read_text(encoding="utf-8").splitlines(keepends=True)
up = (HERE / "upstream_rzdpai.trime.yaml").read_text(encoding="utf-8").splitlines(keepends=True)


def block(lines, start, end):
    k = next(n for n, l in enumerate(lines) if l.rstrip() == "preset_keyboards:")
    i = next(n for n in range(k, len(lines)) if lines[n].rstrip() == start)
    j = next(n for n in range(i + 1, len(lines)) if lines[n].rstrip() == end)
    return i, j


fi, fj = block(fork, "  default:", "  number:")
ui, uj = block(up, "  default:", "  number:")
qwerty = [l.replace("key_text_color: tb3", "key_text_color: tbs") for l in up[ui:uj]]  # 上游筆誤
assert any("click: q," in l for l in qwerty) and any("click: p," in l for l in qwerty)
out = fork[:fi] + qwerty + ["\n"] + fork[fj:]
text = "".join(out)
# 主題名只寫“客文輸入法”（2026-12-20 用戶：不寫仿 Gboard）
text = text.replace('name: "Gboard Like (Colemak)"', 'name: "客文輸入法"', 1)
# 功能鍵（?123、回車、返回）圓角：底本 round3＝50 膠囊；2026-12-28 用戶要同其他鍵一樣（round1＝8）
assert "  3: &round3 50 #" in text, "底本 round_corner 段變了"
text = text.replace("  3: &round3 50 #", "  3: &round3 8 #同其他鍵（原 50 膠囊）", 1)

# 默認配色＝薪典配色（淡雅版，同設計稿 2026-12-18）：白鍵、淺灰功能鍵、近黑字；紅只作點綴——
# 主按鈕（回車、設置頁“完成”等）淡紅底深紅字、不填實紅、不描邊；q r j x 鍵上的聲母小字、進度條用淺紅。
# 只換調色板錨點的值，保留 0xffRRGGBB 寫法（顏色變十進制會閃退，見 repack.sh）。
# 淺色用 12–21 號錨點，深色用 1–11 號；17 號回車兩套共用。
SYNDICT = {
    # 淺色
    # 全用網站 base.css 色票（2026-12-19 用戶）。網站白卡片靠 --glow 陰影才看得出，Trime 鍵畫不了陰影，
    # 白鍵放在 --page 底上看不見 → 字母鍵、設置卡片改 --track，功能鍵 --line，按下 --line-hover
    12: "FCFCFC",  # 鍵盤底、候選欄（--page）
    13: "0D0D0D",  # 鍵字、候選字（--ink）
    14: "F4F4F4",  # 字母鍵、設置卡片、空格（--track）
    16: "5D5D5D",  # 按下時鍵字（--sub）
    17: "4A4A4A",  # 回車鍵、編碼字（站上導出鍵深灰，主按鈕 #0d0d0d 的淡化）
    20: "ECECEC",  # 功能鍵、候選高亮（--line）
    21: "D6D6D6",  # 按鍵按下（--line-hover）
    # 深色
    1: "E6E6E6",   # 鍵字
    2: "2E2E2E",   # 字母鍵、按鍵提示氣泡
    3: "1B1B1B",   # 鍵盤底
    4: "3A3A3A",   # 功能鍵
    6: "D1D1D1",   # 編碼字（原為青色）
    9: "5D5D5D",   # 按下時鍵字
    10: "333333",  # 候選高亮
    11: "6A6A6A",  # 功能鍵按下
}
# 回車鍵：全部換 Material 圖標（仿 Gboard：默認 ↵ 圖標，發送、搜索、前往、完成各自的圖標）。
ENTER_ICONS = {"go": "arrow_right", "done": "check", "next": "arrow_right", "pre": "arrow_left",
               "search": "magnify", "send": "send_outline", "default": "keyboard_return"}
for k, icon in ENTER_ICONS.items():
    text, hit = re.subn(rf"(\n    {k}:\s+)\S+", rf"\g<1>ic@{icon}", text, count=1)
    assert hit == 1, f"找不到 enter_labels 的 {k}"

# 仿 Gboard 的頂欄、emoji 頁、符號頁（見 gboard_parts.py）：整段替換底本。
import gboard_parts as gp


def swap(text, start, end, new):
    assert text.count(start) == 1, start
    i = text.index(start)
    j = text.index(end, i + len(start))
    return text[:i] + new + text[j:]


yw = re.search(r"\n  yanwenzi:\n(?:    .*\n)*?(    keys: \[.*\])\n", text)
assert yw, "找不到底本顏文字列表"
text = swap(text, "# 候選欄工具條", "\nliquid_keyboard:\n", gp.tool_bar())
text = swap(text, "\nliquid_keyboard:\n", "\n#鍵盤佈局\n", "\n" + gp.liquid_keyboard(yw.group(1)))
text = swap(text, "  bqfh1:\n", "  kao_happy:\n", gp.symbol_pages())
text, hit = re.subn(r"(\n  comment_height: )\d+", rf"\g<1>{gp.COMMENT_HEIGHT}", text, count=1)
assert hit == 1
# 長按彈出面板的鍵寬（底本沒設＝0，面板會看不見）；8 個一排在 360dp 手機也放得下
text, hit = re.subn(r"(\n  popup_key_height: 40 [^\n]*)",
                    r"\1\n  popup_width: 42 #長按彈出面板每格寬（dp）"
                    r"\n  popup_bottom_margin: 56 #長按面板、按鍵預覽氣泡整體抬到鍵上方（底本 0 會蓋住按着的鍵）", text, count=1)
assert hit == 1
# 預覽氣泡和長按面板共用字號；40 在 42dp 寬的格裏太大，兩端的字會被裁掉
text, hit = re.subn(r"(\n  popup_text_size: )40", r"\g<1>26", text, count=1)
assert hit == 1
for k, v in gp.preset_keys().items():
    text, hit = re.subn(rf"\n  {re.escape(k)}: [^\n]*", lambda m: f"\n  {k}: {v}", text, count=1)
    if not hit:
        text = text.replace("\npreset_keys:\n", f"\npreset_keys:\n  {k}: {v}\n", 1)
# 數字九宮格底排“返回”“符”：底排文字鍵一律 15（不寫字號，返回吃長標籤 22、符吃鍵字 24）
NUM_BACK = "      - {click: Keyboard_default, key_back_color: num, key_text_color: ntb, round_corner: *round3, hilited_key_back_color: gnb"
i = text.index("\n  number:\n")
j = text.index(NUM_BACK, i)
assert j < text.index("\n  numberb:\n")
text = text[:j] + NUM_BACK.replace("{click: Keyboard_default,", '{click: Keyboard_default, key_text_size: "15",') + text[j + len(NUM_BACK):]
NUM_SYM = "      - {click: Keyboard_bqrw, width: 12,"
j = text.index(NUM_SYM, i)
assert j < text.index("\n  numberb:\n")
text = text[:j] + NUM_SYM.replace("width: 12,", 'width: 12, key_text_size: "15",') + text[j + len(NUM_SYM):]
for n, rgb in SYNDICT.items():
    text, hit = re.subn(rf"(&color{n} )0x[0-9A-Fa-f]{{8}}", rf"\g<1>0xff{rgb}", text, count=1)
    assert hit == 1, f"找不到調色板 color{n}"
# 底本沒有的錨點（22 起）：淺色方案的主按鈕、編碼字、小字、點綴紅
NEW_COLORS = {
    22: ("FAE6E1", "主按鈕底（淡紅）"),
    23: ("B23A2C", "主按鈕字（深紅）"),
    24: ("C44536", "編碼字（紅）"),
    25: ("6B6B6B", "鍵上小字（長按字、說明）"),
    26: ("E0907F", "點綴淺紅：q r j x 的聲母小字、進度條"),
}
anchor = re.search(r"\n  21: &color21 [^\n]*", text)
text = text[:anchor.end()] + "".join(f"\n  {n}: &color{n} 0xff{rgb} #{why}" for n, (rgb, why) in NEW_COLORS.items()) + text[anchor.end():]
# 鍵盤彈窗卡片的縮略圖（backgrounds/ 下的圖，repack.sh 放進 APK）
KB_THUMBS = ["kb_sep", "kb_mix", "kb_kj", "kb_t9"]   # kb_t9：make_kb_t9.py 生成


def scheme(text, name, changes, add):
    """改配色方案 name 裏的鍵（整行換值），再在方案末尾補新鍵。"""
    i = text.index(f"\n  {name}:\n")
    j = text.index("\n\n", i + 1)
    block = text[i:j]
    for k, v in changes.items():
        block, hit = re.subn(rf"(\n    {k}: )\S+", rf"\g<1>{v}", block, count=1)
        assert hit == 1, f"{name} 方案找不到 {k}"
    block += "".join(f"\n    {k}: {v}" for k, v in add.items())
    return text[:i] + block + text[j:]


# label_symbol 用 hilited_key_symbol_color、hint 用 key_symbol_color（patch_engine.sh [2c]），兩個默認都是灰
thumbs = {k: f"{k}.png" for k in KB_THUMBS}
text = scheme(text, "default", {"benter": "*color22", "tenter": "*color23", "text_color": "*color24",
                                "key_symbol_color": "*color25", "hilited_key_symbol_color": "*color25", "tkg": "*color16",
                                "hilited_text_color": "*color24",
                                "hilited_key_back_color": "*color21"},   # 字母鍵按下：--line-hover（底已是最淺的 --page）
              {"hkhint": "*color26 #q r j x 鍵上的客家話聲母小字", **thumbs})
text = scheme(text, "dark", {"hilited_key_symbol_color": "*color1"}, {"hkhint": "*color26", **thumbs})
# 頂欄簡繁、拼音方案兩鈕（2026-12-27 用戶）。簡繁切本站方案的 simplification（底本 Henkan 切的是霧凇的 traditionalization，對不上）
HENKAN = next(l for l in text.split("\n") if l.startswith("  Henkan: {toggle: traditionalization,"))
assert text.count(HENKAN) == 1
text = text.replace(HENKAN, HENKAN + "\n"
                    "  Kewen_simp: {toggle: simplification, send: SWITCH_CHARSET, states: [ 繁, 简 ]} #頂欄簡繁鈕\n"
                    '  Kewen_pinyin: {label: 拼音方案, send: function, command: run, option: "com.syndict.kewen/com.syndict.kewen.PinyinTable"} #頂欄拼音方案鈕：App 內梅惠參考音表（engine/PinyinTable.java）', 1)
head = ("# 客文輸入法默認主題。由 rime-android/theme/build_theme.py 生成，別手改。\n"
        "# 底本 SoknyArtemis/Trime_Theme_like_Gboard_Colemak 與 RzdPai/Trime_Theme（MIT，見 LICENSE-gboard-theme.txt）。\n")
dest = HERE.parent / "apk-assets" / "assets" / "shared" / "trime.yaml"
dest.parent.mkdir(parents=True, exist_ok=True)
dest.write_text(head + text, encoding="utf-8")
# 背景圖 Trime 只在用戶目錄（files/rime）的 backgrounds/ 找，不看 shared，所以放 assets/rime/
bg = dest.parent.parent / "rime" / "backgrounds"
bg.mkdir(exist_ok=True)
for k in KB_THUMBS + ["chev_left", "chev_right"]:   # 後兩個：頂欄光標鍵的箭頭（make_chevrons.py）
    (bg / f"{k}.png").write_bytes((HERE / "backgrounds" / f"{k}.png").read_bytes())
print("寫出", dest, len(text.splitlines()), "行")
