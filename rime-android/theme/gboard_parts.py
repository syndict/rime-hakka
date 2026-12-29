"""仿 Gboard 的頂欄、符號頁、emoji 頁（參照 Gboard 截圖）。

build_theme.py 用這裏的函數整段替換底本主題的 tool_bar、liquid_keyboard 和 bqfh1–3 符號頁。
純文字生成，不經 YAML 庫（顏色 0x… 變十進制會閃退，見 repack.sh）。
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

# ── 頂欄 ────────────────────────────────────────────────────────────
# 欄高＝style.candidate_view_height＋comment_height（Trime 3.3.13 InputBarDelegate）。
# 圖 1 的 Gboard 頂欄約為一排鍵行距的 0.89；本鍵盤行距約 61dp → 54dp。
# 候選塊高度仍是 candidate_view_height 28，只把 comment_height 從 14 加到 26
# （comment_position: right 時 comment_height 不參與候選條目佈局，只抬高整欄）。
BAR_HEIGHT = 54
COMMENT_HEIGHT = BAR_HEIGHT - 28
# 左端主按鈕、右端按鈕定寬；中間各鈕寬寫 -1（MATCH_PARENT），
# Flexbox 不換行時按 flex_shrink 1 平均收縮，等於平分中間的寬度。
# 2026-12-27 加簡繁、拼音方案兩鈕後共 8 鈕：兩端 68→50、圖標留白 15→12（留白是四邊同值，
# 360dp 窄屏中間每格只剩 (360-100)/6≈43dp，留白 15 圖標會縮到 13dp）。411dp 寬時中間每格約 52dp。
EDGE_WIDTH = 50
ICON_PAD = 12


def tool_bar():
    h = BAR_HEIGHT
    return f"""# 候選欄工具條（無編碼時顯示；仿 Gboard）：
# 由左到右＝設置、簡繁、emoji、光標左右移動（兩格寬的一個膠囊，按住連續移動，在正中）、剪貼板、拼音方案、收起鍵盤，均勻鋪滿。
# Trime 3.3.13：primary_button 固定在最左；buttons 第 1 個固定在最右，其餘從右向左排。
# 原本的全半角、編輯鍵盤按鈕撤掉；簡繁 2026-12-27 用戶要回來（切方案 simplification，default.yaml save_options 記住）。
# 拼音方案鈕打開網站 /bpmf（通用客拼方案表，可查），要聯網。⚙ 點開設置頁（腔調、客家話鍵盤、App 設置），長按直接開 App 設置。
tool_bar:
  button_spacing: 0 # 間距為 0，靠各鈕平分寬度做出等距
  button_font: iconfont.ttf
  back_style: "ic@arrow-left"
  primary_button:
    size: [{EDGE_WIDTH}, {h}]
    background: &bar_bg
      type: circle
      normal: 0x00
      highlight: hilited_candidate_button_color
      vertical_inset: 7
      horizontal_inset: 7
    foreground:
      style: "ic@cog_outline"
      normal: candidate_text_color
      padding: {ICON_PAD}
    action: Keyboard_settings # 點＝設置頁 meihui_settings（⚙ 是整個輸入法的設置選單，腔調只是其中一項）
    long_press_action: Settings # 長按＝輸入法 App 設置
  hide_button: &hide_button
    size: [{EDGE_WIDTH}, {h}]
    background: *bar_bg
    foreground:
      style: "ic@keyboard_close"
      normal: candidate_text_color
      padding: {ICON_PAD}
    action: Hide
  emoji_button: &emoji_button
    size: [-1, {h}]
    background: *bar_bg
    foreground:
      style: "ic@emoticon_outline"
      normal: candidate_text_color
      padding: {ICON_PAD}
    action: liquid_keyboard_emoji
  clipboard_button: &clipboard_button
    size: [-1, {h}]
    background: *bar_bg
    foreground:
      style: "ic@clipboard_text_outline"
      normal: candidate_text_color
      padding: {ICON_PAD - 2} # 這個圖標字面比 ⚙ ☺ 小，留白少一點才一樣大
    action: liquid_keyboard_clipboard # option 必須用英文值 clipboard
  # 光標模塊：一整個膠囊（2026-12-20 用戶：不要分成兩塊）。左右仍是兩個鈕（Left／Right 是 repeatable，按住連續移動），
  # 中間不留縫；corner_radius 負數＝只圓外側半邊（引擎補丁 Kewen.toolCorners：−20 圓左邊、−1020 圓右邊）。
  # 箭頭用自己畫的細線 PNG（theme/make_chevrons.py；MDI chevron 太粗），引擎補丁讓 PNG 也按 candidate_text_color 着色。
  cursor_left_button: &cursor_left_button
    size: [-1, {h}]
    background:
      type: rectangle
      corner_radius: -20
      normal: bgn
      highlight: hilited_off_key_back_color
      vertical_inset: 9
      horizontal_inset: 0
    foreground:
      style: "chev_left.png"
      normal: candidate_text_color
      padding: 10
    action: Left
  cursor_right_button: &cursor_right_button
    size: [-1, {h}]
    background:
      type: rectangle
      corner_radius: -1020
      normal: bgn
      highlight: hilited_off_key_back_color
      vertical_inset: 9
      horizontal_inset: 0
    foreground:
      style: "chev_right.png"
      normal: candidate_text_color
      padding: 10
    action: Right
  # 簡繁：鍵面顯示現在的字（繁＝出繁體、简＝出簡體），點一下切換
  simp_button: &simp_button
    size: [-1, {h}]
    background: *bar_bg
    foreground:
      option_styles: ["繁", "简"]
      font_size: 18
      normal: candidate_text_color
      padding: 6
    action: Kewen_simp
  # 拼音方案：打開網站拼音方案表
  pinyin_button: &pinyin_button
    size: [-1, {h}]
    background: *bar_bg
    foreground:
      style: "拼"
      font_size: 18
      normal: candidate_text_color
      padding: 6
    action: Kewen_pinyin
  # 從右向左：收起（最右）、拼音方案、剪貼、→、←、emoji、簡繁（2026-12-27 用戶：← → 仍在正中，拼放右邊；左右各三鈕）
  buttons: [ *hide_button, *pinyin_button, *clipboard_button, *cursor_right_button, *cursor_left_button, *emoji_button, *simp_button ]

"""


# ── emoji 頁 ────────────────────────────────────────────────────────
# 只要 emoji 和顏文字（不要 GIF、貼圖）。emoji 取 Unicode emoji-test 18.0（2026-04，當時最新）全部
# fully-qualified 項（含 ZWJ 組合、國旗），去掉膚色變體和 Component 組（膚色另做隱藏分頁，見 TONE_GROUP）。
# 系統字體跟不上的手機（14.0 以後的新 emoji，Android 13 前的機子）會顯示成方框，收到的人手機舊也一樣。
EMOJI_GROUPS = [  # (emoji-test 組名, 頁籤 ID, 頁籤上顯示的字)
    ("Smileys & Emotion", "e_smileys", "😀"),
    ("People & Body", "e_people", "👋"),
    ("Animals & Nature", "e_animals", "🐻"),
    ("Food & Drink", "e_food", "🍔"),
    ("Travel & Places", "e_travel", "🚗"),
    ("Activities", "e_activities", "⚽"),
    ("Objects", "e_objects", "💡"),
    ("Symbols", "e_symbols", "🔣"),
    ("Flags", "e_flags", "🏳️"),
]
FIRST_EMOJI_TAB = EMOJI_GROUPS[0][2]  # 頂欄 emoji 鈕、底欄 😊 鈕打開這一頁（命令按頁籤名找）
KAOMOJI_TAB = ":-)"
SKIN_TONES = {0x1F3FB, 0x1F3FC, 0x1F3FD, 0x1F3FE, 0x1F3FF}


def _norm(cps):
    return tuple(c for c in cps if c != 0xFE0F)


def load_emoji():
    """各組 emoji（不含膚色變體），另回 {(去掉 FE0F 的碼位, 膚色): 該膚色版}（只收全員同一膚色的）。"""
    groups, toned, cur = {}, {}, None
    for line in (HERE / "emoji-test-18.0.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("# group:"):
            cur = line.split(":", 1)[1].strip()
            groups.setdefault(cur, [])
            continue
        if not line or line.startswith("#") or "; fully-qualified" not in line:
            continue
        cps = [int(x, 16) for x in line.split(";")[0].split()]
        tones = SKIN_TONES & set(cps)
        if tones:
            if len(tones) == 1:
                toned[(_norm([c for c in cps if c not in SKIN_TONES]), tones.pop())] = "".join(map(chr, cps))
            continue
        groups[cur].append("".join(map(chr, cps)))
    return groups, toned


# 膚色：People & Body 另有 6 個隱藏分頁（黃色原樣 + 5 種膚色，每個有膚色版的 emoji 都換成該膚色），
# 頁籤名＝若干個 U+2060（不可見）＋👋，排在最後；引擎補丁 Kewen.java 讓頁籤欄不列它們、
# 點底欄膚色鍵切過去並記住，之後點 👋 頁籤直接到選過的膚色頁。
TONE_GROUP = "People & Body"
TONE_KEYS = ["🟨"] + [chr(t) for t in sorted(SKIN_TONES)]   # 底欄膚色鍵鍵面：黃方塊＝默認黃色


def tone_tab_label(k):
    return "\\u2060" * (k + 1) + dict((g, l) for g, _, l in EMOJI_GROUPS)[TONE_GROUP]   # YAML 雙引號轉義


def liquid_keyboard(yanwenzi_keys_line):
    groups, toned = load_emoji()
    tabs = []
    for group, tab_id, label in EMOJI_GROUPS:
        items = groups[group]
        assert items, group
        keys = ", ".join(json.dumps(e, ensure_ascii=False) for e in items)
        tabs.append(f"  {tab_id}:\n    type: SINGLE\n    name: {json.dumps(label, ensure_ascii=False)}\n    keys: [{keys}]\n")
    tone_ids = []
    base = groups[TONE_GROUP]
    for k, tone in enumerate([None] + sorted(SKIN_TONES)):
        items = [toned.get((_norm(map(ord, e)), tone), e) if tone else e for e in base]
        if tone:
            assert sum(a != b for a, b in zip(items, base)) > 300, "膚色版太少，emoji-test 格式變了？"
        tab_id = f"e_people_t{k}"
        tone_ids.append(tab_id)
        keys = ", ".join(json.dumps(e, ensure_ascii=False) for e in items)
        tabs.append(f"  {tab_id}:\n    type: SINGLE\n    name: \"{tone_tab_label(k)}\"\n    keys: [{keys}]\n")
    ids = ["history"] + [t for _, t, _ in EMOJI_GROUPS] + ["yanwenzi"] + tone_ids
    tone_bar = "".join(f"      - lk_tone{k}\n" for k in range(len(TONE_KEYS)))
    return f"""liquid_keyboard:
  # emoji／顏文字面板（仿 Gboard，只要 emoji 和顏文字）。
  # 頁籤在候選欄：🕘 最近用過、9 類 emoji、:-) 顏文字；底欄：返回、😊、:-)、6 個膚色、⌫。
  author: "薪典"
  single_width: 44    #每個 emoji 格寬（411dp 寬一排 8 個）
  key_height: 44
  key_height_land: 40
  margin_x: 3
  fixed_key_bar:
    position: bottom
    keys:
      - liquid_keyboard_exit
      - lk_emoji
      - lk_kaomoji
{tone_bar}      - lk_backspace
  keyboards: [{", ".join(ids)}]
  history:
    name: "🕘"
    type: HISTORY
{"".join(tabs)}  yanwenzi:
    type: SINGLE
    name: {json.dumps(KAOMOJI_TAB)}
{yanwenzi_keys_line}

"""


# ── 符號頁（?123 九宮格裏的“符”）───────────────────────────────────
# 舊 bqfh1 一頁 50 個鍵太滿。改成仿 Gboard：每頁三排、每排最多 10 個，
# 第三排兩端是翻頁和 ⌫；底排 返回 ＿ 123 空格 ＿ 回車。三頁＝中文標點、英文（半形）、其他。
# 半形頁 ascii_mode: 1，否則 , . ? 等經 Rime 會被換成全形。
FH_PAGES = [
    {"id": "bqfh1", "name": "中文標點", "ascii": 0,
     "rows": [["、", "？", "！", "：", "；", "……", "——", "～", "·", "％"],
              ["“", "”", "‘", "’", "（", "）", "《", "》", "「", "」"],
              ["『", "』", "【", "】", "〈", "〉", "￥"]],
     "bottom": ("，", "。")},
    {"id": "bqfh2", "name": "英文標點", "ascii": 1,
     "rows": [["?", "!", ":", ";", "'", '"', "-", "_", "/", "\\"],
              ["(", ")", "[", "]", "{", "}", "@", "#", "&", "*"],
              ["+", "=", "%", "$", "^", "|", "~"]],
     "bottom": (",", ".")},
    {"id": "bqfh3", "name": "其他符號", "ascii": 0,
     "rows": [["`", "•", "√", "π", "÷", "×", "±", "§", "¶", "‰"],
              ["£", "¢", "€", "¥", "°", "℃", "≈", "≠", "≤", "≥"],
              ["©", "®", "™", "✓", "✗", "№", "※"]],
     "bottom": ("<", ">")},
]
FN = "key_back_color: bgn, key_text_color: tgn, hilited_key_back_color: gnb, hilited_key_text_color: tgn"


def yq(s):
    return json.dumps(s, ensure_ascii=False)


# ……、—— 兩個字一鍵放不下，縮字號又顯得細：鍵面只畫一個（同其他符號字號、粗細），點了照樣出兩個
SYM_FACE = {"……": "⋯", "——": "—"}   # ⋯（U+22EF）居中；… 安卓用西文字體畫，又小又貼底


def sym_key(c):
    face = f"label: {yq(SYM_FACE[c])}, " if c in SYM_FACE else ""
    return f"      - {{{face}click: {yq(c)}}}"


def symbol_pages():
    out = []
    n = len(FH_PAGES)
    for i, page in enumerate(FH_PAGES):
        r1, r2, r3 = page["rows"]
        assert len(r1) == len(r2) == 10 and len(r3) == 7
        left, right = page["bottom"]
        keys = [sym_key(c) for c in r1 + r2]
        keys.append(f"      - {{label: {yq(f'{i + 1}/{n}')}, click: Fh_from{i + 1}, width: 15, key_text_size: \"15\", {FN}}}")
        keys += [sym_key(c) for c in r3]
        keys.append(f"      - {{click: BackSpace, width: 15, {FN}}}")
        keys += [
            f"      - {{click: Keyboard_default, width: 15, key_text_size: \"15\", key_back_color: num, key_text_color: ntb, hilited_key_back_color: gnb, hilited_key_text_color: tgn}}",
            f"      - {{click: {yq(left)}, {FN}}}",
            f"      - {{label: \"123\", click: Keyboard_number, key_text_size: \"15\"}}",
            "      - {click: space1, width: 40, key_text_size: \"15\"}",   # 底排文字鍵一律 15（不寫會吃長標籤 22）
            f"      - {{click: {yq(right)}, {FN}}}",
            "      - {click: Return, width: 15, key_back_color: benter, key_text_color: tenter, hilited_key_back_color: benter, hilited_key_text_color: tenter}",
        ]
        out.append(f"  {page['id']}:\n    name: {page['name']}\n    ascii_mode: {page['ascii']}\n"
                   f"    label_transform: none\n    width: 10\n    height: 50\n    keys:\n" + "\n".join(keys) + "\n")
    return "#符號頁：仿 Gboard，三頁輪換（gboard_parts.py 生成）\n" + "\n".join(out) + "\n"


# ── 預設鍵（整行替換底本同名鍵，或新加）────────────────────────────
def preset_keys():
    return {
        "liquid_keyboard_emoji": f'{{ label: 🙂, send: function, command: liquid_keyboard, option: {yq(FIRST_EMOJI_TAB)} }}',
        "liquid_keyboard_switch": f'{{ label: 更多, send: function, command: liquid_keyboard, option: {yq(FIRST_EMOJI_TAB)} }}',
        "liquid_keyboard_tabs": f'{{ label: 更多, send: function, command: liquid_keyboard, option: {yq(FIRST_EMOJI_TAB)} }}',
        "lk_emoji": f'{{ label: "😊", send: function, command: liquid_keyboard, option: {yq(FIRST_EMOJI_TAB)} }}',
        # emoji 面板底欄畫不了圖標字（ic@…會直接顯示成字），退格另用一個鍵，鍵面 ⌫
        "lk_backspace": '{ label: "⌫", send: BackSpace, repeatable: true }',
        # 退出鍵：底本鍵面“返回”，改成箭頭，和設置頁左上角返回鍵一致（用戶 2026-12-21；圖標字畫不了，用 ‹）
        "liquid_keyboard_exit": '{ label: "‹", send: function, command: liquid_keyboard, option: "-1" }',
        "lk_kaomoji": f'{{ label: ":-)", send: function, command: liquid_keyboard, option: {yq(KAOMOJI_TAB)} }}',
        # 膚色鍵：切到隱藏的膚色分頁（命令按頁籤名找）
        **{f"lk_tone{k}": f'{{ label: "{f}", send: function, command: liquid_keyboard, option: "{tone_tab_label(k)}" }}'
           for k, f in enumerate(TONE_KEYS)},
        # 翻頁鍵：英文（ascii）狀態下 Trime 不用鍵上的 label，改顯示動作的 label（Key.getLabel），
        # 所以每頁用自己的動作，動作 label＝本頁頁碼。Keyboard_bqfh1 另有 26 鍵等在用，別改它。
        **{f"Fh_from{i + 1}": f'{{label: "{i + 1}/{len(FH_PAGES)}", functional: false, send: Eisu_toggle, '
                               f'select: {FH_PAGES[(i + 1) % len(FH_PAGES)]["id"]}}}' for i in range(len(FH_PAGES))},
    }
