#!/usr/bin/env python3
"""產生梅惠客家話 Rime 方案：站上說法＋明月詞表自動注音。

編碼是通用客拼（調號可打可不打），任何 26 鍵鍵盤都能直接輸入；詞庫碼帶八調號，用來顯示注音、篩打了調號的候選（見 tone_code）。
自訂鍵盤只是一層按鍵：按 ng 鍵會依序送出 n、g，其餘按鍵各送一個字符。

輸入資料放在 data/。執行後產生 dist/、report/、keyboard.html、keymap.json。
不寫入使用者的 Rime 使用者目錄。
"""
from __future__ import annotations

import csv
import json
import itertools
import math
import re
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
DIST = HERE / "dist"
REPORT = HERE / "report"
SCHEMA_ID = "meihui_hakka"
VERSION = "2026.12.18"
LUNA_URL = "https://raw.githubusercontent.com/rime/rime-luna-pinyin/master/luna_pinyin.dict.yaml"
# 明月詞庫本身不帶字頻，明月拼音的詞頻來自 Rime 八股文 essay.txt（同為 LGPL-3.0）。
# 必須和 APK 普通話用的是同一份（Trime 3.3.13 內建，44 萬詞），客家話、普通話的詞頻才一致；
# 2026-12-07 前誤用 Mac Squirrel 內建的舊版（31 萬詞）。
ESSAY_PATH = "essay.txt"
# 站上詞和自動注音詞同一詞頻尺度（八股文次數）。站上詞的詞頻＝按釋義判斷的常用度
# （data/site_word_level.tsv，2026-12-19 用戶：看釋義按常識判斷，不另開小表）換成次數，
# 和該詞形在八股文的次數取大；乙、丙寫法打折。站上詞不再一律排在自動注音詞前。
SITE_LEVEL_FILE = "site_word_level.tsv"
LEVEL_WEIGHT = {5: 300_000, 4: 40_000, 3: 6_000, 2: 800, 1: 100}
DEFAULT_LEVEL = 3
GRADE_FACTOR = {"乙": 0.5, "丙": 0.25}


def load_char_counts():
    """八股文單字原始次數。"""
    freq = {}
    for line in (DATA / ESSAY_PATH).read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) == 2 and len(parts[0]) == 1 and parts[1].isdigit():
            freq[parts[0]] = int(parts[1])
    return freq


def load_site_levels():
    """站上詞條常用度：entry_lemma_key → 1–5。"""
    levels = {}
    for line in (DATA / SITE_LEVEL_FILE).read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if line.startswith("#") or len(parts) < 2 or not parts[1].isdigit():
            continue
        levels[parts[0]] = int(parts[1])
    return levels


def site_weights(rows, luna_entries, char_counts, defaults):
    """站上每個 (詞形, 碼) 的詞頻：max(常用度次數, 八股文次數) × 寫法折扣，加級別作同分時的先後。
    單字的八股文次數用字頻，非首選讀音打對折（同自動注音單字）。"""
    levels = load_site_levels()
    out = Counter()
    for row in rows:
        if len(row) < 5:
            continue
        _, key, raw_word, raw_py, grade = row[:5]
        word = clean_word(raw_word)
        syls = parse_pinyin(raw_py)
        if not syls or not word or TEMPLATE_MARK.search(word) or not any(is_han(ch) for ch in word):
            continue
        code = " ".join(toneless(s) for s in syls)
        if len(word) == 1:
            essay = char_counts.get(word, 0)
            if toneless(defaults.get(word, "")) != code:
                essay //= 2
        else:
            essay = luna_entries.get(word, 0)
        w = max(LEVEL_WEIGHT[levels.get(key, DEFAULT_LEVEL)], essay) * GRADE_FACTOR.get(grade, 1)
        out[(word, code)] = max(out[(word, code)], round(w) + grade_weight(grade))
    return out


# 惠陽聲詞（2026-12-20 用戶）：站上詞表 12 的說法，讀音已摺合成梅惠聲
# （data/huiyang_forms.tsv：手 siu→shiu、過 go→guo、面 men→mien、數 su→sii、初 co→cii；無 mau 保留），
# 和梅惠詞表一樣是默認詞庫，另成一個 dict；不併進梅惠詞表，也不參與字表取音（惠陽的訓讀、白讀不漏進明月詞注音）。
# 詞頻同一尺度：常用度（data/huiyang_word_level.tsv）換成次數，和八股文次數取大，乙、丙打折。
# 惠陽聲數據和梅惠詞表一樣按 CC BY-SA 4.0 授權（2026-12-20 用戶）。
HUIYANG_FORMS = "huiyang_forms.tsv"
HUIYANG_LEVEL_FILE = "huiyang_word_level.tsv"
# 梅州詞表：data/meihui_forms.tsv（帶調）＋ data/meizhou_forms.tsv（不帶調，讀法同惠陽聲那樣讀），併成一個 meihui_hakka_meizhou。
# meizhou_forms.tsv、meizhou_word_level.tsv 是生成檔，別手改。
MEIZHOU_FORMS = "meizhou_forms.tsv"
MEIZHOU_LEVEL_FILE = "meizhou_word_level.tsv"


def huiyang_weights(luna_entries, char_counts, forms=HUIYANG_FORMS, level_file=HUIYANG_LEVEL_FILE):
    path = DATA / forms
    if not path.exists():
        return Counter(), 0
    levels = {}
    for line in (DATA / level_file).read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if line.startswith("#") or len(parts) < 2 or not parts[1].isdigit():
            continue
        levels[parts[0]] = int(parts[1])
    out, bad = Counter(), 0
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if line.startswith("#") or len(parts) < 7 or parts[0] == "lemma_key":
            continue
        _, key, raw_word, code, _, _, grade = parts[:7]
        word = clean_word(raw_word)
        syls = code.split()
        if (not word or len(syls) != len(word) or not all(is_han(ch) for ch in word)
                or not all(valid_syllable(s) for s in syls)):
            bad += 1
            continue
        essay = char_counts.get(word, 0) if len(word) == 1 else luna_entries.get(word, 0)
        w = max(LEVEL_WEIGHT[levels.get(key, DEFAULT_LEVEL)], essay) * GRADE_FACTOR.get(grade, 1)
        k = (word, " ".join(syls))
        out[k] = max(out[k], round(w) + grade_weight(grade))
    return out, bad

INITIALS = ["v", "f", "t", "h", "sh", "s", "d", "n", "l", "zh", "z", "g", "ng", "b", "ch", "c", "k", "m", "p"]
# 韻母按鍵分組：y 排 i 介音、h 排單元音、b 排 u 介音、加排 a/o/e 加 i/u 尾。
I_MEDIALS = ["iau", "ia", "ie", "iu", "io", "ii"]
MONOPHTHONGS = ["a", "e", "i", "o", "u"]
U_MEDIALS = ["ui", "ua", "uo", "ue", "uai"]
DIPHTHONGS = ["au", "oi", "ai", "eu"]
BODIES = I_MEDIALS + MONOPHTHONGS + U_MEDIALS + DIPHTHONGS
TAILS = ["i", "u"]
COMBOS = sorted((b for b in BODIES if len(b) > 1 and b != "ii"), key=len, reverse=True)
FINALS = [
    "au", "iau", "eu", "ai", "iai", "uai", "a", "ia", "ua", "ii", "i", "e", "ie", "ue", "ui", "u", "iui", "iu",
    "oi", "o", "ioi", "io", "uo", "am", "iam", "im", "em", "an", "uan", "in", "en", "ien", "uen", "ang", "iang",
    "uang", "un", "iun", "on", "ion", "uon", "ung", "iung", "ong", "iong", "uong", "m", "ng", "ab", "iab", "ib",
    "eb", "ad", "uad", "id", "ed", "ied", "ued", "ag", "iag", "uag", "ud", "iud", "od", "iod", "ug", "iug", "og", "iog",
]
# 固定鍵盤必須有的單元音（design_keyboard 驗收用）
MANDATORY_FINALS = ["a", "e", "i", "o", "u"]
# 底排照 Gboard（主題用仿 Gboard 的 rime-android/theme）：
# ?123＝主題的九宮格數字鍵盤；，長按出左側符號、。長按出右側符號和常用標點（彈出面板，仿 Gboard）；
# 語言鍵（客／普／英，上方小地球）點＝換語言、長按＝選輸入法；空格長按＝設置頁；。；回車。
# 數字、符號、emoji 鍵盤都用主題自帶的，“返回”（.default）回到與方案同名的本鍵盤。emoji 入口在頂欄。
FN_KEYS = [
    {"label": "?123", "action": "number"},
    {"label": "客", "action": "mode"},
    {"label": "，", "action": "comma"},
    {"label": "梅惠客家話", "action": "space"},
    {"label": "。", "action": "period"},
    {"label": "換行", "action": "enter"},
]
# 韻尾借左半同名聲母鍵。
CODAS = ["ng", "m", "n", "b", "d", "g"]
SEPARATOR = "'"
ALPHABET = "zyxwvutsrqponmlkjihgfedcba"
SYL_RE = re.compile(r"^(zh|ch|sh|ng|[bpmfvdtnlzcsgkh])?([aeiou]+?)(ng|m|n|b|d|g)?$")
PY_RE = re.compile(r"^[a-z]+[0-9]*(?:\s+[a-z]+[0-9]*)*$")
# 諺語、歇後語的拼音照漢字帶標點（“liau5，gau1”“tai2——mo2”），當音節分隔
PY_PUNCT = re.compile(r"[，。！？、；：]|—+")
GRADE_WEIGHT = {"甲": 4.0, "乙": 3.0, "丙": 2.0, "": 1.0}


def toneless(syl: str):
    return re.sub(r"[0-9]+$", "", syl)


def tokens(syl: str):
    """把音節拆成聲母、韻母按鍵、韻尾，只用來檢查格式和統計常用度加權。"""
    m = re.fullmatch(r"([zcs])ii", syl)
    if m:
        return [("I", m.group(1)), ("V", "ii")]
    if syl in ("m", "ng"):
        return [("I", syl)]
    m = SYL_RE.match(syl)
    if not m:
        return None
    ini, vowels, coda = m.groups()
    out = [("I", ini)] if ini else []
    vs = re.findall("|".join(COMBOS) + "|[aeiou]", vowels)
    if "".join(vs) != vowels or len(vs) > 2 or (len(vs) == 2 and vs[1] not in TAILS):
        return None
    out += [("V", v) for v in vs]
    if coda:
        if len(vs) == 2:
            return None
        out.append(("C", coda))
    return out


# 輸入法只收漢字（含擴展區、相容區、〇）；私用區字在手機上多半顯示不出來，不收。
HAN_CHAR = re.compile(r"[〇㐀-䶿一-鿿豈-﫿\U00020000-\U000323af]")
# 句式模板：V／A 等佔位字母、省略號，不是能直接上屏的詞。
TEMPLATE_MARK = re.compile(r"[A-Za-z…⋯]|\.\.\.")


def clean_word(word: str):
    return re.sub(r"[*^>~|\s]", "", word).strip()


def is_han(ch: str):
    return bool(HAN_CHAR.fullmatch(ch))


def parse_pinyin(text: str):
    text = PY_PUNCT.sub(" ", (text or "").lower().replace("\u00a0", " ")).strip()
    if not text or not PY_RE.fullmatch(text):
        return None
    syls = text.split()
    return syls if all(valid_syllable(s) for s in syls) else None


def valid_syllable(syl: str):
    bare = toneless(syl)
    toks = tokens(bare)
    return bool(toks) and (bare in ("m", "ng") or any(k == "V" for k, _ in toks))


def grade_weight(grade: str):
    return GRADE_WEIGHT.get(grade, GRADE_WEIGHT[""])


# 明月本身的錯字詞，不收：天後宮→天后宮。
# 髮癬（頭癬）、臺風（臺上風度）是真詞，別加進來。
LUNA_BLOCK = {"天後宮"}


def load_inputs():
    luna_path = DATA / "luna_pinyin.dict.yaml"
    if not luna_path.exists():
        luna_path.write_bytes(urllib.request.urlopen(LUNA_URL).read())
    source_files = [
        "luna_pinyin.dict.yaml",
        "luna_pinyin_local.dict.yaml",
        "luna_pinyin_user.txt",
    ]
    luna_entries = {}
    source_counts = {}
    for name in source_files:
        path = DATA / name
        if not path.exists():
            continue
        started = not name.endswith(".yaml")
        count = 0
        for line in path.read_text(encoding="utf-8").splitlines():
            if not started:
                started = line.strip() == "..."
                continue
            if not line.strip() or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            try:
                weight = float(parts[2].rstrip("%")) if len(parts) > 2 and parts[2] else 0.0
            except ValueError:
                weight = 0.0
            if parts[0] in LUNA_BLOCK:
                continue
            luna_entries[parts[0]] = max(weight, luna_entries.get(parts[0], 0.0))
            count += 1
        source_counts[name] = count
    # 明月詞表檔設 use_preset_vocabulary: true，且沒設 max_phrase_length／min_phrase_weight：
    # Rime 會把八股文 essay.txt 的詞全部併進來，沒寫詞頻的詞也取 essay 的次數。
    # 明月的常用詞（記者、於是、制度…）大多只在這裏，不收就缺八成多。
    count = 0
    for line in (DATA / ESSAY_PATH).read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) != 2 or not parts[0] or not parts[1].isdigit() or parts[0] in LUNA_BLOCK:
            continue
        luna_entries[parts[0]] = max(float(parts[1]), luna_entries.get(parts[0], 0.0))
        count += 1
    source_counts[ESSAY_PATH] = count
    with (DATA / "meihui_forms.tsv").open(encoding="utf-8") as f:
        rows = list(csv.reader(f, delimiter="\t"))[1:]
    return luna_entries, rows, source_counts


def build_readings(rows):
    direct = Counter()
    char_scores = defaultdict(Counter)
    char_sources = defaultdict(lambda: defaultdict(set))
    initial_load = Counter()
    body_load = Counter()
    rejected = []

    def add_syllable_load(syl: str, weight: float):
        for kind, label in tokens(toneless(syl)):
            if kind in ("I", "C"):
                initial_load[label] += weight
            else:
                body_load[label] += weight

    for row in rows:
        if len(row) < 5:
            continue
        _, _, raw_word, raw_py, grade = row[:5]
        word = clean_word(raw_word)
        syls = parse_pinyin(raw_py)
        weight = grade_weight(grade)
        if not syls or not word or TEMPLATE_MARK.search(word) or not any(is_han(ch) for ch in word):
            rejected.append((raw_word, raw_py))
            continue
        code = " ".join(toneless(s) for s in syls)
        direct[(word, code)] = max(direct[(word, code)], weight)
        for syl in syls:
            add_syllable_load(syl, weight)
        if len(word) == len(syls):
            for ch, syl in zip(word, syls):
                if not is_han(ch):
                    continue
                char_scores[ch][syl] += weight
                char_sources[ch][syl].add("梅州詞表")

    # 梅惠字表正本＝站上字表重判表 mh_char_rejudge（全站只有這一張，翻譯也讀它）。
    # data/meihui_char_table.tsv 由 fetch_char_table.sh 導出，按取音優先序排；每個字的全部讀音都收，
    # 第一個讀音同網站翻譯的首選，用來給明月詞自動注音。
    table_order = defaultdict(list)
    char_table = DATA / "meihui_char_table.tsv"
    with char_table.open(encoding="utf-8") as f:
        for row in csv.reader(f, delimiter="\t"):
            if len(row) < 3 or row[0] == "id" or not row[1].strip() or not row[2].strip():
                continue
            chars = list(row[1].strip())
            first = row[2].strip().split("/")[0].strip()
            syls = first.split()
            pairs = zip(chars, syls) if len(chars) == len(syls) and len(syls) > 1 else ((ch, syls[0]) for ch in chars)
            for ch, raw_syl in pairs:
                if not is_han(ch):
                    continue
                parsed = parse_pinyin(raw_syl)
                if not parsed or len(parsed) != 1:
                    continue
                syl = parsed[0]
                char_scores[ch][syl] += 0.05
                char_sources[ch][syl].add("梅惠字表")
                if syl not in table_order[ch]:
                    table_order[ch].append(syl)

    for ch, syl in USER_CHARS.items():
        if syl not in table_order[ch]:
            table_order[ch].append(syl)
            char_scores[ch][syl] += 0.05
            char_sources[ch][syl].add("用戶指定")

    # 首選讀音（給明月詞自動注音用）：字表收了的字只在字表讀音裏挑，
    # 詞表加權（不分聲調）定先後，平手按字表取音優先序。
    # 詞表裏字表沒收的讀音多是訓讀、借字（咖大目珠 gia、佢寫“他”gi），只當又讀，不當首選。
    def table_weight(ch, syl):
        bare = toneless(syl)
        return sum(w for s, w in char_scores[ch].items() if toneless(s) == bare)

    defaults = {}
    for ch, v in char_scores.items():
        listed = table_order.get(ch)
        if listed:
            defaults[ch] = min(listed, key=lambda s: (-table_weight(ch, s), listed.index(s)))
        else:
            defaults[ch] = min(v, key=lambda s: (-v[s], s))
    return direct, char_scores, char_sources, defaults, initial_load, body_load, rejected, table_order


# ── 多音字按詞取音 ──────────────────────────────────────────────
# 明月詞逐字注音時，多音字依次按：
#   1. 字表例詞：釋義、備註裏的“投～”“見“咖～””（～換成字頭），明月詞含這個例詞就用該讀音；
#   2. 普通話對應：例詞在明月裏的普通話讀音給出“普通話音→客家音”（降 xiang→hong、jiang→gong），
#      沒有例詞的普通話音按聲韻對應規律推（只用在普通話也多音的字）；
#   3. 都判斷不出：用該字首選讀音（PREFERRED 指定的優先）。
# 判斷不出時的首選（2026-12-07 用戶指定）。
PREFERRED = {"啡": "fui", "參": "cam", "降": "gong", "仔": "zai", "賈": "ga", "毀": "kui",
             "這": "zhe", "那": "na", "他": "ta", "整": "zhin", "麼": "mo",
             # 2026-12-18 用戶指定：進行 zin hang（梗攝規律會判成文讀 hen）
             "行": "hang",
             # 2026-12-19 用戶指定：恤 sid／sud 都要，sid 排前
             "恤": "sid", "律": "lid",
             # 2026-12-19 用戶：一個要是頭一個常用詞（聲韻對應會把個判成 go，一個變 id go）
             "個": "ge",
             # 2026-12-20 用戶：奇台 ki toi（字表 i2 行排前，明月詞會注成 i）
             "台": "toi",
             # 2026-12-28 用戶：隨 cui 正音（ci、sui、ciui、siui 也能打，見 USER_ALTS）；斜、瘦 c- 正音（s- 見 SC_YOUDU）
             "隨": "cui", "斜": "cia", "瘦": "ceu"}
# 用戶指定的詞音（2026-12-07），最優先：明月詞含這些詞就用這個讀音（什麼樣 → shin mo iong）。
# 字表沒收的音（什 shin、麼 mo 在這些詞裏）也照用。
# 什麼、爲什麼 2026-12-21 起照站上說法（什麼 shim mo／shib mo），不再指定 shin mo
USER_WORDS = {"怎麼辦": "zen mo pan",
              # 2026-12-20 用戶：知按網站釋義，zhi1 行例詞“～道”（di tau 照樣能打，見 USER_ALTS）
              "知道": "zhi tao",
              # 2026-12-28 用戶：存在 只能是 sun cai（文讀詞用文讀，不用釋義第一義 coi）
              "存在": "sun cai",
              # 2026-12-28 用戶
              "睡覺": "shoi gau", "學生": "hog sen"}
# 字表沒收、用戶給了讀音的字（怎 zen3，見 怎麼辦），當字表讀音用。
USER_CHARS = {"怎": "zen3"}
# 用戶指定的又讀（2026-12-18）：明月詞裏這個字的這個音也能打，但不當首選（無辜：ku 正音、gu 普化音）。
USER_ALTS = {"辜": ["gu"],
             # 2026-12-20 用戶：知 di1／zhi1 兩音都要能打（通知、告知、知道…）；通“智”的 zhi5（知識）不換 di
             "知": ["zhi", "di"],
             # 2026-12-20 用戶：龍、隆 lung／liung 兩讀都要能打
             "龍": ["lung", "liung"], "隆": ["lung", "liung"],
             # 2026-12-28 用戶：複 bug（複雜 bug cab、複製 bug zhi）、符 pu（符號 pu hau）、扶 pu 都要能打
             "複": ["fug", "bug"], "符": ["fu", "pu"], "扶": ["fu", "pu"],
             "隨": ["cui", "ci", "sui", "ciui", "siui"]}
# 含這些詞的明月詞不套 USER_ALTS（知識 是 zhi5，沒有 di 音）
USER_ALTS_SKIP = {"知": ["知識"]}
# 用戶判定不要的字音（2026-12-19，判斷完音典梅縣.tsv）：網站字表還有，打字法先去掉。
# 值是該詞沒有別的打法時換成的讀音。站上自己的詞（篩酒 sai ziu）不動。
USER_DROP = {# 2026-12-28 用戶：鼠賒只有 ch、肇沈拭只有 sh、粹摻只有 c、薔寺只有 s（字表備註的又讀、梅州摺合讀音都不要）
             "鼠": {"shu": "chu"}, "賒": {"sha": "cha"}, "肇": {"chau": "shau"}, "沈": {"chim": "shim"},
             "拭": {"chid": "shid"}, "粹": {"sui": "cui"}, "摻": {"sam": "cam"}, "薔": {"seb": "siong", "ciong": "siong"},
             "寺": {"cii": "sii"},
             "犂": {"li": "lai"}, "闖": {"ciong": "chim"}, "舐": {"se": "she"},
             "篩": {"sai": "ce", "cai": "ce"},
             # 字表備註“又讀 biem3”“又讀 zu4”是錯的：貶 biem 不存在，著 zu 是口音差異
             "貶": {"biem": "bien"}, "著": {"zu": "zhu"},
             # 2026-12-21 用戶：枸不讀 gi（杞 ki 照留，枸杞 geu gi／geu ki）
             "枸": {"gi": "geu"},
             # 2026-12-21 用戶：麼沒有 mud（字表 mo2 行備註“又讀 mud7”不對）
             "麼": {"mud": "mo"},
             # 2026-12-28 用戶：睡覺 choi gog 是錯的。字表釋義掛在 choi5 行（shoi5 行空），站上詞都寫 shoi5
             "睡": {"choi": "shoi"}}
# 字表備註“又讀 X”（“四縣又讀”不算）：同一義的兩讀，明月詞裏兩個都能打（漲跌 died／ded、標準 biau／piau）。
YOUDU_NOTE = re.compile(r"(?<!縣)又讀\s*((?:[a-z]+[0-9]?\s*[、，,]?\s*)+)")
# 明月詞一個詞最多另加幾個又讀打法
YOUDU_MAX = 8
# 字表兩讀只差 s↔c、sh↔ch（韻、調相同）的字，明月詞裏兩個都能打：只收用戶點名的
# （2026-12-28 用戶：原始 ngien chi、測試 ced chi；不要類推，別的字要用戶看過才加）。
SC_YOUDU = set("始試斜瘦")   # 斜瘦 2026-12-28 用戶：c- 正音、s- 也能打


def load_youdu():
    """字表備註的又讀＋SC_YOUDU 的 s／c 兩讀 {字: {讀音: {又讀}}}（不帶調、兩個方向都記）。USER_ALTS 在 youdu_codes 另加。"""
    out = defaultdict(lambda: defaultdict(set))
    sc = defaultdict(set)
    with (DATA / "meihui_char_gloss.tsv").open(encoding="utf-8") as f:
        for row in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            if len(row) < 5 or row[0] == "id" or len(row[1]) != 1:
                continue
            parsed = parse_pinyin(row[2].split("/")[0].strip())
            if not parsed or len(parsed) != 1:
                continue
            bare = toneless(parsed[0])
            for group in YOUDU_NOTE.findall(row[4]):
                for syl in re.findall(r"[a-z]+", group):
                    if syl != bare and valid_syllable(syl):
                        out[row[1]][bare].add(syl)
                        out[row[1]][syl].add(bare)
            if row[1] in SC_YOUDU:
                sc[row[1]].add(bare)
    for ch, syls in sc.items():
        for syl in syls:
            m = re.match(r"(sh|s)(?!z)(.+)$", syl)
            other = m and ("ch" if m.group(1) == "sh" else "c") + m.group(2)
            if other in syls:
                out[ch][syl].add(other)
                out[ch][other].add(syl)
    missing = SC_YOUDU - {ch for ch in sc if out[ch]}
    assert not missing, f"SC_YOUDU 字表沒有 s／c 兩讀：{''.join(sorted(missing))}"
    return out


def load_wenbai():
    """wenbai.py 按廣韻攝規律判出的白讀 {字: {讀音}}；沒跑過 wenbai.py 就是空的。"""
    path = DATA / "wenbai_literary.tsv"
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or "\t" not in line:
            continue
        ch, _, whites = line.split("\t")
        out[ch] = set(whites.split())
    return out


def load_variants():
    """wenbai.py 導出的異體借讀 {字表沒收的字: 字表字}（桿→杆、槓→杠）。"""
    path = DATA / "variant_chars.tsv"
    if not path.exists():
        return {}
    return dict(line.split("\t") for line in path.read_text(encoding="utf-8").splitlines()
                if line and not line.startswith("#"))
LUNA_FILES = ["luna_pinyin.dict.yaml", "luna_pinyin_local.dict.yaml", "luna_pinyin_user.txt"]
MANDARIN_RE = re.compile(r"^(zh|ch|sh|[bpmfdtnlgkhjqxrzcswy])?([a-z]*)$")
EXAMPLE_RUN = re.compile(r"[～㐀-鿿\U00020000-\U0003ffff]+")
# 字頭例詞只取“～”寫法；釋義裏直接寫出字頭的短詞（人參、實行）也算，備註不算（常引他處讀法）。
LITERAL_EXAMPLE_MAX = 3
# 普通話某音只在一個讀音佔這麼多時，明月沒寫讀音的詞才按它推（降 jiang 99%）。
DOMINANT_PCT = 80.0
# 聲韻對應推讀音：最好的讀音要比第二好的可能大這麼多倍才採用。
PHONETIC_MARGIN = math.log(4)


def load_mandarin():
    """明月拼音：單字讀音（百分比；沒寫當 100%）和明月寫明讀音的詞。"""
    char_m = defaultdict(dict)
    word_m = defaultdict(set)
    for name in LUNA_FILES:
        path = DATA / name
        if not path.exists():
            continue
        started = not name.endswith(".yaml")
        for line in path.read_text(encoding="utf-8").splitlines():
            if not started:
                started = line.strip() == "..."
                continue
            if not line.strip() or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            word, syls = parts[0], tuple(parts[1].split())
            if len(word) != len(syls):
                continue
            if len(word) == 1:
                raw = parts[2].strip() if len(parts) > 2 else ""
                pct = float(raw[:-1]) if raw.endswith("%") else None
                old = char_m[word].get(syls[0])
                char_m[word][syls[0]] = pct if old is None else (old if pct is None else max(old, pct))
            else:
                word_m[word].add(syls)
    return char_m, word_m


def mandarin_readings(char_m, ch):
    """該字普通話讀音裏沒標 0% 的。"""
    return [m for m, pct in char_m.get(ch, {}).items() if pct is None or pct > 0]


def load_examples():
    """字表例詞 → {字: {例詞: 客家讀音（不帶調）}}；同一例詞配到兩個讀音的不用。"""
    found = defaultdict(lambda: defaultdict(set))
    path = DATA / "meihui_char_gloss.tsv"
    with path.open(encoding="utf-8") as f:
        for row in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            if len(row) < 5 or row[0] == "id" or len(row[1]) != 1:
                continue
            head = row[1]
            parsed = parse_pinyin(row[2].split("/")[0].strip())
            if not parsed or len(parsed) != 1:
                continue
            bare = toneless(parsed[0])
            for text, literal_ok in ((row[3], True), (row[4], False)):
                for run in EXAMPLE_RUN.findall(text):
                    if "～" in run:
                        word = run.replace("～", head)
                    elif literal_ok and head in run and len(run) <= LITERAL_EXAMPLE_MAX:
                        word = run
                    else:
                        continue
                    if len(word) >= 2:
                        found[head][word].add(bare)
    return {ch: {w: next(iter(hs)) for w, hs in ws.items() if len(hs) == 1} for ch, ws in found.items()}


def split_mandarin(syl: str):
    m = MANDARIN_RE.match(syl)
    return (m.group(1) or "", m.group(2)) if m else ("", syl)


def split_hakka(bare: str):
    m = SYL_RE.match(bare)
    return (m.group(1) or "", (m.group(2) or "") + (m.group(3) or "")) if m else ("", bare)


def train_correspondence(char_m, table_order):
    """普通話、客家話都只有一個讀音的字 → 聲母、韻母對應的條件概率（加 0.5 平滑）。"""
    ini, fin = defaultdict(Counter), defaultdict(Counter)
    for ch, listed in table_order.items():
        ms = mandarin_readings(char_m, ch)
        hs = {toneless(s) for s in listed}
        if len(ms) != 1 or len(hs) != 1:
            continue
        mi, mf = split_mandarin(ms[0])
        hi, hf = split_hakka(next(iter(hs)))
        ini[mi][hi] += 1
        fin[mf][hf] += 1

    def prob(table, a, b):
        row = table.get(a, Counter())
        return math.log((row[b] + 0.5) / (sum(row.values()) + 0.5 * 60))

    def score(m: str, bare: str):
        (mi, mf), (hi, hf) = split_mandarin(m), split_hakka(bare)
        return prob(ini, mi, hi) + prob(fin, mf, hf)
    return score


def build_mandarin_map(char_m, word_m, examples, table_order, score):
    """普通話也多音的客家多音字：{字: {普通話音: 客家讀音}}，對不上的普通話音不收。"""
    mapping = {}
    for ch, listed in table_order.items():
        hs = list(dict.fromkeys(toneless(s) for s in listed))
        ms = mandarin_readings(char_m, ch)
        if len(hs) < 2 or len(ms) < 2:
            continue
        votes = defaultdict(Counter)
        for word, bare in examples.get(ch, {}).items():
            for code in word_m.get(word, ()):
                for i, c in enumerate(word):
                    if c == ch:
                        votes[code[i]][bare] += 1
        picked = {}
        has_votes = any(votes.values())
        for m in ms:
            if votes[m]:
                top = votes[m].most_common(2)
                # 例詞要明顯多數（合 he：gab 4、hab 3 不算），否則按聲韻對應在有票的讀音裏挑
                if len(top) == 1 or top[0][1] >= 2 * top[1][1]:
                    picked[m] = top[0][0]
                    continue
                pool = list(votes[m])
            elif has_votes:
                # 這個字有例詞、只是這個普通話音沒有：不推，用首選讀音（的 de 不能推成 dag）
                continue
            else:
                pool = hs
            if len(pool) < 2:
                continue
            ranked = sorted(pool, key=lambda h: -score(m, h))
            if score(m, ranked[0]) - score(m, ranked[1]) >= PHONETIC_MARGIN:
                picked[m] = ranked[0]
        if picked:
            mapping[ch] = picked
    return mapping


LITERARY_POINTER = re.compile(r"文讀(?:作)?\s*((?:[a-z]+[0-9]?\s*[、，,]?\s*)+)")
LITERARY_SELF = re.compile(r"文讀(?![作]?\s*[a-z])")


def load_literary(table_order):
    """文讀：{字: {讀音（不帶調）}}。字表備註標的優先：單寫“文讀”指本行；“文讀 cun2”指字表裏的另一讀，
    同一行又標“白讀”的不算。字表沒標的字：wenbai.py 按廣韻攝規律判出白讀，其餘讀音都算。"""
    marked = defaultdict(set)
    with (DATA / "meihui_char_gloss.tsv").open(encoding="utf-8") as f:
        for row in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            if len(row) < 5 or row[0] == "id" or len(row[1]) != 1:
                continue
            head, note = row[1], row[4]
            listed = {toneless(s) for s in table_order.get(head, [])}
            parsed = parse_pinyin(row[2].split("/")[0].strip())
            if parsed and len(parsed) == 1 and LITERARY_SELF.search(note) and "白讀" not in note:
                marked[head].add(toneless(parsed[0]))
            for group in LITERARY_POINTER.findall(note):
                for syl in re.findall(r"[a-z]+", group):
                    if syl in listed:
                        marked[head].add(syl)
    for ch, whites in load_wenbai().items():
        listed = {toneless(s) for s in table_order.get(ch, [])}
        if ch not in marked and whites & listed and listed - whites:
            marked[ch] = listed - whites
    return {ch: hs for ch, hs in marked.items() if len({toneless(s) for s in table_order.get(ch, [])}) > 1}


def dominant_mandarin(char_m, ch):
    """普通話主讀音：只有一個讀音，或某讀音佔 DOMINANT_PCT 以上。"""
    ms = mandarin_readings(char_m, ch)
    if len(ms) == 1:
        return ms[0]
    pcts = char_m.get(ch, {})
    top = max(ms, key=lambda m: pcts[m] if pcts[m] is not None else 100.0, default=None)
    if top and (pcts[top] is None or pcts[top] >= DOMINANT_PCT):
        return top
    return None


def refine_defaults(defaults, table_order, char_scores, char_m, mand_map, score, literary):
    """首選讀音（單字、明月詞判斷不出時用）：明月詞是普通話詞彙，按
    用戶指定 → 字表標的文讀 → 對得上普通話主讀音 → 詞表加權、字表次序。
    只在方言詞出現的讀音（整 gen、更 ang）對不上普通話，不當首選。回傳改動 {字: (舊, 新, 依據)}。"""
    changed = {}
    for ch, listed in table_order.items():
        hs = list(dict.fromkeys(toneless(s) for s in listed))
        if len(hs) < 2 or ch not in defaults:
            continue
        old = toneless(defaults[ch])
        weight = lambda h: sum(w for s, w in char_scores[ch].items() if toneless(s) == h)
        pick, why = None, ""
        if ch in PREFERRED and PREFERRED[ch] in hs:
            pick, why = PREFERRED[ch], "用戶指定"
        else:
            pool = [h for h in hs if h in literary.get(ch, ())] or hs
            why = "字表文讀" if len(pool) < len(hs) else ""
            m = dominant_mandarin(char_m, ch)
            if m and len(pool) > 1:
                if mand_map.get(ch, {}).get(m) in pool:
                    pool, why = [mand_map[ch][m]], "普通話對應"
                else:
                    best = max(score(m, h) for h in pool)
                    near = [h for h in pool if best - score(m, h) < PHONETIC_MARGIN]
                    if len(near) < len(pool):
                        pool, why = near, "聲韻對應"
            pick = min(pool, key=lambda h: (-weight(h), hs.index(h)))
        if pick != old:
            defaults[ch] = next(s for s in listed if toneless(s) == pick)
            changed[ch] = (old, pick, why)
    return changed


def site_form_readings(direct):
    """站上說法（兩字以上）→ 讀音；同形幾個讀音的取詞表等級最高的，平手不用。"""
    best = defaultdict(dict)
    for (word, code), weight in direct.items():
        if len(word) >= 2 and len(code.split()) == len(word):
            best[word][code] = max(weight, best[word].get(code, 0))
    out = {}
    for word, codes in best.items():
        ranked = sorted(codes.items(), key=lambda x: -x[1])
        if len(ranked) == 1 or ranked[0][1] > ranked[1][1]:
            out[word] = ranked[0][0]
    return out


def fixed_positions(word, table, how_label, fixed, how):
    """把詞裏含的已知詞（用戶指定、站上說法）的讀音填進 fixed；短的先填、長的覆蓋。"""
    for known, code in sorted(((k, table[k]) for k in table if k in word), key=lambda x: len(x[0])):
        start = word.find(known)
        while start != -1:
            for j, syl in enumerate(code.split()):
                fixed[start + j] = (syl, how_label)
            start = word.find(known, start + 1)


def word_reading(word, defaults, table_order, examples, mand_map, char_m, word_m, site_forms, site_index,
                 literary=None, youdu=None):
    """明月詞逐字取客家讀音，回傳（編碼, 用到的依據）。
    依次：用戶指定詞音 → 站上說法（小和尚 含 和尚 vo shong）→ 字表例詞 → 普通話次讀音對應 → 首選讀音。
    例詞所在那行是白讀、備註又寫了“又讀 文讀”的，用文讀（程 chang2 行有“過～”、又讀 chin2 → 過程 chin）。"""
    literary = literary or {}
    youdu = youdu or {}
    codes = word_m.get(word, ())
    out, how = [], set()
    fixed = {}
    candidates = {w: site_forms[w] for i in range(len(word)) for w in site_index.get(word[i], ()) if w in word}
    fixed_positions(word, candidates, "站上說法", fixed, how)
    fixed_positions(word, USER_WORDS, "用戶指定", fixed, how)
    for i, ch in enumerate(word):
        if i in fixed:
            out.append(fixed[i][0])
            how.add(fixed[i][1])
            continue
        bare = toneless(defaults[ch])
        cands = {toneless(s) for s in table_order.get(ch, [])}
        if len(cands) > 1:
            hits = {}
            for ex, ex_bare in examples.get(ch, {}).items():
                start = word.find(ex)
                while start != -1:
                    if start <= i < start + len(ex) and ex[i - start] == ch:
                        hits[ex] = ex_bare
                    start = word.find(ex, start + 1)
            if hits:
                longest = max(len(ex) for ex in hits)
                chosen = {b for ex, b in hits.items() if len(ex) == longest}
                if len(chosen) == 1:
                    pick = chosen.pop()
                    lits = literary.get(ch, set())
                    to_lit = youdu.get(ch, {}).get(pick, set()) & lits if pick not in lits else set()
                    if len(to_lit) == 1:
                        out.append(to_lit.pop())
                        how.add("字表例詞又讀文讀")
                    else:
                        out.append(pick)
                        how.add("字表例詞")
                    continue
            if ch in mand_map:
                # 普通話主讀音用首選讀音（已按文讀、普通話對應定好）；只有次讀音（降 xiang、樂 yue）查對應表，
                # 免得例詞裏的白讀把主讀音帶走（平安 ping 不能變 piang）
                main = dominant_mandarin(char_m, ch)
                ms = {code[i] for code in codes} - {main}
                hs = {mand_map[ch].get(m) for m in ms}
                if len(hs) == 1 and None not in hs:
                    out.append(hs.pop())
                    how.add("普通話對應")
                    continue
        out.append(bare)
    return " ".join(out), how


def build_entries(luna_entries, direct, char_scores, defaults, table_order, mandarin):
    direct_keys = set(direct)
    auto = Counter()
    auto_detail = {}
    poly_counts = Counter()
    char_m, word_m, examples, mand_map, literary, youdu = mandarin
    site_forms = site_form_readings(direct)
    site_index = defaultdict(list)
    for w in site_forms:
        site_index[w[0]].append(w)

    def polyphonic(word: str):
        return [ch for ch in word if len(char_scores.get(ch, {})) > 1]

    for ch, syl in defaults.items():
        key = (ch, toneless(syl))
        if key not in direct_keys:
            auto[key] = 0
            auto_detail[key] = ("單字讀音推得", polyphonic(ch))
            poly_counts.update(set(polyphonic(ch)))

    # 字表和梅州詞表裏的其他讀音也都能打（多音字的又讀），排在該字首選讀音之後。
    for ch, syls in char_scores.items():
        for syl in syls:
            key = (ch, toneless(syl))
            if key not in direct_keys and key not in auto:
                auto[key] = 0
                auto_detail[key] = ("字表又讀", polyphonic(ch))

    # 單字的又讀（字表備註、用戶指定）也能單打：寂 cib、辜 gu
    for ch in defaults:
        alts = set(USER_ALTS.get(ch, ()))
        for bare in {toneless(s) for s in char_scores.get(ch, {})}:
            alts |= youdu.get(ch, {}).get(bare, set())
        for alt in sorted(alts):
            key = (ch, alt)
            if key not in direct_keys and key not in auto:
                auto[key] = 0
                auto_detail[key] = ("字表又讀" if alt not in USER_ALTS.get(ch, ()) else "用戶指定又讀",
                                    polyphonic(ch))

    def youdu_codes(word, code):
        """把詞裏的字換成又讀（字表備註、USER_ALTS）的其他打法，最多 YOUDU_MAX 個。"""
        opts = []
        for ch, syl in zip(word, code.split(" ")):
            user_alts = () if any(w in word for w in USER_ALTS_SKIP.get(ch, ())) else USER_ALTS.get(ch, ())
            alts = youdu.get(ch, {}).get(syl, set()) | set(user_alts)
            opts.append([syl] + sorted(alts - {syl}))
        out = []
        for combo in itertools.product(*opts):
            c = " ".join(combo)
            if c != code:
                out.append(c)
            if len(out) >= YOUDU_MAX:
                break
        return out

    def add(word, code, weight, label):
        key = (word, code)
        if key in direct_keys:
            return
        if key in auto:
            auto[key] = max(auto[key], weight)
            return
        auto[key] = weight
        auto_detail[key] = (label, polyphonic(word))
        poly_counts.update(set(polyphonic(word)))

    for word, luna_weight in luna_entries.items():
        if not word or any(ch not in defaults for ch in word):
            continue
        if len(word) == 1:
            add(word, toneless(defaults[word]), luna_weight, "明月詞表自動注音")
            continue
        code, how = word_reading(word, defaults, table_order, examples, mand_map, char_m, word_m,
                                 site_forms, site_index, literary, youdu)
        add(word, code, luna_weight, "明月詞表自動注音" + (f"（{'、'.join(sorted(how))}）" if how else ""))
        codes = [code]
        # 站上說法是方言讀音（更多 ang do、寂靜 ziog cin）：普通話詞逐字注的讀音（gen do、sib cin）也收
        if "站上說法" in how:
            plain, plain_how = word_reading(word, defaults, table_order, examples, mand_map, char_m, word_m,
                                            {}, {}, literary, youdu)
            if plain != code:
                add(word, plain, luna_weight,
                    "明月詞表逐字注音（站上另有說法）" + (f"（{'、'.join(sorted(plain_how))}）" if plain_how else ""))
                codes.append(plain)
        # 又讀打法排在後面（詞頻減半）：漲跌 zhong ded、無辜 vu gu
        for c in codes:
            for alt in youdu_codes(word, c):
                add(word, alt, luna_weight / 2, "明月詞表又讀打法")

    # 用戶指定詞音一定收（明月沒有的也收，詞頻取明月、沒有就 1）
    for uw, ucode in USER_WORDS.items():
        key = (uw, ucode)
        if key not in direct_keys:
            auto[key] = max(auto.get(key, 0), luna_entries.get(uw, 1.0))
            auto_detail[key] = ("用戶指定詞音", polyphonic(uw))

    for ch, alias in {"美": "mui"}.items():
        default_key = (ch, toneless(defaults[ch]))
        alias_key = (ch, alias)
        auto[alias_key] = max(auto[alias_key], auto.get(default_key, direct.get(default_key, 0)))
        auto_detail[alias_key] = ("使用者指定別音", polyphonic(ch))

    return auto, auto_detail, poly_counts


def validate_syllables():
    bad = []
    syllables = set()
    for ini in [""] + INITIALS:
        for final in FINALS:
            if final in ("m", "ng") and ini:
                continue
            syl = ini + final
            if not valid_syllable(syl) or not re.fullmatch(r"[a-z]+", syl):
                bad.append(syl)
                continue
            syllables.add(syl)
    if bad:
        raise AssertionError(f"音節格式有誤：{bad[:10]}")
    return len(syllables)


def split_syllable(bare: str):
    """回傳 (聲母, 韻母)；自成音節的 m、ng 韻母為空字串。"""
    if bare in ("m", "ng"):
        return bare, ""
    m = re.fullmatch(r"(zh|ch|sh|ng|[bpmfvdtnlzcsgkh])?(.*)", bare)
    return m.group(1) or "", m.group(2)


def key_token_counts(bare: str):
    """一個音節裏各個「按鍵字符」出現幾次；ng 視為一個鍵，不拆成 n+g。"""
    out = Counter()
    i = 0
    while i < len(bare):
        if bare.startswith("ng", i):
            out["ng"] += 1
            i += 2
        else:
            ch = bare[i]
            if ch in "mnbdg":
                out[ch] += 1
            i += 1
    return out


def load_weights(rows):
    """甲乙丙加權的按鍵出現次數：每個按鍵字串在音節任何位置出現都計入。"""
    ini_w, fin_w = Counter(), Counter()
    for row in rows:
        if len(row) < 4:
            continue
        syls = parse_pinyin(row[3])
        if not syls:
            continue
        weight = grade_weight(row[4])
        for syl in syls:
            bare = toneless(syl)
            ini, fin = split_syllable(bare)
            # b d g m n ng 這六個鍵：頭尾都算，ng 不拆。
            for key, count in key_token_counts(bare).items():
                ini_w[key] += count * weight
            if ini and ini not in CODAS:
                ini_w[ini] += weight
            source = fin or bare
            for final in FINALS:
                fin_w[final] += source.count(final) * weight
    return ini_w, fin_w


def final_event_weights(rows):
    """每個音節的韻母事件次數：u/i 不拆成單字計，純作統計按鍵數的分母。"""
    out = Counter()
    for row in rows:
        if len(row) < 4:
            continue
        syls = parse_pinyin(row[3])
        if not syls:
            continue
        for syl in syls:
            bare = toneless(syl)
            _, fin = split_syllable(bare)
            out[fin or bare] += 1
    return out


def taps(final: str, keys):
    """用韻母專鍵與借用的韻尾鍵拼出 final 的最少按鍵數。"""
    best = [99] * (len(final) + 1)
    best[0] = 0
    for i in range(len(final)):
        if best[i] == 99:
            continue
        for k in keys:
            if final.startswith(k, i):
                best[i + len(k)] = min(best[i + len(k)], best[i] + 1)
    return best[len(final)]


FIXED_ROWS = [
    (["sh", "s", "t", "l", "n", "ng"], ["m", "f", "v"]),
    (["zh", "z", "k"], ["o", "i", "a", "u", "e"]),
    (["'", "ch", "c", "p", "d", "g"], ["b", "h", "⌫"]),
]


def design_keyboard(rows):
    """使用者指定的三排主鍵；鍵位固定，不按頻率重新排列。"""
    ini_w, fin_w = load_weights(rows)
    event_w = final_event_weights(rows)

    def key_cell(label):
        if label == SEPARATOR:
            return {"cls": "function", "label": SEPARATOR, "action": "separator"}
        if label in ROW_FN:
            return {"cls": "function", "label": label, "action": ROW_FN[label]}
        is_initial = label in INITIALS
        return {
            "cls": "initial" if is_initial else "body",
            "label": label,
            "out": label,
            "weight": round((ini_w if is_initial else fin_w)[label], 1),
        }

    rows_out = [
        {"left": [key_cell(label) for label in left],
         "right": [key_cell(label) for label in right]}
        for left, right in FIXED_ROWS
    ]
    rows_out.append({"left": [], "right": [dict(c) for c in FN_KEYS]})
    keymap = {
        "schema": SCHEMA_ID,
        "encoding": "通用客拼，不打聲調；每鍵送出 out 字串",
        "separator": SEPARATOR,
        "rows": rows_out,
    }

    labels = [c["out"] for row in rows_out[:3] for side in ("left", "right")
              for c in row[side] if "out" in c]
    assert set(INITIALS).issubset(labels), "固定鍵盤缺少聲母"
    assert set(MANDATORY_FINALS).issubset(labels), "固定鍵盤缺少單元音"
    final_keys = set(MANDATORY_FINALS)
    spell_keys = final_keys | set(CODAS)
    dist = Counter()
    for f in FINALS:
        if f in ("m", "ng"):
            continue
        t = taps(f, spell_keys)
        assert t < 99, f"韻母 {f} 無法輸入"
        dist[t] += event_w.get(f, 0)
    syllable_total = sum(len(parse_pinyin(r[3]) or []) for r in rows if len(r) > 3)
    press_w = sum(n * taps(f, spell_keys) for f, n in event_w.items())
    keymap["finalKeys"] = sorted(final_keys)
    keymap["pressStats"] = {
        "avgFinalTaps": round(press_w / sum(event_w.values()), 3),
        "avgPerSyllable": round((syllable_total + press_w) / syllable_total, 3),
        "finalDist": {str(k): round(100 * v / sum(event_w.values()), 1) for k, v in sorted(dist.items())},
    }
    keymap["widths"] = dict(WIDE)
    keymap["gaps"] = {}
    keymap["cells"] = build_cells(keymap)
    return keymap


def q(text: str):
    """Trime 補丁裏的字串值。"""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'   # 換行寫成 \n（YAML 雙引號裏的真換行會變空格）


ROW_FN = {"⌫": "backspace"}
FN_WIDTHS = {"?123": 1.4, "，": 1, "客": 1.2, "梅惠客家話": 4.0, "。": 1, "換行": 1.4}
# 長按（鍵面上角小字，仿 Gboard）：第一排 1–9、zh 0；二三排常用符號；
LONG_CLICK = {**{k: str(i + 1) for i, k in enumerate(["sh", "s", "t", "l", "n", "ng", "m", "f", "v"])}, "zh": "0",
              "z": "@", "k": "!", "o": "#", "i": "$", "a": "&", "u": "-", "e": "+", "separator": "'/'",
              "ch": "(", "c": ")", "p": "~", "d": ":", "g": ";", "b": "?", "h": "、"}
# 長按彈出面板（仿 Gboard）：，＝左側符號一排；。＝下排常用標點、上排右側符號。
# 列表次序不是左到右：Trime 把第 1 項放在按住的鍵正上方（鬆手默認選它），之後按遠近右、左交替排，
# 每 8 項一排（引擎原本每排 5 項，patch_engine.sh 改成 8），第一排貼着鍵。
# 下面的次序在 411dp 寬手機上排出：，＝《 ＜ “ ‘ （ 「 『 【；
# 。＝下排 ％ ＿ ； ： 、 ！ …… ？（…… 在。正上方）、上排 】 』 」 ） ’ ” ＞ 》。
# 半形 % _ < > 經 Rime 會被標點規則換掉，所以用全形字。
POPUP = {
    "comma": ["“", "‘", "＜", "（", "《", "「", "『", "【"],
    "period": ["……", "？", "！", "、", "：", "；", "＿", "％",
               "＞", "》", "”", "’", "）", "」", "』", "】"],
}
# 定稿鍵寬（格，2026-12-05）：重點九鍵 n ng m／i a u／d g b 各 1.25 格（每排三個、上下大致成列），其餘 1 格；
# 每排 9.75 格等比縮放到滿寬。第二排只有 8 鍵，兩端各留半格居中；第三排兩端分隔鍵、⌫ 各 1 格。標籤一律居中。
# 客／普模式不用大寫，原 ⇧ 位改成分隔鍵 '。
WIDE = {k: 1.25 for k in ("n", "ng", "m", "i", "a", "u", "d", "g", "b")}
ROW_UNITS = 9.75
ROW_PAD = {1: 0.5}   # 第幾排（0 起）兩端各留多少格空白


def build_cells(keymap):
    """把固定鍵位轉成繪圖序列；右側分隔鍵補滿該列剩餘寬度。"""
    def cell(c):
        width = WIDE.get(c.get("out", c["label"]), 1.0)
        if "action" in c:
            return {"k": c["label"], "f": c["action"], "w": width, "rw": width, "t": "fn"}
        d = {"k": c["label"], "o": c["out"], "w": width, "rw": width,
             "t": "ini" if c.get("cls") == "initial" else "fin"}
        return d

    def scale(cells, target):
        total = sum(c["w"] for c in cells) or 1.0
        for c in cells:
            # 無條件捨去：四捨五入可能讓一排加起來超過 100，Trime 會把最後一鍵擠到下一排
            c["w"] = math.floor(c["w"] * target / total * 100) / 100

    out = []
    for row in keymap["rows"][:3]:
        cells = [cell(c) for side in ("left", "right") for c in row[side]]
        pad = ROW_PAD.get(len(out))
        if pad:
            cells = [{"g": True, "w": pad, "rw": pad}] + cells + [{"g": True, "w": pad, "rw": pad}]
        assert sum(c["rw"] for c in cells) == ROW_UNITS, f"主鍵列必須剛好 {ROW_UNITS} 格"
        scale(cells, 100.0)
        out.append(cells)
    fn = [{"k": c["label"], "f": c["action"], "w": FN_WIDTHS[c["label"]], "t": "fn"}
          for c in keymap["rows"][-1]["right"]]
    scale(fn, 100.0)
    out.append(fn)
    return out


# ── 腔調──────────────────────────────────────────────
# 詞庫、拼音表（prism）都只有一份：拼寫規則把各腔讀法全部收進來（derive），
# 再由 Lua 濾鏡按用戶設定只留合這個腔的候選、把注音改成這個腔。設定存在使用者目錄 meihui_accent.txt。
# 只有“一姨影讀 r”另開一個方案外殼 meihui_hakka_r（同一份拼音表、詞庫），因為鍵盤要換成 i/r 鍵。
# 豪韻系一等字的 au 在詞庫裏記成 ao（客拼本無 ao），由 Lua 按設定顯示成 au 或 o。
HAO = set((DATA / "hao_chars.txt").read_text(encoding="utf-8").splitlines()[1])
HAO -= set("島褒")   # 用戶 2026-12-19：島、煲、褒 無論什麼腔調 o／au 都能打（o 由 data/meixian_alt.tsv 另加）
HAO_KEEP_SINGLE = set("惱燥躁澡藻")   # 單字詞照讀 au
# 從母字（字、牆、集…）：梅惠讀 s 的，惠陽、惠東、大埔等讀 c。詞庫記作 sz…，按腔調設定 z 顯示 s／c
CONG = set((DATA / "cong_chars.txt").read_text(encoding="utf-8").splitlines()[1])
CONG_S = re.compile(r"^s(?!h)")
# 遇攝三等章知組（豬書樹…）、魚漁：惠陽塘邊讀 iu（豬 tsiu、書 siu、鼠 tsʰiu），魚 ngiu 是用戶補的。
# （音典惠陽土湖、澳頭、紫金潮沙、博羅泰美也有 iu，但都是閩南話：山 sua、天 tʰi，不算）
# 詞庫記作 zhyu chyu shyu ngyu；腔調設定 f＝1 讀 iu，u 照樣能打（轄字不確定，只是增量，用戶 2026-12-21）
YU3 = set((DATA / "yu3_chars.txt").read_text(encoding="utf-8").splitlines()[1])
YU3_NG = set("魚漁")
YU3_RE = re.compile(r"^(zh|ch|sh)u$")


# 四等 ee（2026-12-21 用戶）：大埔百候 æ（天 tʰæn、鳥 tæu、點 tæm、鐵 tʰæt）、詔安 ɛ（和 頭 tʰeu 的 e 對立），拼音一律打 ee。
# 轄字不齊（百候 片 pʰæn 而 邊 pien），用逐字字表 data/ee4_chars.txt；詞庫把介音 i 記作 w（天 twen），Lua 按設定 E 顯示 ee，原讀音照樣能打
EE4 = set((DATA / "ee4_chars.txt").read_text(encoding="utf-8").splitlines()[1])
EE4_RE = re.compile(r"^(ny|ng|[bpmfvdtnlzcsgkh])?i(e[nd]|au|a[mb])$")


# 無介音的（板 ban、限 han、八 bad）記作 x（bxan），ee 和原讀音都能打；字表 data/ee_a_chars.txt
EEA = set((DATA / "ee_a_chars.txt").read_text(encoding="utf-8").splitlines()[1])
EEA_RE = re.compile(r"^(ng|[bpmfvdtnlzcsgkh]|[zcs]h)?([ae](?:[nmdb]|u))$")


def mark_ee(ch, syl):
    m = EE4_RE.match(syl) if ch in EE4 else None
    if m:
        return (m.group(1) or "") + "w" + m.group(2)
    m = EEA_RE.match(syl) if ch in EEA else None
    return (m.group(1) or "") + "x" + m.group(2) if m else syl


def mark_yu(ch, syl):
    if ch in YU3 and YU3_RE.match(syl):
        return syl[:-1] + "yu"
    if ch in YU3_NG and syl == "ng":
        return "ngyu"
    return syl


def unmark_yu(syl):
    return "ng" if syl == "ngyu" else re.sub(r"^(zh|ch|sh)yu$", r"\1u", syl)
# 梗攝 d t l 聲母讀 ang 的（冷零另釘頂聽廳定）：豐順、大埔等讀 en。詞庫記作 aeng，按腔調設定 l 顯示 ang／en
# 只收音典有實際讀音為據的字（不按中古音類推：的敵迪各點都讀 it，不收）：
#   en：豐順、大埔、揭西、詔安、翁源讀 en／et；iang：惠州、河源、龍川、連平、博羅讀 iaŋ／iak（冷是二等，照讀 aŋ）
GENG_EN_IANG = set("瞪釘伶鈴拎廳聽頂訂零另定")   # 詞庫記作 aeng：ang／en／iang
GENG_EN = set("冷鼎爧")                          # aen：ang／en
GENG_RU_EN_IAG = set("曆瀝笛糴")                 # 入聲 aeg：ag／ed／iag
GENG_RU_EN = set("癧")                           # aed：ag／ed
# 泥母細音：梅惠讀 ngi，蕉嶺、大埔、豐順、揭西、惠州、河源讀 n（音典多數點讀 n 的才收）。詞庫記作 ny
NI_N = set("尼泥年寧黏粘拈撚紐膩尿釀念匿躡鑷捻娘聶你扭")
# 間眼（山攝開口二等見系）：多數點跟見（三四等）同韻（梅惠、大埔 ien，梅縣、蕉嶺 ian），惠州、五華、紫金、惠陽、深圳等讀 an。
# 詞庫記作 yen（gyen ngyen yen）。題目只是示例，整類都收：梅惠讀 (g k ng h 零)ien、廣州（含分韻撮要）讀 an 的字（2026-12-20 掃）；
# 閼、扤兩邊讀法不齊，不收。雁顏限莧梅惠本來就讀 an，不在此列
JIAN_AN = set("間閒眼晏慳澗奸姦艱揀簡柬諫菅覸")
JIAN_RE = re.compile(r"^(ng|[gkh])?ien$")
# 燒叫腰的精、幫組口語字：蕉嶺、平遠型（c=3／2）另能打 eu／ei（小 seu／sei、苗 meu／mei），豐順型沒有。詞庫記作 yau（syau myau）。
# 收平遠、蕉嶺、臺灣四縣、南四縣任一點讀 eu／ei 的宵韻字（範圍放寬，用戶 2026-12-20）；剖牡茂貿（侯韻）、彪滮（幽韻）不收；貓、錶是音典用簡體／錶字沒收，補上
XIAO_JB = set("貓錶噍妙嫖宵小廟憔描椒標樵消渺漂焦猋猫瓢瘭硝票秒笑肖苗蕉蕭薸藐誚逍銷霄鞘飆")
XIAO_JB_RE = re.compile(r"^[bpmzcs]iau$")
# 字表備注的又讀 an（間 gan、眼 ngan）、惠陽聲詞的 an 也併進 yen：字表有同聲母 ien 讀音的才併（閒 han＝閑，不併）
JIAN_AN_RE = re.compile(r"^(ng|[gkh])?an$")
JIAN_IEN = {(_r[1], re.sub(r"\d$", "", _r[2])) for _r in
            (l.split("\t") for l in (DATA / "meihui_char_table.tsv").read_text(encoding="utf-8").splitlines()[1:])
            if len(_r) >= 3 and _r[1] in JIAN_AN}


def mark_jian(ch, syl):
    if ch not in JIAN_AN:
        return syl
    if JIAN_RE.match(syl) or JIAN_AN_RE.match(syl) and (ch, syl[:-2] + "ien") in JIAN_IEN:
        return re.match(r"(ng|[gkh])?", syl).group(0) + "yen"
    return syl


def mark_geng(ch, syl):
    if re.match(r"^[dtl]ang$", syl):
        return syl[:-3] + ("aeng" if ch in GENG_EN_IANG else "aen" if ch in GENG_EN else "ang")
    if re.match(r"^[dtl]ag$", syl):
        return syl[:-2] + ("aeg" if ch in GENG_RU_EN_IAG else "aed" if ch in GENG_RU_EN else "ag")
    return syl
HAO_AU = re.compile(r"^(zh|ch|sh|ng|[bpmfvdtnlzcsgkh])?au$")
# 各點實有的兩讀（e／ai／iai、e／oi、oi／ioi、ui／iui、k／h），都能打，不用選腔調。末行隨 siui 是用戶補的，音典無
YD_ALT = {}
for _line in (DATA / "yindian_alt.tsv").read_text(encoding="utf-8").splitlines()[1:]:
    _ch, _syl, _alts = _line.split("\t")
    YD_ALT.setdefault((_ch, _syl), []).extend(_alts.split(" "))
# 音典讀音摺合成梅惠寫法後另加的打法（data/meixian_alt.tsv，有就讀：填 tien、你 n、乏 fad；用戶複判過）
_MX = DATA / "meixian_alt.tsv"
for _line in (_MX.read_text(encoding="utf-8").splitlines() if _MX.exists() else []):
    if _line.startswith("#"):
        continue
    _ch, _syl, _alts = _line.split("\t")
    YD_ALT.setdefault((_ch, _syl), []).extend(a for a in _alts.split(" ") if a not in YD_ALT.get((_ch, _syl), []))

# 三種輸入，鍵盤上“客／普／英”鍵輪換。
#   客＝本方案。鍵盤默認 26 鍵（r→ng，j q x→zh ch sh），設置裏可換薪典極速客鍵（oiaue 那套），
#       薪典極速客鍵另開方案外殼 meihui_hakka_k（同一份詞庫、拼音表），因為 Trime 按方案 ID 選鍵盤。
#   普＝meihui_putong：明月拼音詞庫、標準 26 鍵，候選旁注客拼（Lua 查 meihui_putong_note.txt）。
#   英＝西文 26 鍵（Trime 鍵盤 meihui_en，ascii_mode）。
# 一姨影讀 r 原本也開外殼 meihui_hakka_r，現在改存腔調設定 r（只影響注音顯示，i／r 兩種打法本來都收）。
SCHEMA_K = SCHEMA_ID + "_k"
SCHEMA_PT = "meihui_putong"
# 普客混打：客家話、明月兩個翻譯器一起出候選（26 鍵；r j q x 普通話照用，客家話當 ng zh ch sh）。
# 當“客”位的第三種鍵盤（設定 k＝2），和普客分離、薪典極速客鍵並列。
SCHEMA_MIX = "meihui_mix"
# 九宮格（設定 k＝3，2026-12-26 用戶）：數字鍵 2–9 打字母、1 分音節；拼音表另編一份（T9_ALGEBRA）
SCHEMA_T9 = SCHEMA_ID + "_9"
# 2026-12-26 用戶：鍵盤頁分兩層：上面選普客分離／普客混打（設定 K），下面選佈局（客家話 L：0 26 鍵、1 薪典極速客鍵、2 九宮格；
# 普通話 P：0 26 鍵、1 九宮格，只管普客分離時的“普”）。極速客鍵沒有普通話要的 r j q x w y，只配普客分離。
# 舊設定 k 照舊存（由 K、L 推出：0 分離 26、1 分離極速、2 混打 26、3 分離九宮格、4 混打九宮格），Lua 按它選方案。
SCHEMA_MIX9 = SCHEMA_MIX + "_9"
SCHEMA_PT9 = "meihui_putong_9"
# 打調號（設定 T＝1）：各種鍵盤另有帶調號鍵的版本 <方案>_t6、<方案>_t7（六調、七調陸河型鍵盤，設定 Y），
# 詞庫、拼音表和不帶調號鍵的一樣，只是 alphabet 多了調號。方案切換見 Lua state.schema。
HAKKA_BASES = [SCHEMA_ID, SCHEMA_K, SCHEMA_MIX, SCHEMA_T9, SCHEMA_MIX9]
TONE_KBS = (6, 7)
# 調號鍵送的快捷鍵：調類用八調號寫（1 2 3 5 6 7 8，6＝七調陽去）。Shift＋F 鍵別處沒用
TONE_CATS = ["1", "2", "3", "5", "6", "7", "8"]
TONE_CHORD = "Shift+F{n}"
TONE_CHORD_DOC = "Shift+F1…F8"
TONE_NAMES = {6: {"1": "陰平", "2": "陽平", "3": "上", "5": "去", "7": "陰入", "8": "陽入"},
              7: {"1": "陰平", "2": "陽平", "3": "上", "5": "陰去", "6": "陽去", "7": "陰入", "8": "陽入"}}
QU_FILE = "meihui_qu.txt"   # 七調陰去／陽去表（make_qu.py → data/qu_yinyang.tsv → dist）
# 腔調設置：一題一頁。(格子名, 問題, [(答案, 例字讀音, [(設定鍵, 值)…])])。
# 2026-12-20 用戶：選項不分主副標題，直接列格子名每個字的讀音（格子三個字就三個讀音、兩個字就兩個），例字讀音留空。
# 讀音按 Lua transform（其他題取默認）算，改規則後要重核；鬼雷水蕉嶺型、紫金型兩讀都能打，列該型代表讀法。
# 答案鍵送出各設定的快捷鍵（Lua 處理器收下存設定），再翻下一頁。題目次序可改，快捷鍵號不受影響。
ACCENT_QUESTIONS = [
    # s＝3（詩、四都讀 sii）：惠陽有這種口音，沒有 si zi ci，z c s 後的 i 一律讀 ii（用戶確認）。
    # 音典惠陽、惠陽塘邊兩點沒收“四”字（只有時 詩 死），查不到不等於沒有；別處可見汀州片龍巖梧宅 四 sɨ5、時 sɨ2
    ("詩四", "詩、四的讀音？", [("shi si", "", [("s", 0)]), ("si si", "", [("s", 1)]),
                                ("sii si", "", [("s", 2)]), ("sii sii", "", [("s", 3)])]),
    # 蕉嶺 im em ib eb → in en id ed，am ab 不變（和 ang ag 對立）；平遠、深圳橫崗 am ab 也變 ang ag
    ("三生心", "三、生、心的韻尾？", [("sam sang sim", "", [("m", 0)]),
                               ("sam sang sin", "", [("m", 2)]),
                               ("sang sang sin", "", [("m", 1)])]),
    ("老豪寶", "老、豪、寶的韻母？", [("lau hau bau", "", [("a", 0)]),
                                ("lo ho bo", "", [("a", 1)])]),
    # 零聲母 ien ied → ian iad（煙 ian、冤 ian、圓 ian、閱 iad）：梅縣、蕉嶺、豐順、平遠等；牙喉音那一半在“天見間”。兩題互不牽連
    ("煙冤圓", "煙、冤、圓的韻母？", [("ien ien ien", "", [("y", 0)]),
                                ("ian ian ian", "", [("y", 1)])]),
    # 天見間：ien ied 三個維度併一題，選項自己列全（用戶可單點某題，不能靠題序）。
    #   天（唇、舌、齒音後，t）：ien／en；見（g k ng h 後，三四等，n／h）：ien／ian／en；間（山攝開口二等見系，詞庫記作 yen，v）：跟見同韻／an。
    #   音典（mcpdict-bychar）：tien gien gien 大埔百候、揭西灰寨；tien gian gian 梅縣、蕉嶺、豐順、平遠（ȶan＝gian）；
    #   tien gien gan 紫金、揭西、興寧、五華、深圳橫崗、惠陽（1987 材料沒收間；見記 kian、天記 tʰian 是音位記法，實際 ien；
    #   同類的奸 kan、眼 ŋan、限 han）；ten gen gan 五華橫陂、惠陽塘邊、深圳、惠東大嶺、1860 新安。
    #   tien gian gan 刪了（2026-12-21 用戶：不存在）：原依據惠陽土湖是閩南話（天 tʰĩ、山 suã），不是客家話。
    #   天只在見讀 en 的點讀 en；豐順、惠陽記的 tian 是音位記法，實際沒有（用戶 2026-12-20）。五華水寨 片 pʰen 面 men、天 tʰien 不整齊，不另立
    ("天見間", "天、見、間的韻母？", [("tien gien gien", "", [("t", 0), ("n", 0), ("h", 0), ("v", 0)]),
                                ("tien gian gian", "", [("t", 0), ("n", 1), ("h", 0), ("v", 0)]),
                                ("tien gien gan", "", [("t", 0), ("n", 0), ("h", 0), ("v", 1)]),
                                ("ten gen gan", "", [("t", 1), ("n", 0), ("h", 1), ("v", 1)]),
                                ("ten gen gen", "", [("t", 1), ("n", 0), ("h", 1), ("v", 0)])]),
    # ten gen gen：陸河（見肩件 kɛn，間 kan／kɛn 兩讀，眼 ŋan，天 tʰɛn）。2026-12-21 用戶加。
    #   間類 g k h 後注 en、an 也能打；眼 ng 後注 an、ngen 也能打（Lua transform 的 jian）
    # 選 ten 的型 h、ng 後多半留 i（陸河 現 hiɛn、年 ȵiɛn；新安、橫陂 現 hien），塘邊、亞庇讀 hen、ŋen：
    #   h、ng 後注 hien ngien，hen ngen 也能打；g k 後一律 en
    # 香寫：曉母細音 hi。興寧、五華讀 ʃ，i 後接元音的 i 失落（香 ʃoŋ、曉 ʃau、休 ʃu、險 ʃam、現 ʃen；喜 ʃi、興 ʃin）；
    #   寫香不分（寧龍片、雩信片、粤北始興等）：心母 si、曉母 hi 都讀 ɕi，打 x，精組 zi ci 也讀 tɕ tɕʰ，打 j q。2026-12-21 用戶加
    ("香寫", "香、寫的讀音？", [("hiong sia", "", [("p", 0)]),
                              ("shong sia", "", [("p", 1)]),
                              ("xiong xia", "", [("p", 2)])]),
    # 四等讀 ee：大埔百候（端組：天田電點甜年念貼跌跳條鳥料）、詔安（再加肩嫌蓮等），字表見 EE4；百候二等也有（板 pæn、八 pæt、限 hæn、咸 hæm、狹 hæp、瞎 hæt、一等 喊 hæm），字表見 EEA。選了原讀音照樣能打
    ("天鳥點", "天、鳥、點的韻母？", [("tien diau diam", "", [("E", 0)]),
                                ("teen deeu deem", "", [("E", 1)])]),
    # 深攝 im ib → iung iug：興寧（心 siuŋ、金 kiuŋ、音 ʒuŋ、急 kiuk、入 niuk；十 ʃuk）。zh ch sh 後 ung ug。2026-12-21 用戶加
    ("心金音", "心、金、音的韻母？", [("sim gim im", "", [("I", 0)]),
                                ("siung giung iung", "", [("I", 1)])]),
    # 遇攝三等章知組、魚：成系統讀 iu 的只有惠陽塘邊（豬珠主書薯鼠廚，音典沒收處）；音典惠陽土湖、澳頭、
    # 紫金潮沙、博羅泰美也有 iu，但都是閩南話，不算。例字只用塘邊實讀 iu 的豬書鼠（用戶 2026-12-21：按真實的來）。
    # 魚 ngiu 用戶補。轄字不確定，選了只是增量：u 照樣能打，注音照用戶打的。
    # 題目不放魚：有的點有 ziu ciu 而沒有 ngiu，選了 iu 順帶給魚漁加 ngiu 就好（用戶 2026-12-21）
    ("豬書鼠", "豬、書、鼠的韻母？", [("zhu shu chu", "", [("f", 0)]),
                                ("zhiu shiu chiu", "", [("f", 1)])]),
    # 戰善舌（山攝三等知章組，梅惠 zhen shen shed）：和有沒有 zh、見讀不讀 ian、煙讀不讀 ian 都不同步（音典 2026-12-21）：
    #   en：五華、紫金、興寧、豐順、東勢、新安；an：梅縣、蕉嶺、平遠、四縣（沒有 zh），揭西、灰寨、海陸、山口洋（有 zh）；
    #   ien：深圳橫崗（戰 tsien、設 siet）；ee：大埔百候（戰 tʃæn、舌 ʃæt），zhen 也能打。
    #   原先是“不分 zh 或選 gian 型就讀 an”，豐順、揭西、橫崗、大埔都配錯，2026-12-21 改成單獨一題（設定 Z）
    ("戰善舌", "戰、善、舌的韻母？", [("zhen shen shed", "", [("Z", 0)]),
                                ("zhan shan shad", "", [("Z", 1)]),
                                ("zhien shien shied", "", [("Z", 2)]),
                                ("zheen sheen sheed", "", [("Z", 3)])]),
    ("子詞思", "子、詞、思的韻母？", [("zii cii sii", "", [("i", 0)]),
                                ("zu cu su", "", [("i", 1)])]),
    # 唇音後 ui → i：梅縣、五華、平遠、蕉嶺、興寧、紫金（蓼坑除外）
    ("飛杯配", "飛、杯、配的韻母？", [("bui bui pui", "", [("u", 0)]),
                                ("bi bi pi", "", [("u", 1)])]),
    # 唇音以外的 ui：蕉嶺 d t n l z c zh 後多讀 i，s sh ch 後多讀 e（雷 li、追 zi、水 se、錘 tsʰe），不全整齊，ui i e 都能打；
    # 紫金烏石全讀 ei（鬼 kei、雷 lei、水 sei），打 e；紫金其他點讀 ui，所以紫金型 ui e 都能打。興寧只有舌、齒音讀 ei（雷 lei），鬼、追仍是 ui
    # 興寧型：d t n l z c s 後讀 ei，打 e（雷 lei、罪 tsʰei、碎 sei）；zh ch sh、g k 後仍是 ui（追 tʃui、水 ʃui、鬼 kui）
    # 只有 i（鬼 gi、雷 li、水 si）音典沒有，用戶說確實存在
    # 2026-12-20 用戶：鬼雷水留型名當輔助說明（兩讀都能打的型，讀音只列代表讀法）
    ("鬼雷水", "鬼、雷、水的韻母？", [("gui lui shui", "", [("x", 0)]),
                                ("gui li she", "蕉嶺型", [("x", 1)]),
                                ("gui le shui", "興寧型", [("x", 4)]),
                                ("ge le she", "紫金型", [("x", 2)]),
                                ("gi li shi", "", [("x", 3)])]),
    # 紫金、深圳、興寧：eu → iu
    ("頭狗猴", "頭、狗、猴的韻母？", [("teu geu heu", "", [("e", 0)]),
                                ("tei gei hei", "", [("e", 1)]),
                                ("tiu giu hiu", "", [("e", 2)])]),
    # 燒叫腰（宵韻，效攝三四等）：讀 eu 的範圍一層層擴（音典 mcpdict-bychar，只看梅惠小片）：
    #   shau giau iau 梅縣、五華、興寧、大埔；sheu giau ieu 豐順、東勢（只有 zh 組和零聲母）；
    #   sheu geu ieu 蕉嶺（再加見系：g k ng → eu，h 和零聲母 → ieu）；shei gei iei 平遠（曉 çiei＝hiei）。
    #   精、幫組只有部分口語字兩讀（小 sei／siau、苗 meu／miau、錶 pei≠表 piau），端、來各點都是 iau，不歸這題。
    #   選 eu／ei 的腔，原來的 au iau 也能打（用戶 2026-12-20），注音照用戶打的。c 值：1 豐順型、3 蕉嶺型、2 平遠型
    ("燒叫腰", "燒、叫、腰的韻母？", [("shau giau iau", "", [("c", 0)]),
                                ("sheu giau ieu", "", [("c", 1)]),
                                ("sheu geu ieu", "", [("c", 3)]),
                                ("shei gei iei", "", [("c", 2)])]),
    # 瓜光官（2026-12-21 用戶定：原瓜關耿、光官碗兩題併一題）：g k 後 ua ue → a e（g）、uo → o（o）、
    #   山攝合口 uon → uan（官 碗 van，b）。音典（mcpdict-bychar）實有五型，選項列全：
    #   gua guong guon 梅縣、蕉嶺、平遠、陸河；gua gong gon 1860 新安（關 kuan 光 koŋ 官 kon）；
    #   ga gong gon 五華、紫金、惠陽塘邊、惠東大嶺、深圳橫崗、山口洋（關 kan 耿 ken）；
    #   gua guong guan 大埔百候、豐順、詔安官陂秀篆；gua gong guan 揭西、灰寨、詔安白葉霞葛、平和大溪。
    #   沒有丟 u 而留 uo／uan 的點。貴 gui、骨 gud 不變。河源、佗城、惠城、博羅不屬梅惠小片，不當依據（用戶 2026-12-20）
    ("瓜光官", "瓜、光、官的韻母？", [("gua guong guon", "", [("g", 0), ("o", 0), ("b", 0)]),
                                ("gua gong gon", "", [("g", 0), ("o", 1), ("b", 0)]),
                                ("ga gong gon", "", [("g", 1), ("o", 1), ("b", 0)]),
                                ("gua guong guan", "", [("g", 0), ("o", 0), ("b", 1)]),
                                ("gua gong guan", "", [("g", 0), ("o", 1), ("b", 1)])]),
    # 深圳、橫崗、惠陽塘邊、1860 新安：n 都讀 l
    ("泥來", "泥、來的聲母？", [("nai loi", "", [("d", 0)]),
                            ("lai loi", "", [("d", 1)])]),
    # 泥母：蕉嶺、大埔、豐順、揭西、惠州、河源讀 n；興寧連牛、人、二也讀 n
    ("年娘牛", "年、娘、牛的聲母？", [("ngien ngiong ngiu", "", [("w", 0)]),
                               ("nien niong ngiu", "", [("w", 1)]),
                               ("nien niong niu", "", [("w", 2)])]),
    # 從母：梅縣字 sii、牆 siong、集 sib；惠陽、大埔等讀 c
    ("字牆集", "字、牆、集的聲母？", [("sii siong sib", "", [("z", 0)]),
                               ("cii ciong cib", "", [("z", 1)])]),
    # 梗攝：豐順、大埔、揭西、翁源、詔安讀 en；惠州、河源、龍川、連平讀 iang（冷照讀 lang）
    ("冷釘聽", "冷、釘、聽的韻母？", [("lang dang tang", "", [("l", 0)]),
                               ("len den ten", "", [("l", 1)]),
                               ("lang diang tiang", "", [("l", 2)])]),
    ("一姨影", "一、姨、影的聲母？", [("id i iang", "", [("r", 0)]),
                               ("rid ri rang", "", [("r", 1)])]),
    # 知章組（梅惠 zh ch sh）後 im in ib id → iim iin iib iid：五華（深 tʃʰɿm、十 ʃɿp）、紫金龍窩（針 tʃʅm）、
    # 平遠（針 tsɿn）、臺灣四縣（深 tsʰɨm、身 sɨn、直 tsʰɨt）。精組（心 sim）不變。用戶 2026-12-20 加
    ("深身直", "深、身、直的韻母？", [("chim shin chid", "", [("q", 0)]),
                                ("chiim shiin chiid", "", [("q", 1)])]),
]
# 設定鍵：腔調各題＋r（一姨影的聲母）＋k（客家話鍵盤 0＝普客分離（26 鍵）、1＝薪典極速客鍵、2＝普客混打、3＝九宮格）
# T＝打調號（0 不打、1 打）、Y＝調類（0 六調、1 七調陸河型）、N＝調號寫法（0 八調號、1 順序號）；k＝3 九宮格
ACCENT_KEYS = ["s", "a", "m", "n", "y", "i", "u", "e", "c", "j", "r", "k", "z", "l",
               "t", "h", "x", "g", "o", "b", "w", "d", "v", "q", "f", "p", "E", "I", "Z", "T", "Y", "N", "K", "L", "P"]
# 次序就是快捷鍵號，只能往後加（已裝的鍵盤送的是舊號）
ACCENT_STEPS = [("s", 0), ("s", 1), ("s", 2), ("a", 0), ("a", 1), ("m", 0), ("m", 1), ("n", 0), ("n", 1),
                ("i", 0), ("i", 1), ("u", 0), ("u", 1), ("e", 0), ("e", 1), ("c", 0), ("c", 1), ("c", 2), ("j", 0), ("j", 1), ("j", 2),
                ("r", 0), ("r", 1), ("k", 0), ("k", 1), ("mode", "hakka"), ("mode", "putong"), ("y", 0), ("y", 1),
                ("k", 2), ("z", 0), ("z", 1), ("l", 0), ("l", 1),
                ("m", 2), ("l", 2), ("e", 2), ("t", 0), ("t", 1), ("h", 0), ("h", 1), ("x", 0), ("x", 1),
                ("g", 0), ("g", 1), ("o", 0), ("o", 1), ("b", 0), ("b", 1), ("w", 0), ("w", 1), ("w", 2), ("d", 0), ("d", 1), ("x", 2), ("x", 3), ("x", 4), ("s", 3),
                ("v", 0), ("v", 1), ("q", 0), ("q", 1), ("c", 3), ("f", 0), ("f", 1),
                ("p", 0), ("p", 1), ("p", 2), ("E", 0), ("E", 1), ("I", 0), ("I", 1),
                ("Z", 0), ("Z", 1), ("Z", 2), ("Z", 3),
                ("T", 0), ("T", 1), ("Y", 0), ("Y", 1), ("N", 0), ("N", 1), ("k", 3),
                ("K", 0), ("K", 1), ("L", 0), ("L", 1), ("L", 2), ("P", 0), ("P", 1)]
CHORD_MODS = ["Control+Shift", "Control+Alt", "Shift+Alt", "Control+Shift+Alt"]
# 滑行輸入（引擎補丁 Kewen.java）送音節前先送這個鍵，Lua 收到就補分隔符；腔調快捷鍵的 Control+Alt＋字母從 a 往後用，別用到 z
GLIDE_CHORD = "Control+Alt+z"
# 第 49–73 個用 Control+Alt+a…y（z 是滑行輸入），第 74 個起用 Alt+F1–F12（2026-12-21 字母用完），
# 再往後 Shift+F9–F12（Shift+F1–F8 是調號鍵）、Control+F1–F12（2026-12-26）
assert len(ACCENT_STEPS) <= 48 + 25 + 12 + 4 + 12, "腔調快捷鍵用完了：Control+F12 之後要另想送法"


def accent_chord(key, val):
    """前 48 個用 F1–F12，之後用 Control+Alt＋字母（小鍵盤 KP_0、帶 Shift 的字母，模擬器上試過都收不到）。"""
    n = ACCENT_STEPS.index((key, val))
    if n < 48:
        return f"{CHORD_MODS[n // 12]}+F{n % 12 + 1}"
    n -= 48
    if n < 25:
        return f"Control+Alt+{chr(ord('a') + n)}"   # 不能帶 Shift：帶了 Trime 送大寫字母，對不上
    n -= 25
    if n < 12:
        return f"Alt+F{n + 1}"
    n -= 12
    if n < 4:
        return f"Shift+F{n + 9}"
    return f"Control+F{n - 4 + 1}"


# 從來都兩讀的字：另加讀音（含這些字的詞也各出一份）
E_AI = {"雞": "ge", "個": "ge", "个": "ge", "替": "te", "剃": "te", "睇": "te", "篩": "ce"}


def extra_readings(ch: str, syl: str):
    out = []
    if ch == "飛" and syl == "bui":
        out.append("fui")
    # 梅惠讀 e，五華、興寧、惠陽、紫金、深圳讀 ai（音典）
    if syl == E_AI.get(ch):
        out.append(syl[:-1] + "ai")
    # 研：梅縣、五華、紫金、揭西、興寧等 ŋan；大埔百候、東勢、詔安、亞庇 ŋien，四縣兩讀（音典）。ngien 也能打，跟着天見間題變 ngian、ngen
    if ch == "研" and syl == "ngan":
        out.append("ngien")
    if ch == "硯" and syl == "ngan":   # 硯 ien（音典各點 ien／ian，2026-12-21 用戶加）
        out.append("ien")
    out += [mark_yu(ch, a) for a in YD_ALT.get((ch, unmark_yu(syl)), []) if mark_yu(ch, a) not in out]
    return out


def mark_hao(word: str, code: str):
    syls = code.split(" ")
    if len(word) != len(syls) or (len(word) == 1 and word in HAO_KEEP_SINGLE):
        return code
    keep = {i + 1 for i in range(len(word) - 1) if word[i:i + 2] == "愛好"}   # 愛好的好照讀 au
    syls = [syl[:-2] + "ao" if ch in HAO and i not in keep and HAO_AU.match(syl) else syl
            for i, (ch, syl) in enumerate(zip(word, syls))]
    syls = [mark_geng(ch, syl) for ch, syl in zip(word, syls)]
    syls = ["ny" + syl[2:] if ch in NI_N and syl.startswith("ngi") else syl for ch, syl in zip(word, syls)]
    syls = [mark_jian(ch, syl) for ch, syl in zip(word, syls)]
    syls = [syl[0] + "yau" if ch in XIAO_JB and XIAO_JB_RE.match(syl) else syl for ch, syl in zip(word, syls)]
    syls = [mark_yu(ch, syl) for ch, syl in zip(word, syls)]
    syls = [mark_ee(ch, syl) for ch, syl in zip(word, syls)]
    return " ".join("sz" + syl[1:] if ch in CONG and CONG_S.match(syl) else syl for ch, syl in zip(word, syls))


def extra_codes(word: str, code: str):
    syls = code.split(" ")
    if len(word) != len(syls):
        return [code]
    opts = [[syl] + extra_readings(ch, syl) for ch, syl in zip(word, syls)]
    return [" ".join(c) for c in itertools.product(*opts)]


def alt_weight(weight):
    """另加讀音（非字表、詞表默認音）：排在後面，詞頻壓到很低（除 1000），彼此仍按原頻排。"""
    return max(round(weight / 1000, 3), 0.001)


def apply_user_drop(marked, single_only=False, base_keys=frozenset()):
    """去掉 USER_DROP 的字音。單字：刪掉，該字剩下的最高打法補回原權重。
    詞：換成指定讀音（犂耙 li pa → lai pa），和原有的同碼取大。"""
    out, lost = Counter(), {}
    for (word, code), w in marked.items():
        syls = code.split(" ")
        if len(syls) != len(word) or not any(syl in USER_DROP.get(ch, {}) for ch, syl in zip(word, syls)):
            out[(word, code)] = max(out[(word, code)], w)
        elif len(word) == 1:
            lost[word] = max(lost.get(word, 0), w)
        elif single_only:   # 站上詞：站上自己的讀音（篩酒 sai ziu）留着，另加的又讀打法（篩子 cai zii）去掉
            if (word, code) in base_keys:
                out[(word, code)] = max(out[(word, code)], w)
        else:
            new = " ".join(USER_DROP.get(ch, {}).get(syl, syl) for ch, syl in zip(word, syls))
            out[(word, new)] = max(out[(word, new)], w)
    for word, w in lost.items():
        keys = [k for k in out if k[0] == word]
        if keys:
            best = max(keys, key=lambda k: out[k])
            out[best] = max(out[best], w)
    return out


# 用戶加的常用詞（2026-12-20）：(字, 打法, 要排在哪些詞碼之後)；詞頻取那幾個裏最低的八成。
USER_COMMON = [
    ("邇", "le", [("了", "le"), ("裏", "le")]),    # le2 這
    ("遐", "gai", [("箇", "gai")]),                # gai2 那
    # 2026-12-21 用戶：ng／n 打出 嗯、恩；hng／hm 打出 哼
    ("嗯", "ng", [("五", "ng")]),
    # 恩 ng 2026-12-25 撤：最新字表 恩 只有 en1
    ("哼", "hng", [("哼", "hen")]),
    ("哼", "hm", [("哼", "hen")]),
    # 2026-12-21 用戶：佷 hen 第二人稱代詞（明顯少於“你”，排很後面一位）；𠹵 an 明顯次於咹。第四項＝取比較對象詞頻的幾成（默認八成）
    ("佷", "hen", [("很", "hen")], 0.3),
    ("𠹵", "an", [("咹", "an")], 0.3),
]


# 數詞（2026-12-28 用戶：數字詞頻太低）：全由數字組成的詞，兩字的至少 LEVEL_WEIGHT[4]、三四字的至少 LEVEL_WEIGHT[3]，
# 原詞頻的一成加在底數上保留先後；同詞的各打法按原比例一起抬（又讀照樣在後）。
NUMERAL_CHARS = set("一二三四五六七八九十百千萬兩零廿卅")
NUMERAL_FLOOR = {2: LEVEL_WEIGHT[4], 3: LEVEL_WEIGHT[3], 4: LEVEL_WEIGHT[3]}

# 只打聲母的兩字詞（2026-12-28 用戶：ss zz cc xx 等憑常識排）：按這裏的先後排在該簡拼所有候選前面。
# s 也簡拼 sh、z 簡拼 zh、c 簡拼 ch（字 sz 也算 c）；x＝sh 開頭。一詞的權重是全局的，同一詞別放進兩個簡拼
# （sh+sh 的詞歸 xx，ss 不列，否則 xx 的排法會被 ss 的大權重打亂）。
ABBREV_TOP = {
    "ss": "數字 三十 先生 四十 十三 十四 首先 信息 小心 相信 細細 消息 事實 小時 三四 三歲 四歲 十歲 鎖匙 洗身 傞傞 洗衫 "
          "新手 思想 生水".split(),   # 數字 排第一（2026-12-28 用戶：打 ss 數字要在前面）
    "zz": "真正 這種 最終 隻隻 真真 總之 組織 姐姐 整整 早早 種子 桌子 豬仔 竹仔 這隻 製作 作者 主張 指正 追蹤 執着 終止".split(),
    "cc": "清楚 謝謝 齊齊 七千 初七 親戚 從此 自從 就在 賺錢 初次 坐車 車站 從前 出錢 尺寸 親自 層次 漸漸 匆匆 炒菜 "
          "全程 千千 七七 出錯 深深 重重 長長".split(),
    "xx": "時常 常常 身上 城市 嘗試 試試 說說 收拾 順手 手上 上手 叔叔 受傷 誠實 熟手 手術 上市 食水 燒水 濕水 實施 時尚 "
          "常識 時時 上述 水手 世上 樹上".split(),
}


def abbrev_hit(code: str, abbr: str):
    """詞碼（不帶調、詞庫內部寫法）能否用這串聲母簡拼打出。"""
    syls = code.split()
    if len(syls) != len(abbr):
        return False
    full = {"x": ("sh",), "j": ("zh",), "q": ("ch",), "c": ("c", "sz")}
    return all(y.startswith(full.get(a, (a,))) for y, a in zip(syls, abbr))


def boost_words(tables):
    """數詞保底、ABBREV_TOP 排先後。改 tables 裏的權重（同詞各打法按比例縮放）。"""
    def scale(word, ok, target):
        keys = [(t, k) for t in tables for k in t if k[0] == word and ok(k[1])]
        top = max((t[k] for t, k in keys), default=0)
        if top <= 0 or target <= top:
            return False
        for t, k in keys:
            t[k] = round(t[k] * target / top, 1)
        return True
    words = {k[0] for t in tables for k in t}
    for word in words:
        if len(word) in NUMERAL_FLOOR and set(word) <= NUMERAL_CHARS:
            top = max(t.get(k, 0) for t in tables for k in t if k[0] == word)
            scale(word, lambda c: True, NUMERAL_FLOOR[len(word)] + top / 10)
    for abbr, order in ABBREV_TOP.items():
        base = max(w for t in tables for (wd, c), w in t.items() if abbrev_hit(c, abbr))
        n = len(order)
        for i, word in enumerate(order):
            if not scale(word, lambda c: abbrev_hit(c, abbr), base * (1.2 + 0.5 * (n - i) / n)):
                assert any(k[0] == word and abbrev_hit(k[1], abbr) for t in tables for k in t), f"ABBREV_TOP {abbr}：沒有 {word}"


# 用字偏好（2026-12-20 用戶）：(不偏好, 偏好)。
VARIANT_PREFER = [("爲", "為"), ("喫", "吃"), ("衛", "衞")]


def prefer_form(word: str):
    for bad, good in VARIANT_PREFER:
        word = word.replace(bad, good)
    return word


# 站上記同化音的字：本音照樣能打，而且和記錄的音同權重（不是又讀）。
# 2026-12-19 用戶：mhe 要打出毋係（站上 毋係 m me、箇毋係 ga m me，係被毋同化成 me）。
ASSIM_FULL = {("係", "me"): "he"}


def assim_codes(word: str, code: str):
    syls = code.split(" ")
    if len(word) != len(syls):
        return []
    new = [ASSIM_FULL.get((ch, syl), syl) for ch, syl in zip(word, syls)]
    return [" ".join(new)] if new != syls else []


# 2026-12-20 用戶：子尾兼容 li、de 的打法；肚裏這類方位“裏”（站上記 le）兼容 e。“裏”另加的打法和原碼同權重，子尾 li、de 壓低（alt_weight）。
#   子尾怎麼認：梅州詞表裏不在詞首、讀 zii 的“子”都算（客家話詞），整詞 CEDICT 讀 zi3 的除外（男子）；明月、惠陽聲詞按 CC-CEDICT
#   普通話讀輕聲 zi5 的才算（桌子算，孔子、原子、男子不算）；詞典沒收整詞就找詞尾最長的收錄詞（一陣子→陣子）。
#   方位“裏”：讀 le 的（不在詞首）加 e、li；明月詞詞末讀 li 的“裏”（屋裏）加 le、e。
CEDICT_FILE = DATA / "cedict" / "cedict.txt"   # https://www.mdbg.net/chinese/export/cedict/（CC BY-SA 4.0，只在生成時用）
ZI_SUFFIX_ALTS = ["li", "de"]


def load_cedict_zi():
    """{(繁體詞, 位置): 該位置“子”是否讀輕聲}；同詞多讀時有一讀是輕聲就算。"""
    out = {}
    if not CEDICT_FILE.exists():
        raise SystemExit(f"缺 {CEDICT_FILE}：從 mdbg.net 下載 cedict_1_0_ts_utf-8_mdbg.txt.gz 解壓到這裏")
    for line in open(CEDICT_FILE, encoding="utf-8"):
        if line.startswith("#"):
            continue
        m = re.match(r"(\S+) \S+ \[([^\]]+)\]", line)
        if not m or "子" not in m.group(1)[1:]:
            continue
        word, syls = m.group(1), m.group(2).lower().split()
        if len(word) != len(syls):
            continue
        for i, ch in enumerate(word):
            if ch == "子" and i:
                out[(word, i)] = out.get((word, i), False) or syls[i] == "zi5"
    return out


CEDICT_ZI = None


def zi_is_suffix(word: str, i: int, hakka: bool):
    global CEDICT_ZI
    if CEDICT_ZI is None:
        CEDICT_ZI = load_cedict_zi()
    if hakka:   # 客家話詞：整詞在 CEDICT 讀 zi3 的（男子）不算，其餘都算（細妹子、學生子；不拿詞尾比，免得 生子 擋掉 學生子）
        return CEDICT_ZI.get((word, i), True)
    head = word[:i + 1]
    for start in range(i):   # 從最長的詞尾找起
        hit = CEDICT_ZI.get((head[start:], i - start))
        if hit is not None:
            return hit
    return False


def suffix_codes(word: str, code: str, hakka: bool):
    syls = code.split(" ")
    if len(word) != len(syls):
        return []
    opts, changed = [], False
    for i, (ch, syl) in enumerate(zip(word, syls)):
        o = [syl]
        if i and ch == "子" and syl == "zii" and zi_is_suffix(word, i, hakka):
            o += ZI_SUFFIX_ALTS
        elif i and ch == "裏" and syl == "le":
            o += ["e", "li"]
        elif not hakka and i and i == len(word) - 1 and ch == "裏" and syl == "li":
            o += ["le", "e"]
        changed |= len(o) > 1
        opts.append([(x, ch == "子" and x != syl) for x in o])
    if not changed:
        return []
    return [(" ".join(x for x, _ in c), any(z for _, z in c)) for c in itertools.product(*opts)][1:]


def mark_entries(entries, hakka=False):
    out = Counter()
    for (word, code), weight in entries.items():
        base = mark_hao(word, code)
        for c in extra_codes(word, base):
            key = (word, c)
            out[key] = max(out[key], weight if c == base else alt_weight(weight))
        for c in assim_codes(word, base):
            out[(word, c)] = max(out[(word, c)], weight)
        for c, zi_alt in suffix_codes(word, base, hakka):   # 子尾 li、de 只當兼容打法，壓低，免得 屋子 頂掉 屋裏（vug li）
            out[(word, c)] = max(out[(word, c)], alt_weight(weight) if zi_alt else weight)
        for c in [*extra_codes(word, base), *assim_codes(word, base), *(c for c, _ in suffix_codes(word, base, hakka))]:
            ORIGIN.setdefault((word, c), (word, code))   # 查聲調用（tone_code）
    return out


# 拼音表：各腔讀法都能打（Lua 再按設定篩）
ACCENT_ALGEBRA = """    - xform/[0-9]+$//
    # 四等 ee（詞庫把介音 i 記作 w：天 twen）：ee 和原讀音都能打（Lua 按腔調設定 E 篩）
    - derive/we([nd])$/ee$1/
    - derive/wau$/eeu/
    - derive/wa([mb])$/ee$1/
    - xform/w/i/
    - derive/x[ae]([nmdbu])$/ee$1/
    - xform/x//
    # 遇攝三等章知組、魚（詞庫記作 zhyu chyu shyu ngyu）：u、iu 都能打（Lua 按腔調設定 f 篩）
    - derive/^([zcs]h|ng)yu$/$1iu/
    - xform/^([zcs]h)yu$/$1u/
    - xform/^ngyu$/ng/
    # 從母字（詞庫記作 sz）：s、c 都能打（Lua 按腔調設定 z 篩）
    - derive/^sz/c/
    - xform/^sz/s/
    # 梗攝冷釘聽（詞庫記作 aeng aen，入聲 aeg aed）：ang／en／iang 都能打（Lua 按腔調設定 l 篩）
    - derive/aeng$/en/
    - derive/aeng$/iang/
    - xform/aeng$/ang/
    - derive/aen$/en/
    - xform/aen$/ang/
    - derive/aeg$/ed/
    - derive/aeg$/iag/
    - xform/aeg$/ag/
    - derive/aed$/ed/
    - xform/aed$/ag/
    # 泥母（詞庫記作 ny）：ng、n 都能打；興寧 ngi 都讀 ni
    - derive/^ny/n/
    - xform/^ny/ng/
    - derive/^ngi/ni/
    # 香寫（設定 p）：hi → sh（興寧、五華：後接元音的 i 去掉）；寫香不分：si hi → xi，zi ci → ji qi
    - derive/^hi([aoeu])/sh$1/
    - derive/^hi([mnbd]?)$/shi$1/
    - derive/^[sh]i/xi/
    - derive/^zi/ji/
    - derive/^ci/qi/
    # 間眼（詞庫記作 yen）：an 和 ien 都能打（Lua 按腔調設定 v 篩）；ien 再經下面肩年煙等規則（ian、en）
    - derive/^(ng|[gkh])?yen$/$1an/
    # 燒叫腰的精、幫組口語字（詞庫記作 yau）：iau 之外 eu／ei 也能打（Lua 按設定 c 篩）
    - derive/^([bpmzcs])yau$/$1eu/
    - derive/^([bpmzcs])yau$/$1ei/
    - xform/^([bpmzcs])yau$/$1iau/
    - xform/^(ng|[gkh])?yen$/$1ien/
    # 南＝藍：n → l
    - derive/^n([^g])/l$1/
    # 官管碗：guon fon von → guan fan van（先換，再去 u）
    - derive/^([gk]u|[fv])on$/$1an/
    # 瓜關耿、光管郭：g k 後的 ua ue／uo → a e／o
    - derive/^([gk])u([aoe])/$1$2/
    # 瓦玩：ng 後的 ua ue uo 也能打 a e o（用戶 2026-12-19：任何腔調兩種都能打）
    - derive/^ngu([aoe])/ng$1/
    # 朝超燒：zh ch sh 後的 au → eu／ei（豪韻記作 ao，不動）
    - derive/^([zcs]h)au$/$1eu/
    - derive/^([zcs]h)au$/$1ei/
    # 燒叫腰：g k ng 後的 iau → eu／ei，h 和零聲母後的 iau → ieu／iei
    - derive/^(g|k|ng)iau$/$1eu/
    - derive/^(g|k|ng)iau$/$1ei/
    - derive/^(h?)iau$/$1ieu/
    - derive/^(h?)iau$/$1iei/
    # 心金音（設定 I）：im ib → iung iug，zh ch sh 後 ung ug（興寧）
    - derive/^([zcs]h)im$/$1ung/
    - derive/^([zcs]h)ib$/$1ug/
    - derive/^(ng|[bpmfvdtnlzcsgkhjqx])?im$/$1iung/
    - derive/^(ng|[bpmfvdtnlzcsgkhjqx])?ib$/$1iug/
    # 深身直：zh ch sh 後的 im in ib id → iim iin iib iid（先換，z c s 併過去的也有）
    - derive/^([zcs]h)i([mnbd])$/$1ii$2/
    # 詩＝西（zhi→zi）、詩＝師（zhi→zii）、zh ch sh → z c s
    - derive/^([zcs])hi$/$1i/
    - derive/^([zcs])hi$/$1ii/
    - derive/^([zcs])h/$1/
    # 詩＝四＝sii：z c s 後的 i 也讀 ii（Lua 按腔調設定 s＝3 才放行）
    - derive/^([zcs])i$/$1ii/
    # 豪韻字（詞庫記作 ao）：au／o
    - derive/ao$/o/
    - xform/ao$/au/
    # 三＝生：am ab → ang ag，im em ib eb → in en id ed
    - derive/am$/ang/
    - derive/ab$/ag/
    - derive/([ie])m$/$1n/
    - derive/([ie])b$/$1d/
    # 肩年煙：牙喉音 g k ng h 和零聲母後的 ien ied → ian iad（冤圓緣：可以只有零聲母變）；
    # 唇音 b p m f、舌尖音 d t n l、齒音 z c s 後不變（bien dien lien zien sien、bied zied 照讀 ie）
    - derive/^(ng|[gkh])?ien$/$1ian/
    - derive/^(ng|[gkh])?ied$/$1iad/
    # 戰善舌：zh ch sh 後的 en ed → an ad／ien ied／een eed（Lua 按設定 Z 篩）
    - derive/^([zcs])he([nd])$/$1ha$2/
    - derive/^([zcs])he([nd])$/$1a$2/
    - derive/^([zcs])he([nd])$/$1hie$2/
    - derive/^([zcs])he([nd])$/$1ie$2/
    - derive/^([zcs])he([nd])$/$1hee$2/
    - derive/^([zcs])he([nd])$/$1ee$2/
    # 天錢雪：ien ied → en ed（零聲母、ng 不變）
    - derive/^([bpmfvdtnlzcsgkhjqx]h?)ie([nd])$/$1e$2/
    # 年月熱：ng 後 ien ied → en ed（塘邊、大嶺 年 ŋen；只是能打）
    - derive/^ngie([nd])$/nge$1/
    # 子詞思：ii → u
    - derive/ii$/u/
    # 飛杯配：b p m f v 後的 ui → i
    - derive/^([bpmfv])ui$/$1i/
    # 鬼雷水：蕉嶺舌、齒音後 ui → i，s sh 後 → e；紫金烏石唇音以外的 ui → e（ei）
    - derive/^([dtnlzcsgkh]h?|ng)ui$/$1e/
    - derive/^([dtnlzcsgkh]h?|ng)ui$/$1i/
    - derive/^([dtnlzc]h?)ui$/$1i/
    - derive/^(sh?)ui$/$1e/
    # 頭狗：eu → ei；讀 eu 的也可寫 ieu
    - derive/(^|[^i])eu$/$1ei/
    - derive/(^|[^i])eu$/$1ieu/
    - derive/(^|[^i])eu$/$1iu/
    # 一姨影讀 r：ia → ra、i → ri（腔調設定 r＝1 時 Lua 才放行、注音顯示 r）
    - derive/^i([aeo])/r$1/
    - derive/^i/ri/
    # 魚（自成音節的 ng）都能打 n
    - derive/^ng$/n/
    # 單打 z／c／s 即 zii／cii／sii。要寫成 abbrev（2026-12-28）：寫 derive 的話 s 成了完整拼寫，librime 就不再拿
    # s 當簡拼，ss 只出 事事 絲絲、打不出 三十 先生。單打 s 先出 sii 的字靠 Lua 濾鏡。keep_tone 不管 abbrev，調號自己帶
    - abbrev/^([zcs])ii([0-9]?)$/$1$2/
    # 26 鍵：r 打 ng，j q x 打 zh ch sh。鍵送的是原字母，回車提交原始輸入＝英文（right 照樣是 right）
    - derive/^ng/r/
    - derive/^zh/j/
    - derive/^ch/q/
    - derive/^sh/x/
    # 韻尾 ng 也打 r：xor＝shong、dor＝dong、iur＝iung
    - derive/(.)ng$/$1r/
    # 簡拼：打聲母頭一個字母（zh ch sh 也可打兩個）就出候選；Lua 濾鏡同樣認
    - abbrev/^([a-z]).+$/$1/
    - abbrev/^([zcs]h).+$/$1/"""

# ── 調號、九宮格（2026-12-26 用戶）──
# 調號可打可不打：上面各條以 $ 結尾的規則都改成把音節末的調號帶着走（([0-9]?)$），最後再派生不帶調的。
# 調號有三套寫法（設置 Y 調類：0 六調、1 七調陸河型；N 寫法：0 八調號、1 順序號）：
#   八調號 1 2 3 5 7 8（七調陽去 6）；六調順序號 1 2 3 4 5 6；七調順序號 1 2 3 4（陰去）5（陽去）6 7。
# 詞庫碼只有梅惠八調號（開尾只帶 1 2 3 5 0，入聲只帶 7 8），所以各套寫法都派生進拼音表，Lua 按設置篩。
TONE_ALT_RULES = """    # 調號：八調號之外，順序號（去 4、陰入 5／6、陽入 6／7）、七調陽去 6 也收（Lua 按設置 Y N 篩）
    - derive/5$/4/
    - derive/5$/6/
    - derive/7$/5/
    - derive/7$/6/
    - derive/8$/6/
    - derive/8$/7/
    # 調號可打可不打
    - derive/[0-9]$//"""
# 九宮格的調號鍵送 a–i（調號 0–8），和 2–9 的字母鍵分開
T9_KEYS = "22233344455566677778889999"
T9_TONE_MARK = "abcdefghi"


def keep_tone(rules):
    """拼寫規則改成帶着調號走：以 $ 結尾的規則多抓一組 ([0-9]?) 接回去；去調那條刪掉。"""
    out = []
    for line in rules.splitlines():
        s = line.strip()
        if s.startswith("- ") and not s.startswith("- abbrev/"):
            op, pat, rep, *rest = s[2:].split("/")
            if op == "xform" and pat == "[0-9]+$":
                continue
            if pat.endswith("$"):
                n = re.compile(pat).groups
                pat, rep = pat[:-1] + "([0-9]?)$", rep + f"${n + 1}"
            pat = pat.replace("[^g]", "[^g0-9]")   # 南＝藍 ^n([^g])：別把 n5 的調號當韻母
            line = line[:line.index("- ")] + "- " + "/".join([op, pat, rep, *rest])
        out.append(line)
    return "\n".join(out)


def drop_sections(rules, heads):
    """刪掉以這些註釋開頭的整段規則（到下一條註釋為止）。"""
    out, skip = [], False
    for line in rules.splitlines():
        if line.strip().startswith("#"):
            skip = any(h in line for h in heads)
        if not skip:
            out.append(line)
    return "\n".join(out)


# 26 鍵、極速客鍵、混打共用的拼音表（帶調號、可不打）
TONED_ALGEBRA = keep_tone(ACCENT_ALGEBRA) + "\n" + TONE_ALT_RULES
# 九宮格：不要 26 鍵的 r j q x 代打、韻尾 r（數字鍵上只會多出撞碼）；調號先換成大寫佔位，字母換數字，佔位再換成 a–i
T9_ALGEBRA = (keep_tone(drop_sections(ACCENT_ALGEBRA, ("26 鍵：", "韻尾 ng 也打 r"))) + "\n" + TONE_ALT_RULES + "\n"
              + "    # 九宮格：字母換成 2–9，調號換成 a–i（調號鍵送的字母）\n"
              + "".join(f"    - xform/{d}$/{chr(65 + d)}/\n" for d in range(9))
              + f"    - xlit/abcdefghijklmnopqrstuvwxyz/{T9_KEYS}/\n"
              + "\n".join(f"    - xform/{chr(65 + d)}$/{T9_TONE_MARK[d]}/" for d in range(9)))


def lua_val(v):
    return f'"{v}"' if isinstance(v, str) else str(v)


def zcs_lua_table():
    """單字 zii cii sii 讀音（帶調，取詞頻最高的一條），按詞頻排：{z = {{"做", "zii5"}, …}, …}，給濾鏡單打 z c s 用。"""
    best = {}
    for f in sorted(DIST.glob("meihui_hakka_*.dict.yaml")):
        for line in f.read_text(encoding="utf-8").splitlines():
            p = line.split("\t")
            if len(p) < 3 or len(p[0]) != 1 or not re.fullmatch(r"(sz|[zcs])ii[0-9]", p[1]):
                continue
            w = float(p[2] or 0)
            for letter in (("s", "c") if p[1].startswith("sz") else (p[1][0],)):
                k = (letter, p[0])
                if k not in best or w > best[k][0]:
                    best[k] = (w, p[1])
    assert best, "詞庫還沒寫出，zcs_lua_table 要在 write_dict 之後"
    out = []
    for letter in "zcs":
        items = sorted(((ch, v) for (l, ch), v in best.items() if l == letter), key=lambda x: (-x[1][0], x[0]))
        out.append(f"  {letter} = {{" + ", ".join(f'{{"{ch}", "{c}"}}' for ch, (w, c) in items) + "}")
    return "{\n" + ",\n".join(out) + "\n}"


def write_lua():
    (DIST / "lua").mkdir(exist_ok=True)
    chords = ",\n".join(f'  {{"{accent_chord(k, v)}", "{k}", {lua_val(v)}}}' for k, v in ACCENT_STEPS)
    (DIST / "lua" / "meihui_accent_state.lua").write_text(f"""-- 梅惠客拼設定（腔調、r、鍵盤）：存使用者目錄 meihui_accent.txt；梅惠音→本腔讀音的換算也在這裏。由 gen.py 生成。
local M = {{}}
local KEYS = {{{", ".join(f'"{k}"' for k in ACCENT_KEYS)}}}
M.CHORDS = {{
{chords}
}}
M.HAKKA = {{[0] = "{SCHEMA_ID}", [1] = "{SCHEMA_K}", [2] = "{SCHEMA_MIX}", [3] = "{SCHEMA_T9}", [4] = "{SCHEMA_MIX9}"}}
M.PUTONG = "{SCHEMA_PT}"
M.PUTONG9 = "{SCHEMA_PT9}"
-- k（方案）由 K（0 普客分離、1 普客混打）和 L（客家話佈局 0 26 鍵、1 薪典極速客鍵、2 九宮格）推出
local K_OF = {{[0] = {{[0] = 0, [1] = 1, [2] = 3}}, [1] = {{[0] = 2, [1] = 2, [2] = 4}}}}
local KL_OF = {{[0] = {{0, 0}}, [1] = {{0, 1}}, [2] = {{1, 0}}, [3] = {{0, 2}}, [4] = {{1, 2}}}}
function M.is_t9(k) return k == 3 or k == 4 end
function M.is_mix(k) return k == 2 or k == 4 end
-- 分離時按“普”切到的普通話方案（P＝1 九宮格）
function M.putong(o)
  o = o or M.get()
  return o.P == 1 and M.PUTONG9 or M.PUTONG
end
function M.is_putong(sid) return sid == M.PUTONG or sid == M.PUTONG9 end
-- 各客家話方案：k＝哪種鍵盤（3 九宮格），tone＝有調號鍵的版本是六調還是七調鍵盤
M.INFO = {{}}
for k, base in pairs(M.HAKKA) do
  M.INFO[base] = {{k = k}}
  for _, n in ipairs({{6, 7}}) do M.INFO[base .. "_t" .. n] = {{k = k, tone = n}} end
end
-- 調號鍵（{TONE_CHORD_DOC}）：送的是調類（八調號寫法），Lua 按設定換成用戶那套調號再接進輸入
M.TONE_CHORDS = {{{", ".join(f'{{"{TONE_CHORD.format(n=c)}", "{c}"}}' for c in TONE_CATS)}}}
M.T9 = "{T9_KEYS}"
M.T9_TONE = "{T9_TONE_MARK}"

-- 按設定該用的方案：k 鍵盤；T＝1 打調號，就用帶調號鍵的版本（Y＝1 七調鍵盤）
function M.schema(o)
  o = o or M.get()
  local base = M.HAKKA[o.k] or M.HAKKA[0]
  if o.T == 1 then return base .. "_t" .. (o.Y == 1 and 7 or 6) end
  return base
end

-- 調類（八調號寫法）→ 用戶打的調號。N＝1 順序號：六調 1 2 3 4 5 6，七調 1 2 3 4 5 6 7
local SEQ = {{[0] = {{["1"] = "1", ["2"] = "2", ["3"] = "3", ["5"] = "4", ["6"] = "4", ["7"] = "5", ["8"] = "6", ["0"] = "0"}},
             [1] = {{["1"] = "1", ["2"] = "2", ["3"] = "3", ["5"] = "4", ["6"] = "5", ["7"] = "6", ["8"] = "7", ["0"] = "0"}}}}
function M.tone_token(cat, o)
  if o.N == 1 then return SEQ[o.Y == 1 and 1 or 0][cat] end
  return cat
end

-- 七調（陸河型）去聲分陰陽：meihui_qu.txt（字<Tab>5／6／56，make_qu.py 按音典海陸片定），沒收的字 5、6 都認
local qu
function M.qu(ch)
  if not qu then
    qu = {{}}
    for _, dir in ipairs({{rime_api.get_user_data_dir(), rime_api.get_shared_data_dir()}}) do
      local f = io.open(dir .. "/{QU_FILE}", "r")
      if f then
        for line in f:lines() do
          local c, t = line:match("^([^\\t#]+)\\t(%d+)$")
          if c then qu[c] = t end
        end
        f:close()
        break
      end
    end
  end
  return qu[ch]
end

-- 某音節（詞庫碼的調 t，ch＝對應的字）可以打哪些調號、注音怎麼寫
function M.tones(t, ch, o)
  if t == nil or t == "" then return {{}}, "" end
  local cats = t
  if t == "5" and o.Y == 1 then cats = (ch and M.qu(ch)) or "56" end
  local toks, shown = {{}}, {{}}
  for c in cats:gmatch("%d") do
    local d = M.tone_token(c, o)
    if d then toks[d] = true; shown[#shown + 1] = d end
  end
  return toks, table.concat(shown, "/")
end

local function path()
  return rime_api.get_user_data_dir() .. "/meihui_accent.txt"
end

function M.load()
  local o = {{}}
  for _, k in ipairs(KEYS) do o[k] = 0 end
  local f = io.open(path(), "r")
  if f then
    local txt = f:read("*a")
    for k, v in txt:gmatch("(%a)=(%d)") do o[k] = tonumber(v) end
    -- 戰善舌（Z）2026-12-21 才有：原先不分 zh 或選 gian 型自動讀 an，舊設定照舊
    if not txt:find("Z=", 1, true) and (o.s > 0 or o.n == 1) then o.Z = 1 end
    -- 瓜光官併題（2026-12-21）：丟 u 的（ga）只有 gong gon 一型
    if o.g == 1 then o.o = 1; o.b = 0 end
    -- 鍵盤設定拆成 K、L（2026-12-26）：舊檔只有 k
    if not txt:find("K=", 1, true) then
      local kl = KL_OF[o.k] or KL_OF[0]
      o.K, o.L = kl[1], kl[2]
    end
    f:close()
  end
  M.opts = o
  -- 天見間 tien gian gan（n=1 v=1）2026-12-21 刪了（依據的惠陽土湖是閩南話）：選過的人這題重置成默認
  if o.n == 1 and o.v == 1 then
    for _, k in ipairs({{"t", "n", "h", "v"}}) do M.set(k, 0) end
  end
  return o
end

function M.get()
  return M.opts or M.load()
end

function M.set(k, v)
  local o = M.get()
  o[k] = v
  if k == "k" then   -- 舊快捷鍵直接給 k
    local kl = KL_OF[v] or KL_OF[0]
    o.K, o.L = kl[1], kl[2]
  elseif k == "L" and v == 1 then o.K = 0           -- 極速客鍵只配普客分離
  elseif k == "K" and v == 1 and o.L == 1 then o.L = 0 end
  o.k = K_OF[o.K == 1 and 1 or 0][o.L] or 0
  local f = io.open(path(), "w")
  if f then
    for _, kk in ipairs(KEYS) do f:write(kk .. "=" .. o[kk] .. "\\n") end
    f:close()
  end
end

-- 另外也能打的讀音併成一張表（字串、表、nil 都收，去重）
local function merge(...)
  local out, seen = {{}}, {{}}
  for i = 1, select("#", ...) do
    local v = select(i, ...)
    if type(v) == "string" then v = {{v}} end
    for _, s in ipairs(v or {{}}) do
      if not seen[s] then seen[s] = true; out[#out + 1] = s end
    end
  end
  if #out > 0 then return out end
end

-- 梅惠音（詞庫碼，豪韻記作 ao）→ 本腔讀音、另外也能打的讀音（表或 nil）
function M.transform(syl, o)
  local x = syl
  -- 四等 ee（詞庫把介音 i 記作 w）：選了 E 注 ee，原讀音也能打
  if x:find("w", 1, true) then
    local base = (x:gsub("w", "i"))
    if o.E ~= 1 then return M.transform(base, o) end
    local ee = (x:gsub("we([nd])$", "ee%1"):gsub("wau$", "eeu"):gsub("wa([mb])$", "ee%1"))
    local a, aa = M.transform(ee, o)
    local b, ba = M.transform(base, o)
    return a, merge(aa, b, ba)
  end
  -- 無介音的 ee（大埔百候 板 pæn、限 hæn，詞庫記作 bxan）
  if x:find("x", 1, true) then
    local base = (x:gsub("x", ""))
    if o.E ~= 1 then return M.transform(base, o) end
    local a, aa = M.transform((x:gsub("x[ae]([nmdbu])$", "ee%1")), o)
    local b, ba = M.transform(base, o)
    return a, merge(aa, b, ba)
  end
  -- 遇攝三等章知組、魚（詞庫記作 zhyu chyu shyu ngyu）：塘邊型（f＝1）讀 iu，u 也能打
  do
    local yu = x:match("^([zcs]h)yu$") or x:match("^(ng)yu$")
    if yu then
      local u = yu == "ng" and "ng" or yu .. "u"
      if o.f == 1 then
        local a, aa = M.transform(yu .. "iu", o)
        local b, ba = M.transform(u, o)
        return a, merge(aa, b, ba)
      end
      x = u
    end
  end
  -- ten gen gen 型（陸河：間 kan／kɛn 兩讀、眼 ŋan、天 tʰɛn）：g k h 和零聲母跟見讀 en，an 也能打；ng（眼）讀 an，ngen 也能打
  local jian
  if o.v == 0 and o.h == 1 and x:match("yen$") then
    local ini = x:match("^(%a-)yen$")
    if ini == "ng" then x, jian = "ngan", "ngen" else jian = ini .. "an" end
  end
  x = x:gsub("yen$", o.v == 1 and "an" or "ien")   -- 間眼：讀 an，或跟見同韻（再經下面肩年煙、見件結）
  x = x:gsub("^sz", o.z == 1 and "c" or "s")   -- 從母字（字、牆、集）
  -- 梗攝冷釘聽：aeng aeg 三讀，aen aed（冷鼎、癧）只有 ang／en
  x = x:gsub("aeng$", ({{[0] = "ang", "en", "iang"}})[o.l]):gsub("aeg$", ({{[0] = "ag", "ed", "iag"}})[o.l])
  x = x:gsub("aen$", o.l == 1 and "en" or "ang"):gsub("aed$", o.l == 1 and "ed" or "ag")
  x = x:gsub("^ny", o.w > 0 and "n" or "ng")                         -- 泥母：年 ngien／nien
  if o.w == 2 then x = x:gsub("^ngi", "ni") end                      -- 興寧：牛 niu
  -- 香寫（p）：1 興寧、五華 hi → sh（香 shong、休 shu、喜 shi）；2 寫香不分 si hi → xi，zi ci → ji qi
  if o.p == 1 then
    if x:match("^hi[aoeu]") then x = "sh" .. x:sub(3) elseif x:match("^hi") then x = "s" .. x end
  elseif o.p == 2 and not x:match("^[zcs]ii") then
    local c = x:match("^([zcsh])i")
    if c then x = ({{z = "j", c = "q", s = "x", h = "x"}})[c] .. x:sub(2) end
  end
  -- 心金音（I）：im ib → iung iug，zh ch sh 後 ung ug（興寧）
  if o.I == 1 then
    local ini, c = x:match("^(%a-)i([mb])$")
    if ini and not ini:match("[aeiou]") then
      local tail = c == "m" and "ng" or "g"
      x = ini:match("^[zcs]h$") and ini .. "u" .. tail or ini .. "iu" .. tail
    end
  end
  -- 南＝藍；年娘牛讀 n 的也跟着讀 l（2026-12-20 用戶：泥來不分，n 都變 l）
  if o.d == 1 and x:match("^n[^g]") then x = "l" .. x:sub(2) end
  if o.q == 1 then x = x:gsub("^([zcs]h)i([mnbd])$", "%1ii%2") end   -- 深身直：chiim shiin chiid（z c s 併過去照樣）
  local chao = x:match("^[zcs]hau$") ~= nil   -- 朝超燒（先記下，s 題會把 zh 併成 z）
  local zhen = x:match("^[zcs]he[nd]$") ~= nil -- 戰善舌（Z）：en、an、ien、ee
  if o.s == 1 then
    x = x:gsub("^([zcs])hi$", "%1i"):gsub("^([zcs])h", "%1")
  elseif o.s == 2 then
    x = x:gsub("^([zcs])hi$", "%1ii"):gsub("^([zcs])h", "%1")
  elseif o.s == 3 then   -- 詩、四都讀 sii
    x = x:gsub("^([zcs])hi$", "%1ii"):gsub("^([zcs])h", "%1"):gsub("^([zcs])i$", "%1ii")
  end
  x = x:gsub("ao$", o.a == 1 and "o" or "au")
  if o.m == 1 then
    x = x:gsub("am$", "ang"):gsub("ab$", "ag"):gsub("([ie])m$", "%1n"):gsub("([ie])b$", "%1d")
  elseif o.m == 2 then   -- 蕉嶺：am ab 和 ang ag 對立，但沒有 im em ib eb（歸入 in en id ed）
    x = x:gsub("([ie])m$", "%1n"):gsub("([ie])b$", "%1d")
  end
  -- 見（n）：牙喉音 g k ng h 後的 ien ied 變 ian iad；煙冤圓（y）：零聲母的。兩題各管各的；唇音、舌尖音、齒音後不變
  do
    local ini = x:match("^(%a-)ie[nd]$")
    if ini and (ini == "" and o.y == 1 or o.n == 1 and (ini == "ng" or ini:match("^[gkh]$"))) then
      x = x:sub(1, -3) .. "a" .. x:sub(-1)
    end
  end
  local zhee
  if zhen and o.Z > 0 then
    zhee = o.Z == 3 and x or nil   -- 大埔型：zhen 也能打
    x = x:sub(1, -3) .. ({{"a", "ie", "ee"}})[o.Z] .. x:sub(-1)
  end
  -- 天錢雪（t）：唇、舌、齒音後 ien ied → en ed；見件結（h）：g k 後。零聲母不變
  -- h、ng 後（現血、年月）：選 ten 的型多半留 i（陸河、新安、橫陂），注 hien ngien，hen ngen 也能打（塘邊、亞庇、大嶺）
  local hen
  do
    local ini = x:match("^(%a-)ie[nd]$")
    if ini == "h" or ini == "ng" then
      if o.h == 1 then hen = x:sub(1, -4) .. "e" .. x:sub(-1) end
    elseif ini and ini ~= "" then
      local velar = ini:match("^[gk]$") ~= nil
      if (velar and o.h == 1) or (not velar and o.t == 1) then x = x:sub(1, -4) .. "e" .. x:sub(-1) end
    end
  end
  if o.i == 1 then x = x:gsub("ii$", "u") end
  if o.u == 1 then x = x:gsub("^([bpmfv])ui$", "%1i") end                                -- 飛杯配
  -- 鬼雷水蕉嶺型（x=1）、紫金型（x=2）兩讀都能打，注音照 ui，見 spellings
  if o.x == 4 then x = x:gsub("^([dtnlzcs])ui$", "%1e") end   -- 鬼雷水興寧型：雷 le、水 shui
  if o.x == 3 then x = x:gsub("^([dtnlzcsgkh]h?)ui$", "%1i"):gsub("^ngui$", "ngi") end   -- 鬼雷水只有 i：鬼 gi、水 si
  if o.e > 0 and x:sub(-2) == "eu" and x:sub(-3, -3) ~= "i" then x = x:sub(1, -3) .. (o.e == 1 and "ei" or "iu") end
  -- 燒叫腰（c）：1 豐順型 zh 組 eu、零聲母 ieu；3 蕉嶺型再加 g k ng eu、h ieu；2 平遠型 ei／iei。原讀音 xau 另交給 spellings 也能打
  -- 精、幫組口語字（yau）：注音照 iau，蕉嶺型另能打 eu、平遠型 ei
  local xau
  local jb = x:match("^([bpmzcs])yau$")
  if jb then
    x = jb .. "iau"
    if o.c == 3 then xau = jb .. "eu" elseif o.c == 2 then xau = jb .. "ei" end
  end
  if o.c > 0 then
    local y
    if chao then
      y = x:sub(1, -3) .. (o.c == 2 and "ei" or "eu")
    else
      local ini = x:match("^(%a-)iau$")
      if (ini == "g" or ini == "k" or ini == "ng") and o.c >= 2 then
        y = ini .. (o.c == 2 and "ei" or "eu")
      elseif ini == "" or ini == "h" then
        if o.c == 2 then y = ini .. "iei" elseif o.c == 3 or ini == "" then y = ini .. "ieu" end
      end
    end
    if y then xau, x = x, y end
  end
  if o.b == 1 then x = x:gsub("^([gk]u)on$", "%1an"):gsub("^([fv])on$", "%1an") end   -- 官管碗：guan van
  if o.g == 1 then x = x:gsub("^([gk])u([ae])", "%1%2") end   -- 瓜關耿：ga gan gen
  if o.o == 1 then x = x:gsub("^([gk])uo", "%1o") end         -- 光官碗：gong gon gog
  return x, merge(xau, hen, jian, zhee)
end

-- 一姨影讀 r 的腔調：注音顯示 r
function M.display(x, r)
  if r and x:sub(1, 1) == "i" then
    if x:match("^i[aeo]") then return "r" .. x:sub(2) end
    return "r" .. x
  end
  return x
end

return M
""", encoding="utf-8")
    (DIST / "lua" / "meihui_accent_processor.lua").write_text("""-- 收設置頁、客／普／英鍵送來的快捷鍵：存設定、切方案。由 gen.py 生成。
-- 要排在 ascii_composer 前面：英文狀態下也得收到“切回客家話”。
local state = require("meihui_accent_state")
local spellings = require("meihui_accent_spell")

-- ── 滑行輸入 ──
-- 引擎（Kewen.java）送：{GLIDE_CHORD}、手指經過的字母（有意的：首尾、拐彎、停留，連送兩次）、{GLIDE_CHORD}。
-- 這裏按本腔調能打的音節挑一個：首尾字母固定；用上有意字母越多越好，路過的輔音少用，路過的元音、
-- 聲母 ng zh ch sh 的第二個字母可用可不用；再比頻次（同一條軌跡取常用的，要冷僻的就在那個字母上拐彎或停一下）。音節表 meihui_glide.txt（gen.py 生成）。
-- 薪典極速客鍵（{SCHEMA_K}）：zh ch sh ng 各是一個鍵，引擎送成 j q x r；候選音節照樣換算再比（r 聲母那一鍵沒有，先換成 y 讓它對不上）。
--   路過的元音能拼就用上（每個 +200，比頻次重：guain 出 guan、直線 diau 出 diau，要 gun、diu 就繞開）。
local glide_src, glide_cache = nil, {}

-- 本方案是哪種客家話鍵盤（state.INFO 的 k：0 26 鍵、1 薪典極速客鍵、2 普客混打、3 九宮格、4 普客混打九宮格；普通話方案 nil）
local function kind(sid)
  local i = state.INFO[sid]
  return i and i.k
end

local function glide_load()
  if glide_src then return glide_src end
  glide_src = {h = {}, p = {}}
  for _, dir in ipairs({rime_api.get_user_data_dir(), rime_api.get_shared_data_dir()}) do
    local f = io.open(dir .. "/meihui_glide.txt", "r")
    if f then
      for line in f:lines() do
        local sp, fl, w = line:match("^(%l+)\\t([hp])\\t(%d+)$")
        if sp then table.insert(glide_src[fl], {sp, tonumber(w)}) end
      end
      f:close()
      break
    end
  end
  return glide_src
end

-- 本方案、本腔調能打的音節 → 頻次（對數）
local function glide_table(env)
  local o = state.get()
  local sid = env.engine.schema.schema_id
  local ks = {}
  for k, v in pairs(o) do ks[#ks + 1] = k .. v end
  table.sort(ks)
  local key = sid .. table.concat(ks)
  if glide_cache[key] then return glide_cache[key] end
  local src, w = glide_load(), {}
  if not state.is_putong(sid) then
    local r = o.r == 1
    for _, e in ipairs(src.h) do
      local x, xau = state.transform(e[1], o)
      for _, v in ipairs(spellings(x, o, r, xau).list) do
        if #v >= 2 then w[v] = (w[v] or 0) + e[2] end
      end
    end
  end
  if state.is_putong(sid) or state.is_mix(kind(sid)) then
    for _, e in ipairs(src.p) do w[e[1]] = (w[e[1]] or 0) + e[2] end
  end
  local t = {}
  local kj = kind(sid) == 1
  for v, n in pairs(w) do
    local m = v
    if kj then m = v:gsub("r", "y"):gsub("zh", "j"):gsub("ch", "q"):gsub("sh", "x"):gsub("ng", "r") end
    t[#t + 1] = {m, math.log(n + 1), v}
  end
  glide_cache = {[key] = t}
  return t
end

local DIGRAPH = {ng = true, zh = true, ch = true, sh = true}

-- sp 按次序對上經過的字母（頭對頭、尾對尾）的最好得分；對不上回 nil
local function glide_fit(sp, L, S, pass)
  local m, n = #sp, #L
  if m > n or sp:sub(1, 1) ~= L[1] or sp:sub(-1) ~= L[n] then return nil end
  local NEG = -1e18
  local function val(i, j)
    if S[i] then return 1000 end
    -- 路過的元音、ng zh ch sh 的第二個字母：可用可不用（直線上分不出，交給頻次）；路過的輔音少用
    if L[i]:match("[aeiou]") then return pass end
    if j == 2 and DIGRAPH[sp:sub(1, 2)] then return 0 end
    return -100
  end
  local prev = {}
  for i = 1, n do prev[i] = NEG end
  prev[1] = val(1, 1)
  for j = 2, m do
    local cur, bp, c = {}, NEG, sp:sub(j, j)
    for i = 1, n do cur[i] = NEG end
    local dbl = c == sp:sub(j - 1, j - 1)
    for i = 2, n do
      if prev[i - 1] > bp then bp = prev[i - 1] end
      if bp > NEG and L[i] == c and (j < m or i == n) then cur[i] = bp + val(i, j) end
    end
    -- 雙字母（zii sii）：同一個鍵連用兩次，滑行打不出兩下
    if dbl then
      for i = 1, n do
        if prev[i] > NEG and L[i] == c and (j < m or i == n) and prev[i] - 10 > cur[i] then cur[i] = prev[i] - 10 end
      end
    end
    prev = cur
  end
  if prev[n] <= NEG / 2 then return nil end
  return prev[n]
end

local function glide_decode(env, seq)
  local L, S = {}, {}
  local i = 1
  while i <= #seq do   -- 連送兩次的是有意字母
    local c = seq:sub(i, i)
    if seq:sub(i + 1, i + 1) == c then S[#L + 1] = true; i = i + 2 else S[#L + 1] = false; i = i + 1 end
    L[#L + 1] = c
  end
  if #L == 0 then return "" end
  S[1], S[#L] = true, true
  local best, bs = nil, nil
  local pass = kind(env.engine.schema.schema_id) == 1 and 200 or 0
  for _, e in ipairs(glide_table(env)) do
    local f = glide_fit(e[1], L, S, pass)
    if f then
      local sc = f + 10 * e[2]
      if not bs or sc > bs then best, bs = e[3], sc end
    end
  end
  if best then return best end
  local out = {}   -- 沒有能打的音節：只留有意字母
  local back = kind(env.engine.schema.schema_id) == 1 and {j = "zh", q = "ch", x = "sh", r = "ng"} or {}
  for k = 1, #L do if S[k] then out[#out + 1] = back[L[k]] or L[k] end end
  return table.concat(out)
end

local function init(env)
  env.keys = {}
  for _, c in ipairs(state.CHORDS) do
    env.keys[#env.keys + 1] = {KeyEvent(c[1]), c[2], c[3]}
  end
  env.glide = KeyEvent("{GLIDE_CHORD}")
  env.tones = {}
  for _, t in ipairs(state.TONE_CHORDS) do env.tones[#env.tones + 1] = {KeyEvent(t[1]), t[2]} end
  -- 電腦版才讓單按 Shift 切中／西文；手機鍵盤上的 ⇧ 是“打大寫”，照舊不切（見方案 ascii_composer）
  local ok, name = pcall(function() return rime_api.get_distribution_code_name() end)
  name = ok and name and name:lower() or ""
  env.desktop = not name:find("android") and (name:find("squirrel") or name:find("weasel")
    or name:find("ibus") or name:find("fcitx")) and true or false
  state.load()
end

-- 單按一下 Shift（中間沒按別的鍵）：切中／西文，正在打的字母原樣上屏
local function shift_toggle(key, env)
  local code = key.keycode
  local shift = code == 0xffe1 or code == 0xffe2
  if not key:release() then
    env.shift_alone = shift and not (key:ctrl() or key:alt() or key:super())
    return false
  end
  if not (shift and env.shift_alone) then return false end
  env.shift_alone = false
  local ctx = env.engine.context
  if ctx:is_composing() then
    env.engine:commit_text(ctx.input)
    ctx:clear()
  end
  ctx:set_option("ascii_mode", not ctx:get_option("ascii_mode"))
  return true
end

-- 切到某方案並回到中文狀態；Trime 收到方案變更會換成同名鍵盤
local function go(env, id)
  local engine = env.engine
  engine.context:clear()
  if engine.schema.schema_id ~= id then
    engine:apply_schema(Schema(id))
  end
  engine.context:set_option("ascii_mode", false)
end

local function func(key, env)
  if env.desktop and shift_toggle(key, env) then return 1 end
  if key:release() then return 2 end
  if key:eq(env.glide) then
    if not env.gliding then env.gliding = {}; return 1 end
    local sp = glide_decode(env, table.concat(env.gliding))
    env.gliding = nil
    if sp ~= "" then
      local ctx = env.engine.context
      -- 正在打字就補一個音節分隔符，免得和前一個音節黏在一起
      if ctx:is_composing() and ctx.input ~= "" and ctx.input:sub(-1) ~= "'" then sp = "'" .. sp end
      ctx.input = ctx.input .. sp
    end
    return 1
  end
  if env.gliding then
    local c = key:repr()
    if c:match("^%l$") then env.gliding[#env.gliding + 1] = c; return 1 end
    env.gliding = nil   -- 送到一半來了別的鍵：作廢
  end
  -- 調號鍵：送來的是調類（八調號寫法），按設定換成用戶那套調號接到輸入後面（九宮格換成 a–i）；沒在打字就不理
  for _, t in ipairs(env.tones) do
    if key:eq(t[1]) then
      local ctx = env.engine.context
      local k = kind(env.engine.schema.schema_id)
      local d = k and ctx:is_composing() and state.tone_token(t[2], state.get())
      if d then
        if state.is_t9(k) then d = state.T9_TONE:sub(d + 1, d + 1) end
        ctx.input = ctx.input .. d
      end
      return 1
    end
  end
  for _, c in ipairs(env.keys) do
    if key:eq(c[1]) then
      if c[2] == "mode" then
        -- 普客混打本身能打普通話，不再切到普通話鍵盤
        local mix = state.is_mix(state.get().k)
        go(env, c[3] == "putong" and not mix and state.putong() or state.schema())
      else
        state.set(c[2], c[3])
        env.engine.context:clear()
        -- 換鍵盤、開關調號、換調類（六調／七調調號鍵）都要換方案
        local sid = env.engine.schema.schema_id
        if c[2] == "k" or c[2] == "K" or c[2] == "L" or (c[2] == "T" or c[2] == "Y") and kind(sid) then go(env, state.schema())
        elseif c[2] == "P" and state.is_putong(sid) then go(env, state.putong()) end
      end
      return 1
    end
  end
  return 2
end

return {init = init, func = func}
""".replace("{GLIDE_CHORD}", GLIDE_CHORD).replace("{SCHEMA_K}", SCHEMA_K), encoding="utf-8")
    (DIST / "lua" / "meihui_accent_spell.lua").write_text("""-- 本腔讀音的各種打法（濾鏡、滑行輸入共用）。由 gen.py 生成。
local state = require("meihui_accent_state")
local display = state.display

-- 本腔讀音可以怎麼打；每種打法配一個注音（shows）：簡寫、26 鍵照本音注，兩讀都能打的注用戶打的那個
-- t9：九宮格不要 26 鍵的 r j q x 代打、韻尾 r
local function spellings(x, o, r, xau, t9)
  local d = display(x, r)
  local list, shows = {x}, {d}
  local function add(v, w) list[#list + 1] = v; shows[#shows + 1] = w end
  for _, a in ipairs(xau or {}) do add(a, display(a, r)) end   -- 兩讀都能打的（燒叫腰原來的 au iau、豬 u、四等原讀音…）
  if r and x:sub(1, 1) == "i" then
    if x:match("^i[aeo]") then add("r" .. x:sub(2), d) end
    add("r" .. x, d)
  end
  local n = #list
  for k = 1, n do
    local y, w = list[k], shows[k]
    if y == "ng" then add("n", w) end
    if y:match("^[zcs]ii$") then add(y:sub(1, 1), w) end
    if o.e == 0 and y:sub(-2) == "eu" and y:sub(-3, -3) ~= "i" then add(y:sub(1, -3) .. "ieu", w) end
    -- 鬼雷水蕉嶺型：d t n l z c s 後 ui、i、e 都能打；紫金型：唇音以外 ui、e 都能打
    local ini = y:match("^([dtnlzcs]h?)ui$")
    if o.x == 1 and ini then add(ini .. "i", ini .. "i"); add(ini .. "e", ini .. "e") end
    ini = y:match("^([dtnlzcsgkh]h?)ui$") or y:match("^(ng)ui$")
    if o.x == 2 and ini then add(ini .. "e", ini .. "e") end
    -- 瓦玩：nguan ngua 也能打 ngan nga，不分腔調
    local rest = y:match("^ngu([aoe].*)$")
    if rest then add("ng" .. rest, "ng" .. rest) end
  end
  if t9 then return {list = list, shows = shows} end
  -- 26 鍵的 r j q x（ng zh ch sh）
  n = #list
  for k = 1, n do
    local y = list[k]
    local h, rest = y:match("^(%a%a)(.*)$")
    local one = h and ({ng = "r", zh = "j", ch = "q", sh = "x"})[h]
    if one then add(one .. rest, shows[k]) end
  end
  -- 韻尾 ng 也打 r（xor＝shong、iur＝iung）；自成音節的 ng 上面已有 r
  n = #list
  for k = 1, n do
    local y = list[k]
    if #y > 2 and y:sub(-2) == "ng" then add(y:sub(1, -3) .. "r", shows[k]) end
  end
  return {list = list, shows = shows}
end

return spellings
""", encoding="utf-8")
    (DIST / "lua" / "meihui_accent_filter.lua").write_text("""-- 按腔調設定篩候選、改注音。詞庫碼是梅惠音（豪韻記作 ao）、帶八調號。由 gen.py 生成。
local state = require("meihui_accent_state")
local transform = state.transform

local spellings = require("meihui_accent_spell")

-- 單打 z c s 先出 zii cii sii 的字（2026-12-28）：s 現在是簡拼，Rime 會混出兩三千個 s／sh 字，同字只給一個候選
-- （事 先給 she5、做 先給 zo5），等它排完太慢。這些字由濾鏡自己按這個讀音的詞頻先出，Rime 給的同字跳過。
-- 字表由 gen.py 從詞庫生成：{字, 讀音}，按詞頻排好。
local ZCS = """ + zcs_lua_table() + """

-- 輸入能否切成各音節的某種打法；能的話 pick 記下各音節用的那種打法的注音。
-- 音節後可以跟一個調號（tk＝調號字元的樣式：26 鍵是數字，九宮格是 a–i），要是本音節認的（alts[i].toks）。
-- 簡拼：一個音節可以只打頭一個字母（zh ch sh 可打兩個），同方案的 abbrev 規則；注音照出全音。
-- bad 記已知切不通的 (位置, 音節序)，免得長詞反覆回溯。
local function match(s, pos, alts, idx, pick, bad, abbr, tk)
  if idx > #alts then return pos > #s end
  local key = pos * 64 + idx
  if bad[key] then return false end
  local a = alts[idx]
  local function rest(np, k)
    local c = s:sub(np, np)
    local typed = false
    if c ~= "" and c:match(tk) then
      if not a.toks[c] then return false end
      np = np + 1
      typed = c
    end
    if match(s, np, alts, idx + 1, pick, bad, abbr, tk) then
      pick[idx] = a.shows[k]
      -- 打了調號的音節記下調號字元：九宮格的 preedit 要寫出來（2026-12-27 用戶：打的時候都顯示調號）
      pick.typed = pick.typed or {}
      pick.typed[idx] = typed
      return true
    end
    return false
  end
  for k, v in ipairs(a.keys) do
    if s:sub(pos, pos + #v - 1) == v and rest(pos + #v, k) then return true end
  end
  if abbr then
    for k, v in ipairs(a.keys) do
      local n = a.list[k]:match("^[zcs]h.") and 2 or 1
      for m = n, 1, -1 do
        if #v > m and s:sub(pos, pos + m - 1) == v:sub(1, m) and rest(pos + m, k) then return true end
      end
    end
  end
  bad[key] = true
  return false
end

local T9 = {}
for i = 1, 26 do T9[string.char(96 + i)] = state.T9:sub(i, i) end

local function init(env)
  state.load()
  local info = state.INFO[env.engine.schema.schema_id] or {}
  env.t9 = state.is_t9(info.k)
  env.tk = env.t9 and "[a-i]" or "%d"
end

-- 候選詞的各個字（UTF-8），字數和音節數對得上才拿來查七調的陰陽去
local function chars(text)
  local t = {}
  for _, c in utf8.codes(text) do t[#t + 1] = utf8.char(c) end
  return t
end

local function func(input, env)
  local o = state.get()
  local r = o.r == 1
  local text = env.engine.context.input
  local t9 = env.t9
  local zcs = not t9 and text:match("^([zcs])%d?$")
  zcs = zcs and ZCS[zcs]
  -- 靠簡拼才對得上的候選壓在同長度的全拼候選後面（只打 s 先出 sii 的字、mhe 先出 m he），最多壓 100 個
  local held = {}
  local function flush()
    for _, c in ipairs(held) do yield(c) end
    held = {}
  end
  local function handle(cand)
    local code = cand.comment
    if #held > 0 and cand._end < held[1]._end then flush() end
    if code == nil or not code:match("^[a-z]+[a-z0-9 ]*$") then
      yield(cand)
    else
      local seg = text:sub(cand.start + 1, cand._end):gsub("[' ]", "")
      -- 篩候選用不帶調的讀音，調號另按設定（八調號／順序號、六調／七調）比對、寫注音
      local alts, shown, tones = {}, {}, {}
      local syls = {}
      for syl in code:gmatch("%S+") do syls[#syls + 1] = syl end
      local hz = o.Y == 1 and chars(cand.text) or {}
      if #hz ~= #syls then hz = {} end
      for i, syl in ipairs(syls) do
        local bare, tone = syl:match("^([a-z]+)(%d*)$")
        local x, xau = transform(bare, o)
        local a = spellings(x, o, r, xau, t9)
        local toks, tshow = state.tones(tone, hz[i], o)
        if t9 then
          local m = {}
          for d in pairs(toks) do m[state.T9_TONE:sub(d + 1, d + 1)] = true end
          toks = m
          a.keys = {}
          for k, v in ipairs(a.list) do a.keys[k] = v:gsub("%l", T9) end
        else
          a.keys = a.list
        end
        a.toks = toks
        alts[i], tones[i] = a, tshow
      end
      local function note()
        local t = {}
        for i, v in ipairs(shown) do t[i] = v .. (tones[i] or "") end
        return table.concat(t, " ")
      end
      local hit = match(seg, 1, alts, 1, shown, {}, false, env.tk)
      if hit or match(seg, 1, alts, 1, shown, {}, true, env.tk) then
        -- 九宮格：上面的輸入碼（數字）換成候選的拼音（要設在原候選上，ShadowCandidate 的 preedit 取原候選的）
        if t9 then
          local p = {}
          for i, v in ipairs(shown) do
            local tc = shown.typed and shown.typed[i]
            p[i] = v .. (tc and (state.T9_TONE:find(tc, 1, true) - 1) or tones[i] or "")
          end
          cand.preedit = table.concat(p, " ")
        end
        local c = ShadowCandidate(cand, cand.type, cand.text, note())
        -- 多音節只打聲母（ss zz cc）：全是簡拼，照詞頻排，不讓 事事 做做 這類 zii 詞搶前（2026-12-28）
        if hit or (not t9 and #syls > 1 and not seg:find("[aeiou]")) then yield(c) else
          held[#held + 1] = c
          if #held >= 100 then flush() end
        end
      end
    end
  end
  if zcs then
    local seen = {}
    for _, it in ipairs(zcs) do
      seen[it[1]] = true
      handle(Candidate("zcs", 0, #text, it[1], it[2]))   -- 調號對不上的 handle 自己篩掉
    end
    for cand in input:iter() do
      if not seen[cand.text] then handle(cand) end
    end
  else
    for cand in input:iter() do handle(cand) end
  end
  flush()
end

return {init = init, func = func}
""", encoding="utf-8")
    (DIST / "lua" / "meihui_t9_preedit.lua").write_text("""-- 九宮格普通話候選（明月，注音是不帶調的拼音）：上面的輸入碼（數字）換成拼音，注音清空讓 meihui_putong_note 補客拼。
-- 客家話候選的注音帶調號，不動（meihui_accent_filter 自己換）。由 gen.py 生成。
local function func(input, env)
  for cand in input:iter() do
    local code = cand.comment
    if code and code:match("^[a-z][a-z ]*$") then
      -- 都改在原候選上：ShadowCandidate 的 preedit 取原候選的，注音給空字串也會退回原候選的
      cand.preedit = code
      cand.comment = ""
    end
    yield(cand)
  end
end

return func
""", encoding="utf-8")
    (DIST / "lua" / "meihui_putong_note.lua").write_text(f"""-- 普通話（明月）候選旁注客拼，按腔調設定顯示。由 gen.py 生成。
-- {NOTE_FILE}：每行“詞<Tab>讀音”，按 UTF-8 位元組排序；讀音音節空格分隔，單字多音用 / 分隔。
-- 檔案六七 MB，不整個載入：在檔內二分查找。查不到的詞拆成表裏最長的詞＋單字首選音拼出（都有音才拼）。
local state = require("meihui_accent_state")

local function open_note()
  for _, dir in ipairs({{rime_api.get_user_data_dir(), rime_api.get_shared_data_dir()}}) do
    local f = io.open(dir .. "/{NOTE_FILE}", "rb")
    if f then return f, f:seek("end") end
  end
end

local function find(env, key)
  local f = env.f
  local lo, hi = 0, env.size   -- 要找的行的起點在 [lo, hi) 裏；lo 永遠是行首
  while hi - lo > 512 do
    local mid = (lo + hi) // 2
    f:seek("set", mid - 1)
    f:read("l")                -- 跳到 mid 起第一個行首
    local pos = f:seek()
    local line = pos < hi and f:read("l") or nil
    if not line then
      hi = mid
    else
      local w = line:match("^[^\\t]*")
      if w == key then return line:match("\\t(.*)$") end
      if w < key then lo = pos + #line + 1 else hi = mid end
    end
  end
  f:seek("set", lo)
  for line in f:lines() do
    local w = line:match("^[^\\t]*")
    if w == key then return line:match("\\t(.*)$") end
    if w > key then return nil end
  end
end

local function lookup(env, text)
  local v = env.cache[text]
  if v ~= nil then return v end
  v = find(env, text)
  if not v and (utf8.len(text) or 0) > 1 then
    -- 查不到的詞從左往右取表裏最長的詞（最長 8 字），剩單字取首選音：你中國＝你＋中國
    local cps = {{}}
    for _, cp in utf8.codes(text) do cps[#cps + 1] = utf8.char(cp) end
    local parts, i = {{}}, 1
    while i <= #cps do
      local hit
      for j = math.min(#cps, i + 7), i, -1 do
        local r = not (i == 1 and j == #cps) and find(env, table.concat(cps, "", i, j))
        if r then
          hit = r:match("^[^/]*")
          parts[#parts + 1] = hit
          i = j + 1
          break
        end
      end
      if not hit then parts = nil break end
    end
    v = parts and table.concat(parts, " ")
  end
  env.n = env.n + 1
  if env.n > 3000 then env.cache, env.n = {{}}, 0 end
  env.cache[text] = v or false
  return v
end

local function init(env)
  state.load()
  env.f, env.size = open_note()
  env.cache, env.n = {{}}, 0
end

local function fini(env)
  if env.f then env.f:close() end
end

local function func(input, env)
  local o = state.get()
  local r = o.r == 1
  for cand in input:iter() do
    -- 已有注音的（普客混打裏客家話翻譯器的候選）不再查
    local v = cand.comment == "" and env.f and lookup(env, cand.text)
    if v then
      local shown = v:gsub("[a-z]+", function(s) return state.display(state.transform(s, o), r) end)
      yield(ShadowCandidate(cand, cand.type, cand.text, shown))
    else
      yield(cand)
    end
  end
end

return {{init = init, func = func, fini = fini}}
""", encoding="utf-8")


NOTE_FILE = "meihui_putong_note.txt"


def write_putong_note(site_marked, auto_marked):
    """普通話方案的客拼旁注表：每個詞取權重最高的讀音（站上詞永遠在前），單字最多列三個有權重的讀音。
    （試過單字改按字表次序：好→vo、行→hong，比站上次序差，已撤回。
    查不到的詞由 Lua 按最長詞拆，“你中國”＝你＋中國，不靠單字首選音。）"""
    codes = defaultdict(list)
    for entries in (site_marked, auto_marked):
        for (word, code), weight in entries.items():
            codes[word].append((weight, code))
    lines = []
    for word, lst in codes.items():
        ordered = list(dict.fromkeys(c for _, c in sorted(lst, key=lambda x: -x[0])))   # 同權重保持原次序
        if len(word) == 1:
            weighted = [c for c in ordered if max(w for w, cc in lst if cc == c) > 0]
            ordered = (weighted or ordered)[:3]
        else:
            ordered = ordered[:1]
        lines.append((word.encode("utf-8"), f"{word}\t{'/'.join(ordered)}"))
    lines.sort()
    (DIST / NOTE_FILE).write_text("\n".join(l for _, l in lines) + "\n", encoding="utf-8")


def schema_text(sid, name, description, *, processors, translator, filters, algebra, alphabet=ALPHABET, key_binder_extra="", dependencies=(),
                translators="    - punct_translator\n    - script_translator", initials=None):
    deps = "".join(f"\n    - {d}" for d in dependencies)
    # initials：能開始打字的鍵（調號、九宮格的調號字母不能起頭：沒在打字時照常上屏數字）
    ini = f"\n  initials: {initials}" if initials else ""
    deps = f"\n  dependencies:{deps}" if deps else ""
    return f"""# Rime schema
# encoding: utf-8
#
# 由 gen.py 生成；修改請改產生器，不要只改本檔。

schema:
  schema_id: {sid}
  name: {name}
  version: "{VERSION}"
  author:
    - 薪典 c.syndict
  description: |
{description}{deps}

switches:
  - name: ascii_mode
    reset: 0
    states: [ 中文, 西文 ]
  - name: full_shape
    states: [ 半角, 全角 ]
  - name: simplification
    states: [ 漢字, 汉字 ]
  - name: ascii_punct
    states: [ 。，, ．， ]

engine:
  processors:
{processors}
  segmentors:
    - ascii_segmentor
    - matcher
    - abc_segmentor
    - punct_segmentor
    - fallback_segmentor
  translators:
{translators}
  filters:
{filters}

speller:
  alphabet: {alphabet}{ini}
  delimiter: " '"
  algebra:
{algebra}

translator:
{translator}

punctuator:
  import_preset: default
key_binder:
  import_preset: default
  bindings:
    __patch:
      - key_bindings:/emacs_editing
      - key_bindings:/move_by_word_with_tab
      - key_bindings:/paging_with_minus_equal
      - key_bindings:/paging_with_comma_period
      - key_bindings:/numbered_mode_switch
recognizer:
  import_preset: default
# 中英狀態只跟 Trime 鍵盤走（客／普鍵盤＝中文、英鍵盤＝西文）。Rime 默認按 Shift 會切成西文，
# 在客／普鍵盤上點 ⇧ 就變成“打出英文字母”，所以這幾個鍵一律不切。
ascii_composer:
  good_old_caps_lock: true
  switch_key:
    Shift_L: noop
    Shift_R: noop
    Control_L: noop
    Control_R: noop
    Caps_Lock: noop
    Eisu_toggle: noop
"""


PROCESSORS = """    - lua_processor@*meihui_accent_processor
    - ascii_composer
    - recognizer
    - key_binder
    - speller
    - punctuator
    - selector
    - navigator
    - express_editor"""

# 明月拼音的拼寫規則（rime-luna-pinyin luna_pinyin.schema.yaml，簡拼、容錯）
LUNA_ALGEBRA = """    - erase/^xx$/
    - abbrev/^([a-z]).+$/$1/
    - abbrev/^([zcs]h).+$/$1/
    - derive/^([nl])ve$/$1ue/
    - derive/^([jqxy])u/$1v/
    - derive/un$/uen/
    - derive/ui$/uei/
    - derive/iu$/iou/
    - derive/([aeiou])ng$/$1gn/
    - derive/([dtngkhrzcs])o(u|ng)$/$1o/
    - derive/ong$/on/
    - derive/ao$/oa/
    - derive/([iu])a(o|ng?)$/a$1$2/"""


def write_schemas():
    for old in [*DIST.glob(f"{SCHEMA_ID}*.schema.yaml"), *DIST.glob(f"{SCHEMA_MIX}*.schema.yaml"), *DIST.glob(f"{SCHEMA_PT9}*.schema.yaml")]:
        old.unlink()   # 清掉舊版方案檔（含已撤的 meihui_hakka_r），下面全部重寫
    (DIST / "meihui_accent.yaml").unlink(missing_ok=True)   # 舊的 i／r 切方案快捷鍵表，改由 Lua 處理
    hakka_translator = f"""  dictionary: {SCHEMA_ID}
  # 各方案共用同一份拼音表
  prism: {SCHEMA_ID}
  # 注音＝詞庫碼，Lua 靠它篩候選，詞再長也要帶
  spelling_hints: 30
  always_show_comments: true
  # 不拿半個音節聯想（只打 sa 不出 sab…）；只打聲母頭一個字母靠拼寫規則的簡拼出字
  enable_completion: false"""
    desc = ("    梅惠客家話：明月詞表自動注音＋薪典梅州、惠陽詞表。\n"
            "    通用客拼，調號可打可不打（_t6、_t7 方案多一排調號鍵），任何 26 鍵鍵盤都能直接輸入。{note}\n"
            "    各腔調共用同一份詞庫和拼音表，按使用者目錄 meihui_accent.txt 的設定篩候選、顯示注音；\n"
            "    按鍵盤頂欄的 ⚙（或長按空格）可設置。")
    hakka_filters = "    - lua_filter@*meihui_accent_filter\n    - simplifier\n    - uniquifier"
    mix_note = ("    普通話拼音、通用客拼都能打：客家話詞庫和明月拼音詞庫一起出候選，客家話候選注客拼，普通話候選旁注客拼。\n"
                "    26 鍵的 r j q x：普通話照用，客家話當 ng zh ch sh。設定與「梅惠客家話」相同。")
    t9_translator = hakka_translator.replace(f"prism: {SCHEMA_ID}", f"prism: {SCHEMA_T9}").replace(
        "# 各方案共用同一份拼音表", "# 九宮格另一份拼音表（字母換數字），各九宮格方案共用")
    # 九宮格的明月：拼音表 meihui_putong_9（LUNA_ALGEBRA 再換數字）；注音要拼音，給 meihui_t9_preedit 換上面的輸入碼
    pt9_dict = f"dictionary: luna_pinyin\n  prism: {SCHEMA_PT9}\n  spelling_hints: 30\n  always_show_comments: true"
    t9_filters = "    - lua_filter@*meihui_t9_preedit\n"
    # 各客家話方案：(方案, 名字, 說明, 翻譯器, 濾鏡, 拼寫規則, 字母表)
    kinds = [
        (SCHEMA_ID, "梅惠客家話", desc.format(note=""), hakka_translator, hakka_filters, TONED_ALGEBRA, ALPHABET, None),
        (SCHEMA_K, "梅惠客家話·薪典極速客鍵",
         desc.format(note="本方案只是換成薪典極速客鍵，詞庫、設定與「梅惠客家話」相同。"),
         hakka_translator, hakka_filters, TONED_ALGEBRA, ALPHABET, None),
        # 普客混打：主翻譯器同客家話方案（同一份詞庫、拼音表、拼寫規則）；明月走 putong 命名空間，
        # 用 meihui_putong 方案編好的拼音表（所以要依賴它）。先客家話過濾器（只篩有客拼注音的候選），再給普通話候選旁注客拼。
        (SCHEMA_MIX, "普客混打", mix_note,
         hakka_translator + "\n\nputong:\n  dictionary: luna_pinyin\n  prism: meihui_putong",
         "    - lua_filter@*meihui_accent_filter\n    - lua_filter@*meihui_putong_note\n    - simplifier\n    - uniquifier",
         TONED_ALGEBRA, ALPHABET, "    - punct_translator\n    - script_translator\n    - script_translator@putong"),
        (SCHEMA_T9, "梅惠客家話·九宮格",
         desc.format(note="本方案是九宮格：2–9 打字母、1 分音節，詞庫、設定與「梅惠客家話」相同。"),
         t9_translator, hakka_filters, T9_ALGEBRA, "23456789", None),
        (SCHEMA_MIX9, "普客混打·九宮格", mix_note.replace("26 鍵的 r j q x：普通話照用，客家話當 ng zh ch sh。", "九宮格：2–9 打字母、1 分音節。"),
         t9_translator + "\n\nputong:\n  " + pt9_dict,
         t9_filters + "    - lua_filter@*meihui_accent_filter\n    - lua_filter@*meihui_putong_note\n    - simplifier\n    - uniquifier",
         T9_ALGEBRA, "23456789", "    - punct_translator\n    - script_translator\n    - script_translator@putong"),
    ]
    variants = []
    for sid, name, note, tr, flt, alg, alpha, trs in kinds:
        t9 = sid in (SCHEMA_T9, SCHEMA_MIX9)
        variants.append((sid, name, note, tr, flt, alg, alpha, trs, None))
        for n in TONE_KBS:   # 帶調號鍵的版本：alphabet 多了調號（九宮格是 a–i），不能起頭
            tone_alpha = alpha + (T9_TONE_MARK if t9 else "0123456789")
            variants.append((f"{sid}_t{n}", f"{name}·{'六' if n == 6 else '七'}調調號鍵",
                             note + f"\n    本方案多一排{'六' if n == 6 else '七'}調的調號鍵（設置裏打開“打調號”才用）。",
                             tr, flt, alg, tone_alpha, trs, alpha))
    all_ids = [v[0] for v in variants]
    for sid, name, note, tr, flt, alg, alpha, trs, initials in variants:
        extra = {"translators": trs} if trs else {}
        # 安卓：其他方案靠客家話方案帶着編譯。手機上方案清單沒更新（舊版升級）時，
        # 只列 meihui_hakka 也會把它們建好；否則切到“普”是空方案，字母直接上屏。
        deps = ([i for i in all_ids if i != SCHEMA_ID] + [SCHEMA_PT, SCHEMA_PT9]) if sid == SCHEMA_ID else \
            (SCHEMA_T9, SCHEMA_PT9) if sid.startswith(SCHEMA_MIX9) else \
            (SCHEMA_ID, SCHEMA_PT) if sid.startswith(SCHEMA_MIX) else ()
        (DIST / f"{sid}.schema.yaml").write_text(schema_text(
            sid, name, note, processors=PROCESSORS, translator=tr, filters=flt, algebra=alg, alphabet=alpha,
            initials=initials, dependencies=deps, **extra), encoding="utf-8")
    (DIST / f"{SCHEMA_PT}.schema.yaml").write_text(schema_text(
        SCHEMA_PT, "普通話（明月）",
        "    普通話拼音，用明月拼音詞庫（luna_pinyin）；候選旁注梅惠客拼（按腔調設定顯示）。\n"
        "    鍵盤上的“普”鍵切到這裏，再按切英文、客家話。",
        processors=PROCESSORS,
        translator="  dictionary: luna_pinyin\n  prism: meihui_putong\n  preedit_format:\n    - xform/([nl])v/$1ü/\n    - xform/([nl])ue/$1üe/\n    - xform/([jqxy])v/$1u/",
        # 旁注要在簡化之前查（表裏是繁體）
        filters="    - lua_filter@*meihui_putong_note\n    - simplifier\n    - uniquifier",
        algebra=LUNA_ALGEBRA), encoding="utf-8")
    (DIST / f"{SCHEMA_PT9}.schema.yaml").write_text(schema_text(
        SCHEMA_PT9, "普通話（明月）·九宮格",
        "    普通話拼音九宮格：2–9 打字母、1 分音節，明月拼音詞庫；候選旁注梅惠客拼。\n"
        "    普客分離時設置裏選普通話九宮格，按“客”鍵切到這裏。",
        processors=PROCESSORS, translator="  " + pt9_dict,
        filters=t9_filters + "    - lua_filter@*meihui_putong_note\n    - simplifier\n    - uniquifier",
        algebra=LUNA_ALGEBRA + "\n    - xlit/" + "abcdefghijklmnopqrstuvwxyz" + "/" + T9_KEYS + "/",
        alphabet="23456789"), encoding="utf-8")
    lines = ["# 方案清單。由 gen.py 生成。第一個是默認。", "patch:", "  schema_list:",
             *(f"    - schema: {i}" for i in [SCHEMA_ID, SCHEMA_K, SCHEMA_PT, SCHEMA_PT9] + [i for i in all_ids if i not in (SCHEMA_ID, SCHEMA_K)])]
    (DIST / "default.custom.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    write_lua()


# ── 設置頁（Trime 鍵盤拼出來的“彈窗”）──────────────────────
# Trime 的設置頁只能是按鍵網格：鍵上的字固定（顯示不了當前選了哪個），鍵盤高度鎖定，按行高比例分。
# 鍵面：label 居中，label_symbol 在上角，hint 在底部（小字，symbol_text_size）。沒有動作的鍵 Trime 不畫，
# 所以標題、說明一律給空動作 Void（送 VoidSymbol，Rime 不處理）。只有 Eisu_toggle 鍵能換鍵盤：
# 翻頁鍵 Go_<鍵盤>＝send Eisu_toggle＋select；答案鍵先送設定快捷鍵再觸發翻頁鍵（text: "{快捷鍵}{Go_x}"）。
S_PLAIN = "key_back_color: keyboard_back_color, hilited_key_back_color: keyboard_back_color"   # 透明：標題、說明
S_CARD = "hilited_key_back_color: gnb"                                                       # 白卡（默認鍵色）
S_FN = "key_back_color: bgn, key_text_color: tgn, hilited_key_back_color: gnb, hilited_key_text_color: tgn"
S_PRI = "key_back_color: benter, key_text_color: tenter, hilited_key_back_color: benter, hilited_key_text_color: tenter"
S_SUB = "key_text_color: key_symbol_color, hilited_key_text_color: key_symbol_color"            # 灰字
ICON_BACK_PAGE = "ic@chevron_left"
N_Q = len(ACCENT_QUESTIONS)
# 腔調主頁的兩字簡稱：留住題目對立的那兩個字（年娘牛→年牛：牛另成一型；天見間→見間：天和“天鳥點”撞）
CHIP_SHORT = {"年娘牛": "年牛", "字牆集": "字牆", "一姨影": "一影", "老豪寶": "老寶", "煙冤圓": "煙圓",
              "天見間": "見間", "天鳥點": "鳥點", "心金音": "金音", "豬書鼠": "豬書", "戰善舌": "戰舌",
              "子詞思": "子詞", "飛杯配": "飛杯", "鬼雷水": "雷水", "頭狗猴": "頭狗", "燒叫腰": "燒叫",
              "瓜光官": "光官", "冷釘聽": "冷釘", "深身直": "深身", "三生心": "三心"}


class SettingsPages:
    def __init__(self):
        self.lines, self.presets = [], {}

    def go(self, kbd):
        """翻到某塊鍵盤的動作名；Keyboard_default＝回到打字鍵盤。"""
        if kbd == "Keyboard_default":
            return kbd
        name = f"Go_{kbd}"
        self.presets[name] = f'  "preset_keys/{name}": {{send: Eisu_toggle, select: {kbd}}}'
        return name

    def act(self, name, label, chords=(), then=None):
        """送一串設定快捷鍵，再翻到 then。"""
        text = "".join(f"{{{accent_chord(k, v)}}}" for k, v in chords)
        if then:
            text += f"{{{self.go(then)}}}"
        self.presets[name] = f'  "preset_keys/{name}": {{label: {q(label)}, text: "{text}"}}'
        return name

    def page(self, kbd, title, rows):
        """rows：[(行高, [鍵…])]，鍵是 dict（label、click、width、style…）。"""
        self.lines += [f'  "preset_keyboards/{kbd}":', f"    name: {title}",
                       "    ascii_mode: 0   # 不寫按西文鍵盤處理，鍵面會顯示動作名而不是鍵自己的字",
                       "    label_transform: none", "    keys:"]
        for h, keys in rows:
            for k in keys:
                parts = [f"label: {q(k['label'])}", f"click: {k.get('click', 'Void')}"]
                for f in ("label_symbol", "hint"):
                    if k.get(f):
                        parts.append(f"{f}: {q(k[f])}")
                if k.get("hint"):   # 底部小字默認貼着鍵底，提上來一點
                    parts.append(f'key_hint_offset_y: "{k.get("hint_up", -8)}"')
                for f, v in (("key_text_offset_y", k.get("text_y")), ("key_symbol_offset_y", k.get("sym_y")),
                             ("key_symbol_offset_x", k.get("sym_x"))):
                    if v is not None:
                        parts.append(f'{f}: "{v}"')
                parts += [f'key_text_size: "{k.get("size", 15)}"', f'symbol_text_size: "{k.get("sub", 12)}"']
                for f in ("style", "extra"):
                    if k.get(f):
                        parts.append(k[f])
                parts += [f"width: {k['width']}", f"height: {h}"]
                self.lines.append("      - {" + ", ".join(parts) + "}")

    def header(self, back, title, right="", right_click="Void"):
        return (40, [dict(label=ICON_BACK_PAGE, click=self.go(back), style=S_FN, width=16),
                     dict(label=title, size=16, style=S_PLAIN, width=60),
                     dict(label=right or " ", size=12, click=right_click, style=S_PLAIN + ", " + S_SUB, width=24)])


# 選項卡（鍵高約 110dp）。四個選項的卡窄：說明拆兩行（hint 支持換行，兩行時多抬 8）。
# 問韻母（韻尾）時聲母（不問的部分）淡一點，問聲母時韻母淡一點（2026-12-20 用戶）。
# 淡的那段前後插私用區字 U+E000／U+E001，引擎補丁 Kewen.drawLabel 認了就調淡、不畫記號。
FAINT_ON, FAINT_OFF = "\ue000", "\ue001"
SYL_SPLIT = re.compile(r"^(zh|ch|sh|ng|[bpmfvdtnlzcsgkhr])?([a-z]*?)(ng|[mnbdg])?$")


def question_focus(question):
    """題目問什麼：initial＝聲母、final＝韻母（有沒有 i／u 也算）、coda＝韻尾；問讀音的不淡。"""
    if "聲母" in question:
        return "initial"
    if "韻尾" in question:
        return "coda"
    if "韻母" in question or "有沒有" in question:
        return "final"
    return None


# 題目順序：聲母在前、韻母居中、韻尾最後（2026-12-20 用戶）；詩四（聲母、韻母都問）排在聲母末。同組內照上面的次序
# （泥來最先、接着年娘牛：選了泥來不分，後面題目裏的 n 都畫成 l，見 option_face）。
_Q_GROUP = {"initial": 0, None: 1, "final": 2, "coda": 3}
ACCENT_QUESTIONS.sort(key=lambda q: _Q_GROUP[question_focus(q[1])])


# 腔調題鍵面另兩個記號（引擎補丁 Kewen.drawLabel 認）：
#   COND_ON 條件 COND_OFF 放最前（如 w1d0）：腔調設定和這個選項一樣就在讀音上方畫紅點（目前選這個）；
#   INITIAL_N 代替聲母 n：泥來題選了不分（d=1）就畫成 l（泥來題本身不換）。
COND_ON, COND_OFF, INITIAL_N = "\ue002", "\ue003", "\ue004"


def faint_syllable(syl, focus, nl=False):
    ini, mid, coda = SYL_SPLIT.match(syl).groups()
    ini, mid, coda = ini or "", mid or "", coda or ""
    if nl and ini == "n":
        ini = INITIAL_N
    if mid == "" and coda and not ini:   # 自成音節（m ng）
        return syl
    if not focus:
        return ini + mid + coda
    dim = lambda t: FAINT_ON + t + FAINT_OFF if t else ""
    if focus == "initial":
        return ini + dim(mid + coda)
    if focus == "coda":
        return dim(ini + mid) + coda
    return dim(ini) + mid + coda


def faint_label(lab, focus, nl=False):
    if not focus and not nl:
        return lab
    return " ".join(faint_syllable(w, focus, nl) if re.fullmatch(r"[a-z]+", w) else w for w in lab.split(" "))


def option_face(lab, ex, n, focus=None, row_ex=False, nl=False, cond=None, variants=None):
    if variants:   # 按用戶其他題的答案換讀音：各版都豎排、淡色照題目
        lab = "".join(VAR_ON + c + VAR_SEP + faint_label(t, focus, nl).replace(" ", "\n") for c, t in variants) \
            + VAR_ON + VAR_SEP + faint_label(lab, focus, nl)
    else:
        lab = faint_label(lab, focus, nl)
    if cond:
        lab = COND_ON + "".join(f"{k}{v}" for k, v in cond) + COND_OFF + lab
    if n >= 5:   # 五個選項的卡窄：一字一行（引擎補丁 Kewen.drawLabel 認 \n）；同行有型名的，讀音往上挪、型名在卡底
        face = dict(label=lab.replace(" ", "\n"), size=15)
        if row_ex:
            face.update(text_y=-10)
        if ex:
            face.update(hint=ex, sub=12, hint_up=-8)
        return face
    if not ex:   # 只列讀音（2026-12-20 起各題都是）；一律一字一行（2026-12-20 用戶：統一豎排）
        return dict(label=lab.replace(" ", "\n"), size=15)
    hint = ex.replace(" · ", "\n") if n >= 4 else ex
    return dict(label=lab.replace(" ", "\n"), text_y=-10, hint=hint, size=15, sub=12, hint_up=-16 if "\n" in hint else -8)


# 腔調題選項互相關聯（2026-12-21 用戶）：選項讀音按用戶其他題的答案顯示（詩四選了沒有 zh ch sh，豬書鼠顯示 ziu siu ciu）。
# 例字的詞庫碼從 dist 詞庫找（默認腔讀成第一個選項那個音的碼），用 Lua 的 transform＋display 實算；
# 鍵面寫成幾版：VAR_ON 條件 VAR_SEP 讀音…，引擎補丁 Kewen.drawLabel 挑第一個條件對得上的（空條件＝默認）。
VAR_ON, VAR_SEP = "\ue005", "\ue006"


def _char_codes():
    codes = {}
    for f in DIST.glob("meihui_hakka*.dict.yaml"):
        for line in f.read_text(encoding="utf-8").splitlines():
            t = line.split("\t")
            if len(t) >= 2 and len(t[0]) == 1 and re.fullmatch(r"[a-z]+[0-9]*", t[1]):
                codes.setdefault(t[0], set()).add(toneless(t[1]))
    return codes


def _lua_readings(reqs, alt=None):
    """reqs：[(碼, {設定鍵: 值})] → 本腔注音（transform 第一個值再 display）。
    alt：和 reqs 等長的布爾，真的取第二個值（兩讀都能打的型，選項列的是另一讀，如鬼雷水蕉嶺型 li she），沒有第二個值仍取第一個。"""
    import subprocess
    keys = [k for k in ACCENT_KEYS]
    drv = (f'package.path = "{DIST}/lua/?.lua;" .. package.path\n'
           'rime_api = {get_user_data_dir = function() return "/nonexistent" end}\n'
           'local M = require("meihui_accent_state")\n'
           'for line in io.lines() do\n'
           '  local code, rest = line:match("^(%S+)\\t(.*)$")\n'
           '  local o = {}\n'
           '  for k, v in rest:gmatch("(%a)=(%d)") do o[k] = tonumber(v) end\n'
           '  local x, xau = M.transform(code, o)\n'
           '  io.write(M.display(x, o.r == 1), "\\t", xau and M.display(xau[1], o.r == 1) or "", "\\n")\n'
           'end\n')
    inp = "".join(f"{c}\t" + ",".join(f"{k}={o.get(k, 0)}" for k in keys) + "\n" for c, o in reqs)
    run = subprocess.run(["lua", "-e", drv], input=inp, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    out = run.stdout
    res = [l.split("\t") for l in out.split("\n")[:len(reqs)]]
    assert len(res) == len(reqs), out
    alt = alt or [False] * len(reqs)
    return [r[1] if a and r[1] else r[0] for r, a in zip(res, alt)]


def accent_option_variants():
    """{(題號, 選項號): [(條件, 讀音)…]}：和默認顯示不同的幾版，條件是用戶其他題的設定（如 s1i0）。"""
    import itertools
    codes = _char_codes()
    values = {}
    for k, v in ACCENT_STEPS:
        if k not in ("k", "mode"):
            values.setdefault(k, []).append(v)
    defaults = {k: 0 for k in values}
    out = {}
    for qi, (chip, question, answers, *_) in enumerate(ACCENT_QUESTIONS):
        words0 = answers[0][0].split(" ")
        if len(chip) != len(words0):
            print(f"  腔調題 {chip}：例字數和讀音數不同，選項不關聯")
            continue
        cand = [sorted(codes.get(ch, ())) for ch in chip]
        flat = [(c, defaults) for cs in cand for c in cs]
        got = dict(zip(((c) for c, _ in flat), _lua_readings(flat)))
        pick = []
        for ch, w, cs in zip(chip, words0, cand):
            m = [c for c in cs if got[c] == w]
            if not m:
                print(f"  腔調題 {chip}：{ch} 找不到默認讀 {w} 的碼，選項不關聯")
                break
            pick.append(w if w in m else m[0])
        else:
            for ai, (lab, _, steps) in enumerate(answers):
                own = dict(steps)
                base = {**defaults, **own}
                words = lab.split(" ")
                first = _lua_readings([(c, base) for c in pick])
                second = _lua_readings([(c, base) for c in pick], [True] * len(pick))
                alt = [f != w and t == w for f, t, w in zip(first, second, words)]
                if _lua_readings([(c, base) for c in pick], alt) != words:
                    # 換算裏只算兩讀之一的型（鬼雷水蕉嶺型、紫金型）：至少跟詩四題換 zh ch sh
                    if "s" not in own and re.search(r"\b[zcs]h", lab):
                        flat_s = re.sub(r"\b([zcs])h", r"\1", lab)
                        out[(qi, ai)] = [(f"s{v}", flat_s) for v in values["s"] if v != 0]
                        print(f"  腔調題 {chip} 選項 {lab}：兩讀型，只跟詩四換 zh ch sh")
                    else:
                        print(f"  腔調題 {chip} 選項 {lab}：實算是 {' '.join(first)}，不關聯")
                    continue
                others = [k for k in values if k not in own]
                rel = []
                for k in others:
                    reqs = [(c, {**base, k: v}) for v in values[k] if v != 0 for c in pick]
                    if any(r != w for r, w in zip(_lua_readings(reqs, alt * len(values[k])), words * len(values[k]))):
                        rel.append(k)
                combos = list(itertools.product(*[values[k] for k in rel]))
                if len(combos) > 64:
                    print(f"  腔調題 {chip} 選項 {lab}：牽涉 {rel} 組合太多，不關聯")
                    continue
                reqs = [(c, {**base, **dict(zip(rel, combo))}) for combo in combos for c in pick]
                res = _lua_readings(reqs, alt * len(combos))
                vs = []
                for n, combo in enumerate(combos):
                    text = " ".join(res[n * len(pick):(n + 1) * len(pick)])
                    if text != lab:
                        vs.append(("".join(f"{k}{v}" for k, v in zip(rel, combo)), text))
                if vs:
                    out[(qi, ai)] = vs
    return out


def settings_trime_lines(keymap):
    global VARIANTS
    VARIANTS = accent_option_variants()
    print(f"  腔調題選項關聯：{len(VARIANTS)} 個選項按其他題換讀音")
    P = SettingsPages()
    P.presets["Void"] = '  "preset_keys/Void": {label: " ", send: VoidSymbol}'
    # 1 設置主頁：腔調、鍵盤、調號、App 設置四塊，下面一行“天氣”“詞頻採集”“詞表更新”“軟件更新”
    # 卡片：名字略往上，說明緊貼在名字下面（同設計稿；卡高約 187dp，說明默認在卡底）
    # 更新詞表：打開引擎補丁的 DictUpdate 對話框（rime-android/engine/DictUpdate.java），從網站 /shuru/dict/ 下載新詞表
    P.presets["Dict_update"] = (f'  "preset_keys/Dict_update": {{label: "詞表更新", send: function, command: run, '
                                f'option: "{IME_PACKAGE}/{IME_PACKAGE}.DictUpdate"}}')
    # 詞頻採集：打開引擎補丁的 WordFreq 對話框（rime-android/engine/WordFreq.java），勾選後上屏的漢字詞每滿 100 個打亂上傳
    # 軟件更新：打開引擎補丁的 AppUpdate 對話框（rime-android/engine/AppUpdate.java），比網站 /shuru/app.json，下載新 APK 交系統安裝
    P.presets["App_update"] = (f'  "preset_keys/App_update": {{label: "軟件更新", send: function, command: run, '
                               f'option: "{IME_PACKAGE}/{IME_PACKAGE}.AppUpdate"}}')
    P.presets["Word_freq"] = (f'  "preset_keys/Word_freq": {{label: "詞頻採集", send: function, command: run, '
                              f'option: "{IME_PACKAGE}/{IME_PACKAGE}.WordFreq"}}')
    # 天氣：打開引擎補丁的 Weather 對話框（rime-android/engine/Weather.java），勾了頂欄“拼”改成天氣、溫度、溼度輪流（2026-12-28 用戶）
    P.presets["Weather"] = (f'  "preset_keys/Weather": {{label: "天氣", send: function, command: run, '
                            f'option: "{IME_PACKAGE}/{IME_PACKAGE}.Weather"}}')
    # 卡高 140：名字中心在卡頂下 57dp（text_y −13），說明中心在 80dp（hint 底距 −53，實測 hint 中心＝底上 −hint_up+7）
    P.page("meihui_settings", "設置", [
        P.header("Keyboard_default", "設置"),   # 左上角返回鍵回打字鍵盤，和其他設置頁一致（用戶 2026-12-21）
        # 2026-12-26 加“調號”卡：四張卡，說明兩行
        (140, [dict(label="腔調", hint="按口音\n選讀音", text_y=-13, hint_up=-45, size=16, click=P.go("accent_home"), style=S_CARD, width=25),
               dict(label="鍵盤", hint="分離 · 混打\n26 鍵 · 九宮格", text_y=-13, hint_up=-45, size=16, click=P.go("kb_choose"), style=S_CARD, width=25),
               dict(label="調號", hint="打不打調號\n六調 · 七調", text_y=-13, hint_up=-45, size=16, click=P.go("tone_choose"), style=S_CARD, width=25),
               dict(label="App 設置", hint="主題 · 按鍵音\n振動", text_y=-13, hint_up=-45, size=16, click="Settings", style=S_CARD, width=25)]),
        # 網站有新詞表／新 App：按鈕字右上角紅點（引擎補丁 Kewen.drawLabel 認 !d !a，⚙ 也掛紅點）
        (50, [dict(label="天氣", size=15, click="Weather", style=S_CARD, width=25),
              dict(label="詞頻採集", size=15, click="Word_freq", style=S_CARD, width=25),
              dict(label=COND_ON + "!d" + COND_OFF + "詞表更新", size=15, click="Dict_update", style=S_CARD, width=25),
              dict(label=COND_ON + "!a" + COND_OFF + "軟件更新", size=15, click="App_update", style=S_CARD, width=25)]),
    ])
    # 2 腔調彈窗：全部題目（點一題只改那一題）、恢復默認、從頭逐題
    # 22 題三字一格、每行 7 格太擠（2026-12-21 用戶）：主頁用兩字簡稱（CHIP_SHORT），每行 6 格；單題頁標題仍寫全名
    per = 6
    widths = [17, 16, 17, 17, 16, 17]
    for chip, *_ in ACCENT_QUESTIONS:
        assert chip in CHIP_SHORT or len(chip) <= 2, f"腔調題 {chip} 沒有兩字簡稱（CHIP_SHORT）"
    shorts = [CHIP_SHORT.get(chip, chip) for chip, *_ in ACCENT_QUESTIONS]
    assert len(set(shorts)) == len(shorts), "腔調題簡稱重複"
    chips = [dict(label=short, label_symbol=str(i + 1), size=16, sub=10, sym_x=24, click=P.go(f"accent1_{i}"),
                  style=S_CARD, width=widths[i % per])
             for i, short in enumerate(shorts)]
    P.page("accent_home", "腔調設置", [
        P.header("meihui_settings", "腔調設置", f"共 {N_Q} 題"),
        *[(50, chips[r:r + per] + [dict(label=" ", style=S_PLAIN, width=100 - sum(c["width"] for c in chips[r:r + per]))] * (len(chips[r:r + per]) < per))
          for r in range(0, N_Q, per)],
        (46, [dict(label="恢復默認", size=15, click=P.go("accent_reset"), style=S_FN, width=30),
              dict(label="從第 1 題逐題設置", size=15, click=P.go("accent_0"), style=S_PRI, width=70)]),
    ])
    # 3 題目頁：逐題（accent_<i>，答完到下一題）、單題（accent1_<i>，答完回腔調彈窗）
    # 有的題（官管碗）按上一題的答案顯示不同例子：逐題時上一題的答案直接翻到對應的那一版
    def variants(j):
        return ACCENT_QUESTIONS[j][3] if j < N_Q and len(ACCENT_QUESTIONS[j]) > 3 else {}

    for i, (chip, question, answers, *_) in enumerate(ACCENT_QUESTIONS):
        nxt = f"accent_{i + 1}" if i + 1 < N_Q else "accent_done"

        def then_for(steps, nxt=nxt, nv=variants(i + 1), j=i + 1):
            for (dk, dv) in nv:
                if (dk, dv) in steps:
                    return f"accent_{j}_{dk}{dv}"
            return nxt

        seq_head = P.header("accent_home", f"第 {i + 1}／{N_Q} 題", "跳過 ›", P.go(nxt))
        pages = [(f"accent_{i}", answers, seq_head, True)]
        pages += [(f"accent_{i}_{dk}{dv}", ans, seq_head, True) for (dk, dv), ans in variants(i).items()]
        pages.append((f"accent1_{i}", answers, P.header("accent_home", f"第 {i + 1} 題 · {chip}"), False))
        for kbd, ans, head, seq in pages:
            w = {2: [50, 50], 3: [34, 33, 33], 4: [25, 25, 25, 25], 5: [20] * 5}[len(ans)]
            rows = [head]
            if seq:   # 進度條：已到的格深色（行高要扣掉主題行距 10dp，16 才剩一條細線）
                rows.append((16, [dict(label=" ", style="key_back_color: " + ("hkhint" if j <= i else "bgn") +
                                      ", hilited_key_back_color: " + ("hkhint" if j <= i else "bgn"),
                                      width=round(100 * (j + 1) / N_Q) - round(100 * j / N_Q)) for j in range(N_Q)]))
            rows.append((34, [dict(label=question, size=15, style=S_PLAIN, width=100)]))
            focus, row_ex = question_focus(question), any(ex for _, ex, _ in ans)
            rows.append((110, [dict(option_face(lab, ex, len(ans), focus, row_ex, nl=chip != "泥來", cond=steps,
                                                variants=VARIANTS.get((i, k)) if ans is answers else None),
                                    style=S_CARD, width=w[k],
                                    click=P.act(f"A_{kbd}_{k}", lab, steps, then_for(steps) if seq else "accent_home"))
                               for k, (lab, ex, steps) in enumerate(ans)]))
            P.page(kbd, "腔調設置", rows)
    # 4 完成、5 恢復默認確認
    P.page("accent_done", "腔調設置", [
        (34, [dict(label=" ", style=S_PLAIN, width=100)]),
        (40, [dict(label=f"{N_Q} 題都設好了", size=16, style=S_PLAIN, width=100)]),
        (22, [dict(label="候選和注音已按你的腔調顯示", size=12, style=S_PLAIN + ", " + S_SUB, width=100)]),
        (46, [dict(label="再看一遍", size=15, click=P.go("accent_home"), style=S_FN, width=40),
              dict(label="完成", size=15, click="Keyboard_default", style=S_PRI, width=60)]),
    ])
    defaults = [(k, 0) for k in ACCENT_KEYS if k not in ("k", "T", "Y", "N", "K", "L", "P")]   # 鍵盤、調號設置不動
    P.page("accent_reset", "腔調設置", [
        (34, [dict(label=" ", style=S_PLAIN, width=100)]),
        (40, [dict(label="恢復默認腔調？", size=16, style=S_PLAIN, width=100)]),
        (22, [dict(label=f"{N_Q} 題全部改回梅惠參考音，鍵盤佈局不變", size=12, style=S_PLAIN + ", " + S_SUB, width=100)]),
        (46, [dict(label="取消", size=15, click=P.go("accent_home"), style=S_FN, width=50),
              dict(label="恢復默認", size=15, click=P.act("A_reset", "恢復默認", defaults, "accent_home"), style=S_PRI, width=50)]),
    ])
    # 6 鍵盤彈窗（2026-12-26 用戶改兩層）：上面選普客分離／普客混打（K），下面選客家話佈局（L）、普通話佈局（P）。
    # 紅點＝目前選的。普客混打時：極速客鍵淡掉（點了就改回普客分離），普通話一排淡掉、不畫紅點（混打不用另設）。
    # 一換方案 Trime 就回打字鍵盤，所以每點一項都回打字鍵盤（同調號頁）。
    def kb_pick(name, label, steps):
        n = P.act(name, label, steps, None)
        P.presets[n] = P.presets[n].replace('"}', '{Keyboard_default}"}')
        return n

    def kb_card(lab, hint, cond, click, width, faint_if_mix=False):
        face = (VAR_ON + "K1" + VAR_SEP + FAINT_ON + lab + FAINT_OFF + VAR_ON + VAR_SEP + lab) if faint_if_mix else lab
        return dict(label=COND_ON + cond + COND_OFF + face, hint=hint, size=15, sub=12, text_y=-8 if hint else None,
                    hint_up=-10, click=click, style=S_CARD, width=width)

    def kb_label(lab, mix_lab):
        return dict(label=VAR_ON + "K1" + VAR_SEP + mix_lab + VAR_ON + VAR_SEP + lab, size=12,
                    style=S_PLAIN + ", " + S_SUB, width=100)
    P.page("kb_choose", "鍵盤", [
        P.header("meihui_settings", "鍵盤"),
        (64, [kb_card("普客分離", "客普分開打，按語言鍵切換", "K0", kb_pick("Kb_K0", "普客分離", [("K", 0)]), 50),
              kb_card("普客混打", "不用切換，客普拼音都出字", "K1", kb_pick("Kb_K1", "普客混打", [("K", 1)]), 50)]),
        (24, [kb_label("客家話鍵盤", "普客混打鍵盤")]),
        (64, [kb_card("26 鍵", "全鍵盤", "L0", kb_pick("Kb_L0", "26 鍵", [("L", 0)]), 33.333),
              kb_card("九宮格", "數字鍵打拼音", "L2", kb_pick("Kb_L2", "九宮格", [("L", 2)]), 33.333),
              kb_card("薪典極速客鍵", "只配普客分離", "L1", kb_pick("Kb_L1", "薪典極速客鍵", [("L", 1)]),
                      33.333, faint_if_mix=True)]),
        (24, [kb_label("普通話鍵盤（按語言鍵切到“普”時用）", FAINT_ON + "普通話鍵盤（普客混打不用另設）" + FAINT_OFF)]),
        (56, [kb_card("26 鍵", "", "K0P0", kb_pick("Kb_P0", "普通話 26 鍵", [("P", 0)]), 50, faint_if_mix=True),
              kb_card("九宮格", "", "K0P1", kb_pick("Kb_P1", "普通話九宮格", [("P", 1)]), 50, faint_if_mix=True)]),
    ])
    # 7 調號彈窗（2026-12-26 用戶）：一次選定打不打調號、六調／七調（陸河型）、八調號／順序號。
    # 開關調號、換調類要換方案（帶調號鍵的鍵盤），Trime 一換方案就回打字鍵盤，所以做成單選、一點三項一起設。
    # 不打調號時調類、寫法照舊（候選注音照它寫）。快捷鍵次序：N、Y 先，T 最後（少換一次方案）
    tone_opts = [("不打調號", "注音照樣帶調", [("T", 0)]),
                 ("六調 · 八調號", "1 2 3 5 7 8", [("N", 0), ("Y", 0), ("T", 1)]),
                 ("六調 · 順序號", "1 2 3 4 5 6", [("N", 1), ("Y", 0), ("T", 1)]),
                 ("七調（陸河型）· 八調號", "1 2 3 5 6 7 8", [("N", 0), ("Y", 1), ("T", 1)]),
                 ("七調（陸河型）· 順序號", "1 2 3 4 5 6 7", [("N", 1), ("Y", 1), ("T", 1)])]
    tone_picks = []
    for i, (lab, _, steps) in enumerate(tone_opts):
        name = P.act(f"Tone_pick_{i}", lab, steps, None)
        P.presets[name] = P.presets[name].replace('"}', '{Keyboard_default}"}')
        tone_picks.append(name)

    def tone_card(i, width):
        lab, hint, steps = tone_opts[i]
        cond = "T0" if i == 0 else "".join(f"{k}{v}" for k, v in steps)
        return dict(label=COND_ON + cond + COND_OFF + lab, hint=hint, size=15, sub=12, text_y=-8, hint_up=-10,
                    click=tone_picks[i], style=S_CARD, width=width)
    P.page("tone_choose", "調號", [
        P.header("meihui_settings", "調號"),
        (60, [tone_card(0, 100)]),
        (60, [tone_card(1, 50), tone_card(2, 50)]),
        (60, [tone_card(3, 50), tone_card(4, 50)]),
        (26, [dict(label="七調的陰去、陽去按漢字音典陸河、海陸腔逐字定", size=11,
                   style=S_PLAIN + ", " + S_SUB, width=100)]),
    ])
    return P.lines + list(P.presets.values())


# ── Trime 鍵盤────────────────────────────────────
# 客 26 鍵：QWERTY，q r j x 鍵面仍是原字母（大字），上排小字“ch 1”“ng 4”“zh +”“sh "”：聲母淡紅、長按字照常灰；
# 送原字母、靠拼寫規則認作 ng zh ch sh；普、英：標準 QWERTY。
# 小字位置：長按字（label_symbol）在上排右側；聲母放在 hint（本在鍵底），整個抬到長按字左邊同一行。
# hint、label_symbol 分開配色靠引擎補丁（patch_engine.sh [2c]）：label_symbol＝hilited_key_symbol_color，hint＝key_symbol_color。
QWERTY = ["qwertyuiop", "asdfghjkl", "zxcvbnm"]
HAKKA26 = {"q": "ch", "r": "ng", "j": "zh", "x": "sh"}
# 小字按腔調藏（引擎 Kewen.drawSymbol）：詩四 s≠0（沒有翹舌）、香寫 p=2（寫香不分，j q x 自己拼 xia ji）藏 zh ch sh；
# 一姨影 r=1（r 自己是聲母）藏 ng。藏了照樣能當 zh ch sh ng 打（2026-12-21 用戶）
# 長按／上滑（鍵面上角小字，仿 Gboard）：第一排數字，二三排常用符號
QWERTY_LONG = {**{c: str((i + 1) % 10) for i, c in enumerate("qwertyuiop")},
               **dict(zip("asdfghjkl", "@#$_&-+()")), **dict(zip("zxcvbnm", "*\"':;!?"))}
FN_COLORS = "key_back_color: bgn, key_text_color: tgn, hilited_key_back_color: gnb, hilited_key_text_color: tgn"
DARK_FN = "key_back_color: bbs, key_text_color: tbs, hilited_key_back_color: gnb, hilited_key_text_color: tgn"
# 上排小字位置（sp；模擬器量得：鍵高約 51dp，hint 基線比 label_symbol 低 39）
SYM_X = 8             # 長按字放上排右側（Trime 默認居中）
HINT_UP = -39         # hint 抬到和長按字同一基線
HINT_X = -3           # 聲母在長按字左邊
SYM_POS = f'key_symbol_offset_x: "{SYM_X}"'
INITIAL_HINT = f'key_symbol_color: hkhint, key_hint_offset_x: "{HINT_X}", key_hint_offset_y: "{HINT_UP}"' 
ICON_SHIFT = "ic@apple_keyboard_shift"
ICON_BACK = "ic@backspace_outline"
# 底排各模式：語言鍵（鍵面＝當前語言，點＝下一個；上方小地球＝長按彈系統“選擇輸入法”框）、空格字、，。
# 英文狀態下 Trime 鍵面不用鍵自己的 label，改顯示動作的 label，所以每個鍵面要有自己的動作（Lang_*、Space_*）。
MODES = {
    "mix": {"lang": "Lang_mix", "space": "Space_mix",
            "comma": ("，", ","), "period": ("。", ".")},
    "hakka": {"lang": "Lang_hakka", "space": "Space_hakka",
              "comma": ("，", ","), "period": ("。", ".")},
    "putong": {"lang": "Lang_putong", "space": "Space_putong",
               "comma": ("，", ","), "period": ("。", ".")},
    "en": {"lang": "Lang_en", "space": "Space_en",
           "comma": (",", ","), "period": (".", ".")},
}
# 長按，。的彈出面板；英文另一套（半形）。上角小字＝面板第一項（正上方、鬆手默認那個）
POPUP_EN = {"comma": ['"', "'", ";", ":", "(", ")", "-", "/"],
            "period": ["?", "!", "@", "#", "&", "%", "*", "…"]}
# 底排文字鍵一律 15sp（?123、語言鍵、空格字；數字鍵盤“符”“返回”、符號頁“123”“空格”同）；，。是符號，同字母 20
FN_TEXT_SIZE = '"15"'
GLOBE_SIZE = '"12"'        # 語言鍵上方小地球（label_symbol 的圖標按 symbol_text_size 畫，主題默認 10 太小）
GLOBE_DOWN = 3             # 小地球往下挪 3sp：原位置貼着鍵的上沿（12-21 用戶）
# 底排的字整排下移 3sp（單位 sp，正數向下）：語言鍵頂上有小地球、，。頂上有小字，居中會顯得頂部擠
LOW = "key_text_offset_y: 3"



def bottom_row(mode):
    m = MODES[mode]
    pop = POPUP if mode != "en" else POPUP_EN
    out = [f'      - {{label: "?123", click: Keyboard_number, key_text_size: {FN_TEXT_SIZE}, {LOW}, key_back_color: num, key_text_color: ntb, hilited_key_back_color: gnb, hilited_key_text_color: tgn, width: 14}}',
           ]
    lang = (f'      - {{click: {m["lang"]}, long_click: IME_switch, label_symbol: "ic@web", '
            f'key_text_size: {FN_TEXT_SIZE}, symbol_text_size: {GLOBE_SIZE}, key_symbol_offset_y: "{GLOBE_DOWN}", {LOW}, {FN_COLORS}, width: 12}}')
    space = (f'      - {{click: {m["space"]}, long_click: Keyboard_settings, swipe_left: Left, swipe_right: Right, '
             f'label_symbol: " ", key_text_size: {FN_TEXT_SIZE}, {LOW}, key_back_color: bkg, key_text_color: tkg, '
             f'hilited_key_back_color: bgn, hilited_key_text_color: tgn, width: 40}}')
    punct = {}
    for k in ("comma", "period"):
        label, send = m[k]
        items = pop[k]
        hint = "…" if items[0] == "……" else items[0]
        punct[k] = (f"      - {{label: {q(label)}, click: {q(send)}, popup: [{', '.join(q(s) for s in items)}], "
                    f"label_symbol: {q(hint)}, {LOW}, {FN_COLORS}, width: 10}}")
    out += [lang, punct["comma"], space, punct["period"]]   # 語言鍵第二，逗號緊貼空格左邊
    out.append("      - {click: Return, key_back_color: benter, key_text_color: tenter, "
               "hilited_key_back_color: benter, hilited_key_text_color: tenter, width: 14}")
    return out


# ── 調號鍵（2026-12-26 用戶：另加一排）──
# 鍵送調類快捷鍵（TONE_CHORD，八調號寫法），Lua 按設定換成用戶那套調號；鍵面數字按設定 N 換（引擎 Kewen.drawLabel 認 VAR）。
TONE_ROW_HEIGHT = None   # 40 太矮：數字和下面的調類名疊在一起（模擬器實測），用默認行高 50，同九宮格


def tone_seq(n):
    """六調／七調鍵盤上各調類的順序號。"""
    return {c: str(i + 1) for i, c in enumerate(TONE_NAMES[n])}


def tone_face(n, cat):
    """調號鍵鍵面：設定 N＝1 寫順序號，默認寫八調號。"""
    return VAR_ON + "N1" + VAR_SEP + tone_seq(n)[cat] + VAR_ON + VAR_SEP + cat


def tone_key(n, cat, width, height=None):
    """九宮格的調號鍵（數字鍵已拿來打字母，送調類快捷鍵）。只寫數字、不寫調名（2026-12-26 用戶）。"""
    h = f", height: {height}" if height else ""
    return (f"      - {{label: {q(tone_face(n, cat))}, click: Tone_{cat}, "
            f'key_text_size: "18", width: {width}{h}}}')


def tone_row(n):
    cats = list(TONE_NAMES[n])
    return [tone_key(n, c, round(100 / len(cats), 3), TONE_ROW_HEIGHT) for c in cats]


def digit_row():
    """26 鍵、薪典極速客鍵的調號排＝數字鍵 1–9、0（2026-12-26 用戶）：打字時數字接在拼音後當調號
    （用戶自己那套調號，Lua 照設定比），沒在打字時直接上屏數字（方案 initials 不含數字）。"""
    h = f", height: {TONE_ROW_HEIGHT}" if TONE_ROW_HEIGHT else ""
    return [f'      - {{label: "{d}", click: "{d}", key_text_size: "18", width: 10{h}}}' for d in "1234567890"]


def qwerty_keyboard(kid, name, mode, ascii_mode, letters=None, tones=None):
    letters = letters or {}
    lines = [f'  "preset_keyboards/{kid}":', f"    name: {name}", "    author: 薪典 c.syndict",
             f"    ascii_mode: {ascii_mode}",
             "    reset_ascii_mode: true   # 不寫則沿用上次離開這塊鍵盤時的中英狀態，普通話鍵盤會變成打英文"]
    if not ascii_mode:
        lines.append("    ascii_keyboard: meihui_en")
    lines += ["    label_transform: none", "    width: 10", "    height: 50", "    keys:"]
    if tones:
        lines += digit_row()
    for r, row in enumerate(QWERTY):
        if r == 1:
            lines.append("      - {width: 5}")
        if r == 2:
            if ascii_mode:
                lines.append(f'      - {{label: "{ICON_SHIFT}", click: Shift_L, {DARK_FN}, width: 15}}')
            else:   # 客／普不用大寫：⇧ 位換成音節分隔鍵（長按、上滑出 /，同薪典極速客鍵）
                lc = LONG_CLICK["separator"]
                lines.append(f"      - {{label: \"'\", click: \"'\", long_click: {lc}, swipe_up: {lc}, {DARK_FN}, width: 15}}")
        for c in row:
            ini = letters.get(c)
            lc = QWERTY_LONG[c]
            # 客家話聲母（淡紅小字）。加了調號排 Trime 把五排壓進原來四排的高度，偏移跟着按 4/5 縮（不縮小字跑到鍵外）
            ih = INITIAL_HINT if not tones else INITIAL_HINT.replace(f'"{HINT_UP}"', f'"{round(HINT_UP * 4 / 5)}"')
            hint = f", hint: {q(ini)}, {ih}" if ini else ""
            lines.append(f"      - {{label: {q(c)}, click: {q(c)}{hint}, long_click: {q(lc)}, swipe_up: {q(lc)}, {SYM_POS}, width: 10}}")
        if r == 1:
            lines.append("      - {width: 5}")
        if r == 2:
            lines.append(f'      - {{label: "{ICON_BACK}", click: BackSpace, long_click: Escape, swipe_left: Escape, '
                         f'label_symbol: " ", {DARK_FN}, width: 15}}')
    return lines + bottom_row(mode)


GLIDE_FILE = "meihui_glide.txt"
# 安卓 APK 的應用 ID（rime-android/patch_engine.sh 換的），設置頁“詞表更新”“軟件更新”按它找 DictUpdate、AppUpdate 對話框
IME_PACKAGE = "com.syndict.kewen"
# 詞庫檔佈局：每個檔由哪幾塊組成，順序＝主詞庫 import_tables 的順序。
# 塊：meizhou 梅州詞表、huiyang 惠陽聲、auto 明月詞自動注音。
# 一個檔有幾塊就各成一段（段頭“# ── 塊：名 …”），塊內照常按詞頻排；塊與塊已去重（同詞同碼只留在前面的塊）。
# 2026-12-21 用戶：梅州詞表對外是一個詞表，檔裏不分段。
DICT_LAYOUT = {
    "meihui_hakka_meizhou": ["meizhou"],
    "meihui_hakka_huiyang": ["huiyang"],
    "meihui_hakka_auto": ["auto"],
}
BLOCK_TITLES = {
    "meizhou": "梅州詞表",
    "huiyang": "惠陽聲（網站詞表 12，讀音摺合成梅惠聲；data/huiyang_forms.tsv）",
    "auto": "明月拼音詞自動注音",
}
# App 內“詞表更新”能換的數據檔（不含方案、Lua：那些改了要出新 APK）。make_dict_update.py 按主詞庫的 import_tables＋這兩個出網站更新包。
DATA_VERSION_FILE = "meihui_dict_version.txt"
DATA_TEXT_FILES = ["meihui_putong_note.txt", "meihui_glide.txt", QU_FILE]
UPDATABLE_FILES = ["meihui_hakka.dict.yaml", *(f"{n}.dict.yaml" for n in DICT_LAYOUT), *DATA_TEXT_FILES]


def write_qu():
    """七調（陸河型）陰去／陽去表：data/qu_yinyang.tsv（make_qu.py 從音典生成）→ dist/meihui_qu.txt（字<Tab>5／6／56）。"""
    rows = [l.split("\t") for l in (DATA / "qu_yinyang.tsv").read_text(encoding="utf-8").splitlines()[2:] if l]
    (DIST / QU_FILE).write_text("# 七調陰去 5／陽去 6（音典陸河、臺灣海陸腔；音典沒收的按《廣韻》清濁推；沒列的字 5、6 都認），由 gen.py 生成\n"
                                + "".join(f"{r[0]}\t{r[1]}\n" for r in rows), encoding="utf-8")
    return len(rows)


def write_data_version():
    """dist/meihui_dict_version.txt：“版本<Tab>內容摘要”。數據檔內容沒變就沿用舊版本號（重跑 gen.py 不算新版）。
    版本號是生成時刻（北京時間）YYYYMMDD-HHMM，App 拿它和網站比新舊；APK 打包時帶一份（repack.sh）。"""
    import datetime
    import hashlib
    h = hashlib.sha256()
    for name in UPDATABLE_FILES:
        h.update(name.encode() + b"\0" + hashlib.sha256((DIST / name).read_bytes()).digest())
    digest = h.hexdigest()
    path = DIST / DATA_VERSION_FILE
    old = path.read_text(encoding="utf-8").split() if path.exists() else []
    if len(old) >= 2 and old[1] == digest:
        return old[0]
    version = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y%m%d-%H%M")   # 北京時間
    path.write_text(f"{version}\t{digest}\n", encoding="utf-8")
    return version


def rime_algebra(rules: str, codes):
    """照 Rime 拼寫運算（xform 換掉、derive 另加、erase 刪）算出所有打法。"""
    out = set(codes)
    for line in rules.splitlines():
        line = line.strip()
        if not line.startswith("- "):
            continue
        op, pat, rep, *_ = line[2:].split("/")
        rx = re.compile(pat)
        rep = re.sub(r"\$(\d)", r"\\g<\1>", rep)
        if op == "erase":
            out = {c for c in out if not rx.search(c)}
            continue
        new = set()
        for c in out:
            t = rx.sub(rep, c) if rx.search(c) else None
            if op == "xform":
                new.add(t if t is not None else c)
            else:
                new.add(c)
                if t is not None:
                    new.add(t)
        out = new
    return out


def write_glide(site_marked, auto_marked):
    """滑行輸入用的音節表（meihui_accent_processor.lua 讀）：音節、h＝客家話／p＝普通話、用字頻次。
    客家話記詞庫碼（梅惠音），由 Lua 按用戶腔調換算成能打的拼法；普通話記拼音。
    頻次＝讀這個音的單字在八股文裏的次數之和（又讀、另加讀音不算），反映實際用得多不多。"""
    char_counts = load_char_counts()
    count = Counter()
    for marked in (site_marked, auto_marked):
        for (word, code), weight in marked.items():
            if len(word) == 1 and " " not in code and weight >= 1:
                count[code] += char_counts.get(word, 0)
    # 客家話存詞庫碼（梅惠音），Lua 按用戶腔調換算成本腔各種打法
    hakka = Counter({syl: n + 1 for syl, n in count.items() if re.fullmatch(r"[a-z]+", syl)})
    # 普通話：單字按用字頻次分到各讀音（有百分比的按比例，沒有的平分）
    readings = defaultdict(list)
    for line in (DATA / "luna_pinyin.dict.yaml").read_text(encoding="utf-8").split("\n...\n", 1)[1].splitlines():
        cols = line.split("\t")
        if len(cols) >= 2 and not line.startswith("#") and len(cols[0]) == 1 and re.fullmatch(r"[a-z]+", cols[1]):
            pct = cols[2].strip() if len(cols) > 2 else ""
            readings[cols[0]].append((cols[1], float(pct[:-1]) / 100 if pct.endswith("%") else None))
    putong = Counter()
    for ch, rs in readings.items():
        n = char_counts.get(ch, 0)
        known = sum(r[1] for r in rs if r[1] is not None)
        rest = [r for r in rs if r[1] is None]
        for sp, share in rs:
            putong[sp] += n * (share if share is not None else max(1 - known, 0) / len(rest))
    putong = Counter({k: int(v) + 1 for k, v in putong.items()})
    rows = [f"{sp}\th\t{n}" for sp, n in sorted(hakka.items())] + [f"{sp}\tp\t{n}" for sp, n in sorted(putong.items())]
    (DIST / GLIDE_FILE).write_text("# 滑行輸入音節表，由 gen.py 生成\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return len(hakka), len(putong)


def kj_keyboard(keymap, tones=None):
    """薪典極速客鍵：keymap 的三排主鍵（oiaue 那套），底排同 26 鍵；tones＝6／7 加一排調號鍵。"""
    kid = SCHEMA_K + (f"_t{tones}" if tones else "")
    lines = [f'  "preset_keyboards/{kid}":', "    name: 薪典極速客鍵" + (f"·{tones}調調號" if tones else ""), "    author: 薪典 c.syndict",
             "    ascii_mode: 0", "    reset_ascii_mode: true", "    ascii_keyboard: meihui_en",
             "    label_transform: none", "    width: 10",
             "    height: 50", "    keys:"]
    if tones:
        lines += digit_row()
    for row in keymap["cells"][:3]:
        for c in row:
            if c.get("g"):
                lines.append(f"      - {{width: {c['w']}}}")
            elif c["t"] == "fn":
                f = c["f"]
                if f == "shift":
                    lines.append(f'      - {{label: "{ICON_SHIFT}", click: Shift_L, {DARK_FN}, width: {c["w"]}}}')
                elif f == "backspace":
                    lines.append(f'      - {{label: "{ICON_BACK}", click: BackSpace, long_click: Escape, swipe_left: Escape, '
                                 f'label_symbol: " ", {DARK_FN}, width: {c["w"]}}}')
                elif f == "separator":
                    lc = LONG_CLICK["separator"]
                    lines.append(f"      - {{label: \"'\", click: \"'\", long_click: {lc}, swipe_up: {lc}, {DARK_FN}, width: {c['w']}}}")
                else:
                    raise AssertionError(f"薪典極速客鍵主鍵區有未知功能鍵 {f}")
            else:
                lc = LONG_CLICK.get(c["o"])
                extra = f", long_click: {q(lc)}, swipe_up: {q(lc)}" if lc else ""
                lines.append(f"      - {{label: {q(c['k'])}, click: {q(c['o'])}{extra}, {SYM_POS}, width: {c['w']}}}")
    return lines + bottom_row("hakka")


# 九宮格（2026-12-26 用戶）：中間 3×3 數字鍵（1＝分音節 '），左欄標點、右欄退格／重輸；
# 帶調號的版本上面加一排調號鍵（同 26 鍵；原先放右邊一欄，用戶嫌擠），底排同 26 鍵。
# 客家話、普客混打、普通話各一塊（mode＝hakka／mix／putong，底排語言鍵跟着換）。
# 數字鍵送 2–9（九宮格方案的 alphabet），長按不出數字（數字會被當成字母）：數字到 ?123 打。
T9_LETTERS = ["", "abc", "def", "ghi", "jkl", "mno", "pqrs", "tuv", "wxyz"]
T9_LEFT = ["、", "？", "！"]
T9_KB = {"hakka": (SCHEMA_T9, "客家話·九宮格"), "mix": (SCHEMA_MIX9, "普客混打·九宮格"),
         "putong": (SCHEMA_PT9, "普通話·九宮格")}


def t9_keyboard(tones=None, mode="hakka"):
    base, title = T9_KB[mode]
    kid = base + (f"_t{tones}" if tones else "")
    lines = [f'  "preset_keyboards/{kid}":', f"    name: {title}" + (f"·{tones}調調號" if tones else ""), "    author: 薪典 c.syndict",
             "    ascii_mode: 0", "    reset_ascii_mode: true", "    ascii_keyboard: meihui_en",
             "    label_transform: none", "    width: 10", "    height: 50", "    keys:"]
    if tones:
        lines += tone_row(tones)
    side, num, right = 15, 23, 16   # 一排：左欄＋三個數字鍵＋右欄
    for r in range(3):
        lines.append(f"      - {{label: {q(T9_LEFT[r])}, click: {q(T9_LEFT[r])}, {FN_COLORS}, width: {side}}}")
        for c in range(3):
            d = r * 3 + c + 1
            if d == 1:
                lines.append(f"      - {{label: \"分詞\", label_symbol: \"1\", click: \"'\", key_text_size: \"16\", width: {num}}}")
            else:
                lines.append(f"      - {{label: {q(T9_LETTERS[d - 1])}, label_symbol: \"{d}\", click: \"{d}\", width: {num}}}")
        if r == 0:
            lines.append(f'      - {{label: "{ICON_BACK}", click: BackSpace, long_click: Escape, swipe_left: Escape, '
                         f'label_symbol: " ", {DARK_FN}, width: {right}}}')
        elif r == 1:
            lines.append(f'      - {{label: "重輸", click: Escape, key_text_size: "15", {DARK_FN}, width: {right}}}')
        else:
            lines.append(f'      - {{label: "：", click: "：", {FN_COLORS}, width: {right}}}')
    return lines + bottom_row(mode)


def write_trime(keymap):
    hakka = f"{{{accent_chord('mode', 'hakka')}}}"
    putong = f"{{{accent_chord('mode', 'putong')}}}"
    lines = [
        "# Rime trime.custom.yaml",
        "# 由 gen.py 生成；同文 Trime 及採同文主題格式的 Rime 前端使用。",
        "#",
        "# 佈局 ID 等於方案 schema_id，Trime 切到該方案就換該鍵盤：",
        f"#   {SCHEMA_ID}＝客家話 26 鍵（r→ng，j q x→zh ch sh）；{SCHEMA_K}＝薪典極速客鍵；",
        f"#   {SCHEMA_MIX}＝普客混打 26 鍵（同客家話 26 鍵）；{SCHEMA_PT}＝普通話（明月）26 鍵；meihui_en＝英文 26 鍵（ascii_mode）。",
        "# 底排：?123 客／普／混／英 ， 空格 。 回車。語言鍵點＝下一個（客→普→英→客；普客混打只有混→英→混），長按＝選輸入法（鍵上小地球）。",
        "# 頂欄 ⚙ 與長按空格開設置頁 meihui_settings：腔調設置、客家話鍵盤（普客分離／普客混打／薪典極速客鍵）、輸入法 App 設置。",
        "# 主題＝仿 Gboard（rime-android/theme），數字九宮格用主題自帶，頂欄、符號頁、emoji 頁由 rime-android/theme/gboard_parts.py 生成。",
        "patch:",
    ]
    lines += qwerty_keyboard(SCHEMA_ID, "客家話·26鍵", "hakka", 0, HAKKA26)
    lines += qwerty_keyboard(SCHEMA_MIX, "普客混打·26鍵", "mix", 0, HAKKA26)
    lines += qwerty_keyboard(SCHEMA_PT, "普通話·26鍵", "putong", 0)
    lines += qwerty_keyboard("meihui_en", "English", "en", 1)
    for n in TONE_KBS:   # 帶調號鍵的版本（設定 T＝1）
        lines += qwerty_keyboard(f"{SCHEMA_ID}_t{n}", f"客家話·26鍵·{n}調調號", "hakka", 0, HAKKA26, n)
        lines += qwerty_keyboard(f"{SCHEMA_MIX}_t{n}", f"普客混打·26鍵·{n}調調號", "mix", 0, HAKKA26, n)
    for n in (None, *TONE_KBS):
        lines += kj_keyboard(keymap, n)
        lines += t9_keyboard(n)
        lines += t9_keyboard(n, "mix")
    lines += t9_keyboard(None, "putong")
    lines += [f'  "preset_keys/Tone_{c}": {{label: "{c}", functional: false, send: {TONE_CHORD.format(n=c)}}}' for c in TONE_CATS]
    # 語言鍵、空格的動作（label＝鍵面字）
    lines += [
        "  # 語言鍵：客→普→英→客。切方案靠 Lua（meihui_accent_processor）收快捷鍵；再補一個“返回”讓 Trime 換回該方案的鍵盤",
        f'  "preset_keys/Lang_hakka": {{label: "客", functional: false, text: "{putong}{{Keyboard_default}}"}}',
        f'  "preset_keys/Lang_putong": {{label: "普", functional: false, send: Eisu_toggle, select: meihui_en}}',
        "  # 普客混打本身就能打普通話：語言鍵寫“混”，只在混、英之間切（英鍵切回客家話＝回到混打）",
        f'  "preset_keys/Lang_mix": {{label: "混", functional: false, send: Eisu_toggle, select: meihui_en}}',
        f'  "preset_keys/Lang_en": {{label: "英", functional: false, text: "{hakka}{{Keyboard_default}}"}}',
        '  "preset_keys/Space_hakka": {label: "梅惠客家話", functional: false, repeatable: false, send: space}',
        '  "preset_keys/Space_putong": {label: "普通話", functional: false, repeatable: false, send: space}',
        '  "preset_keys/Space_mix": {label: "普客混打", functional: false, repeatable: false, send: space}',
        '  "preset_keys/Space_en": {label: "English", functional: false, repeatable: false, send: space}',
        "  # 語言鍵長按：主題自帶 IME_switch（不寫 select）彈系統“選擇輸入法”框；",
        "  # 模擬器實測，別信 jadx 反編譯出來的條件（是反的）。",
        '  "preset_keys/IME_switch/label": "ic@web"',
        f'  "preset_keys/BackSpace/label": "{ICON_BACK}"',
        f'  "preset_keys/Shift_L/label": "{ICON_SHIFT}"',
        '  "preset_keys/space/label": " "',
        '  "preset_keys/Keyboard_number/label": "?123"  # 英文鍵盤上 ?123 鍵顯示的是動作 label',
        "  # 設置頁（頂欄 ⚙、長按空格）：見 settings_trime_lines",
        '  "preset_keys/Keyboard_settings": {label: "設置", send: Eisu_toggle, select: meihui_settings}',
    ]
    lines += settings_trime_lines(keymap)
    lines += [
        "  # 鍵字 20、多字元標籤（sh、ng、極速客鍵的韻尾鍵）18；鍵盤層級的 key_long_text_size Trime 不認，只能改全局",
        '  "style/key_text_size": 20',
        '  "style/key_long_text_size": 18',
        "  # 每換一個輸入框，按當前鍵盤的 ascii_mode 重置中英（客／普＝中文）",
        '  "style/reset_ascii_mode_on_focus_change": true',
    ]
    (DIST / "trime.custom.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")


# 2026-12-21 用戶：龍、隆 所有詞（梅州詞表、惠陽聲、明月）lung／liung 兩讀都能打；另一讀詞頻取一半
BOTH_READINGS = {"龍": ("lung", "liung"), "隆": ("lung", "liung")}


def add_both_readings(entries):
    out = Counter(entries)
    for (word, code), w in entries.items():
        syls = code.split(" ")
        if len(syls) != len(word) or not any(ch in BOTH_READINGS for ch in word):
            continue
        opts = [BOTH_READINGS[ch] if ch in BOTH_READINGS and syl in BOTH_READINGS[ch] else (syl,)
                for ch, syl in zip(word, syls)]
        for combo in itertools.product(*opts):
            key = (word, " ".join(combo))
            if key not in entries:
                out[key] = max(out.get(key, 0), round(w / 2, 3))
    return out


# ── 聲調（2026-12-25 用戶：詞表恢復聲調，每個音節都要有調）──────────────
# 內部（腔調標記、又讀、去重、試打、旁注）一律用不帶調的碼；只在寫詞庫時逐音節補上八調號（tone_code）。
# 每個音節按下面次序取調，先取到的算（pick_tone；依據寫進 report/聲調判斷.tsv）：
#   1. 詞：站上說法（meihui_forms 帶調）同詞同碼的，直接用；記了幾個調的（多義）各出一個碼；
#   2. 梅州／惠陽說法表的源讀音（同位置音節），直接對應（2026-12-25 用戶：網站詞都注好音）：
#      讀音摺合成梅惠的（how 欄 · 摺），調也摺合成梅惠字表的調；保留源讀法的（留）直接用源讀音的調；
#   3. 字表裏該字這個音只有一個調；
#   4. 詞裏含的站上說法（無意思 含 意思 i5 sii5）；
#   5. 普通話對應（本字）：CC-CEDICT 裏這個字在這個詞（或含它的最長詞）的普通話調（要 yao1→iau1、yao4→iau5），
#      對應關係拿站上說法訓練（惠陽源讀音不算）；
#   6. 站上說法裏這個字這個音最常見的調（過 guo5）；
#   7. 字表取音優先序第一個（同網站翻譯首選）。
# 盲測（2026-12-25，站上說法裏字表有兩個以上調的字，留一法藏掉本詞）：準確率約 84%，只用字表首選是 73.5%；
#   普通話對應（本字）87%、站上詞常見調 74%、含站上說法 97%。試過全部字的普通話調類對應（45%），不如字表首選，撤了。
# 字表沒這個音的（訓讀、腔調另加的打法），候選調先取站上詞裏見過的，再取該字字表的調，都沒有就取全部舒聲／入聲調。
# 入聲韻（b d g 尾）只配 7 8，舒聲只配 1 2 3 5；0（輕聲）只取第 1 條。
# 拼寫規則第一條 xform/[0-9]+$// 去掉調號，打法不變；Lua 篩候選前也先去掉，注音照帶調顯示。
TONE_DIGITS = "123578"
USER_TONES = {("邇", "le"): "2", ("遐", "gai"): "2",   # 用戶指定（USER_COMMON 那批：邇 le2 這、遐 gai2 那）
              ("嗯", "ng"): "3"}                       # 2026-12-25 用戶：嗯 同 n3
SINGLE_TONES = {("要", "iau"): "5"}                    # 單字詞專用（2026-12-25 用戶：要 一般就是 iau5）
# 按詞指定（含這個詞的也算）：詞 → 各字的 (音, [調…])，第一個是首選、其餘另出一條（詞頻減半）；None＝不管
WORD_TONE_RULES = {"意思": [None, ("sii", ["5", "1"])],
                   # 號 默認 hau5（DEFAULT_TONES），哭喊義仍 hau2
                   "號叫": [("hau", ["2"]), None], "號哭": [("hau", ["2"]), None], "號啕": [("hau", ["2"]), None], "號喪": [("hau", ["2"]), None],
                   "哀號": [None, ("hau", ["2"])], "呼號": [None, ("hau", ["2"])], "怒號": [None, ("hau", ["2"])], "哭號": [None, ("hau", ["2"])]}   # 2026-12-25 用戶：意思 sii5 首選
DEFAULT_TONES = {("要", "iau"): "5", ("號", "hau"): "5"}  # 推不出時代替字表首選（重要 iau5；字表首選是 iau1）；號 2026-12-28 用戶：符號 hau5（信號、號碼也是）
SRC_VS_TABLE = Counter()                               # 源讀音調和字表唯一調不同的（直接用源讀音）
ORIGIN = {}                          # 標記後的 (詞, 碼) → 標記前的 (詞, 碼)，mark_entries 記
WORD_TONES = {}                      # (漢字串, 不帶調碼) → [{調}…]（站上說法）
SRC_TONES = {}                       # 同上（梅州／惠陽說法表源讀音）
SRC_HOW = {}                         # 同上鍵 → 各音節摺合說明（· 字表同音、摺 按對應摺合、留 保留源讀法）
TABLE_TONES = {}                     # (字, 音) → [調…]，按字表取音優先序
SEEN_TONES = defaultdict(Counter)    # (字, 音) → 站上詞、源讀音裏見過的調（只用來湊候選調）
SITE_SEEN = defaultdict(Counter)     # (字, 音) → 站上說法裏的調次數（梅惠音）
CHAR_TONES_ALL = {}                  # 字 → [調…]（字表各讀音的調，按優先序）
SITE_BY_CHAR = defaultdict(list)     # 字 → [(站上說法, [音], [{調}])]（兩字以上）
MAND, MAND_CHAR = {}, {}             # CC-CEDICT：繁體詞 → [[普通話調…]]；字 → {調}
TONE_K = defaultdict(Counter)        # (字, 音, 普通話調) → 客家調次數（只用站上說法訓練：惠陽源讀音的調不一定是梅惠的）
TONE_HOW = Counter()
# 試過舒聲按普通話調類直接對（1→1 2→2 3→3 4→5）：盲測 45–51%，不如不用，撤了。
TONE_LOG = {}                        # (詞庫, 依據, 字, 音, 調) → [次數, 例詞…]
TONE_DICT = [""]                     # 正在寫的詞庫（write_dict 設）


def split_tone(syl: str):
    m = re.fullmatch(r"([a-z]+)([0-9]*)", syl)
    return (m.group(1), m.group(2)) if m else (syl, "")


def checked(syl: str):
    return bool(re.search(r"[bd]$|[^n]g$", syl))


def tone_ok(syl: str, tone: str):
    return tone == "0" or (len(tone) == 1 and tone in TONE_DIGITS and (tone in "78") == checked(syl))


def unmark(syl: str):
    """mark_hao 等標記（sz、w、x、yu、ny、yen、yau、aeng、ao…）還原成梅惠音，只用來查調。"""
    s = "s" + syl[2:] if syl.startswith("sz") else syl
    s = s.replace("w", "i").replace("x", "")
    s = {"ngyu": "ng"}.get(s, re.sub(r"^(zh|ch|sh)yu$", r"\1u", s))
    s = re.sub(r"^ny", "ng", s)
    s = re.sub(r"yen$", "ien", s)
    s = re.sub(r"yau$", "iau", s)
    s = re.sub(r"ae(ng|n)$", "ang", s)
    s = re.sub(r"ae[gd]$", "ag", s)
    return re.sub(r"ao$", "au", s)


def han_align(word: str, n: int):
    """詞和音節對得上的漢字串：字數＝音節數就是原詞；帶標點的句子（做麼咹子吶？）去掉非漢字再對。"""
    if len(word) == n:
        return word
    h = "".join(ch for ch in word if is_han(ch))
    return h if len(h) == n else None


def _add_word_tones(table, word, toned_syls):
    h = han_align(word, len(toned_syls))
    if not h:
        return
    pairs = [split_tone(s) for s in toned_syls]
    key = (h, " ".join(b for b, _ in pairs))
    old = table.get(key) or [set() for _ in pairs]
    table[key] = [o | ({t} if tone_ok(b, t) else set()) for o, (b, t) in zip(old, pairs)]


def load_mandarin_tones():
    if not CEDICT_FILE.exists():
        raise SystemExit(f"缺 {CEDICT_FILE}")
    for line in open(CEDICT_FILE, encoding="utf-8"):
        m = re.match(r"(\S+) \S+ \[([^\]]+)\]", line)
        if not m:
            continue
        word, syls = m.group(1), m.group(2).lower().split()
        if len(word) != len(syls) or not all(re.fullmatch(r"[a-zü:]+[1-5]", x) for x in syls):
            continue
        tones = [x[-1] for x in syls]
        MAND.setdefault(word, []).append(tones)
        if len(word) == 1:
            MAND_CHAR.setdefault(word, set()).add(tones[0])


def mandarin_tone(h: str, i: int):
    """h[i] 在這個詞裏的普通話調：含它的最長 CEDICT 詞（輕聲不算，往短的找），再不行看單字只有一個調的。"""
    for n in range(min(len(h), 8), 1, -1):
        for st in range(max(0, i - n + 1), min(i, len(h) - n) + 1):
            rs = MAND.get(h[st:st + n])
            if rs:
                ts = {r[i - st] for r in rs} - {"5"}
                if len(ts) == 1:
                    return ts.pop()
                return None   # 該詞普通話多讀，或讀輕聲（意思 si5）：不借單字的調
    ts = MAND_CHAR.get(h[i], set()) - {"5"}
    return next(iter(ts)) if len(ts) == 1 else None


def init_tones(rows, table_order, char_scores):
    load_mandarin_tones()
    for row in rows:
        if len(row) < 5:
            continue
        syls = parse_pinyin(row[3])
        if syls:
            _add_word_tones(WORD_TONES, clean_word(row[2]), syls)
    for forms in (MEIZHOU_FORMS, HUIYANG_FORMS):
        for line in (DATA / forms).read_text(encoding="utf-8").splitlines():
            p = line.split("\t")
            if line.startswith("#") or len(p) < 7 or p[0] == "lemma_key":
                continue
            code, src = p[3].split(), p[4].replace("'", "").split()
            if len(code) == len(src):
                _add_word_tones(SRC_TONES, clean_word(p[2]), [c + split_tone(x)[1] for c, x in zip(code, src)])
                h = han_align(clean_word(p[2]), len(code))
                if h and len(p[5]) == len(code):
                    key = (h, " ".join(code))
                    old = SRC_HOW.get(key, p[5])
                    SRC_HOW[key] = "".join(a if a == b else "留" for a, b in zip(old, p[5]))
    for ch in set(table_order) | set(char_scores):
        listed = table_order.get(ch) or sorted(char_scores[ch], key=lambda x: -char_scores[ch][x])
        for x in listed:
            bare, t = split_tone(x)
            if t != "0" and tone_ok(bare, t):
                TABLE_TONES.setdefault((ch, bare), [])
                if t not in TABLE_TONES[(ch, bare)]:
                    TABLE_TONES[(ch, bare)].append(t)
                CHAR_TONES_ALL.setdefault(ch, [])
                if t not in CHAR_TONES_ALL[ch]:
                    CHAR_TONES_ALL[ch].append(t)
    for table in (WORD_TONES, SRC_TONES):
        for (h, code), sets in table.items():
            syls = code.split(" ")
            for i, (ch, b, ts) in enumerate(zip(h, syls, sets)):
                if len(ts) != 1 or "0" in ts:
                    continue
                t = next(iter(ts))
                SEEN_TONES[(ch, b)][t] += 1
                if table is not WORD_TONES:
                    continue
                SITE_SEEN[(ch, b)][t] += 1
                m = mandarin_tone(h, i)
                if m:
                    TONE_K[(ch, b, m)][t] += 1
            if table is WORD_TONES and len(h) >= 2:
                for ch in set(h):
                    SITE_BY_CHAR[ch].append((h, syls, sets))


def _best(counter, cands):
    scores = [(counter.get(t, 0), t) for t in cands]
    top = max(scores)[0] if scores else 0
    best = [t for c, t in scores if c == top]
    return best[0] if top > 0 and len(best) == 1 else None


def pick_tones(h, i, cs, b, base, wt, st, sh=None):
    """h[i]（輸出音節 cs、梅惠音 b）的調（站上說法、源讀音記了幾個調的全給）和依據。"""
    ch = h[i]
    for w2, spec in WORD_TONE_RULES.items():
        start = h.find(w2)
        while start != -1:
            j = i - start
            if 0 <= j < len(w2) and spec[j] and spec[j][0] == b:
                return list(spec[j][1]), "用戶指定"
            start = h.find(w2, start + 1)
    if len(h) == 1 and (ch, b) in SINGLE_TONES:
        return [SINGLE_TONES[(ch, b)]], "用戶指定"
    if (ch, b) in USER_TONES:
        return [USER_TONES[(ch, b)]], "用戶指定"
    ck = checked(cs)
    ok = lambda t: t == "0" or (t in TONE_DIGITS and (t in "78") == ck)
    w = sorted(t for t in (wt[i] if wt else ()) if ok(t))
    if w:
        return w, "站上說法"
    s = sorted(t for t in (st[i] if st else ()) if ok(t))
    if s:
        # 讀音已摺合成梅惠（·、摺）的，調也用梅惠字表的（毋 惠陽 m1→梅惠 m2）；字表幾個調的在源讀音的調裏挑。
        # 保留源讀法（留）的直接用源讀音的調。
        tt = [t for t in TABLE_TONES.get((ch, b), ()) if ok(t)]
        if sh and sh[i] != "留" and tt:
            both = [t for t in tt if t in s]
            if len(tt) == 1 or both:
                if tt[0] not in s and len(tt) == 1:
                    SRC_VS_TABLE[(ch, b, "/".join(s), tt[0])] += 1
                return (tt[:1] if len(tt) == 1 else both), "源讀音摺合梅惠"
        return s, "源讀音"
    t, how = pick_tone(h, i, cs, b, base)
    return [t], how


def pick_tone(h, i, cs, b, base):
    """站上說法、源讀音都沒有時推一個調。"""
    ch = h[i]
    ck = checked(cs)
    ok = lambda t: t == "0" or (t in TONE_DIGITS and (t in "78") == ck)
    cands = [t for t in TABLE_TONES.get((ch, b), ()) if ok(t)]
    if not cands:
        cands = [t for t, _ in SEEN_TONES.get((ch, b), Counter()).most_common() if ok(t)]
    if not cands:
        cands = [t for t in CHAR_TONES_ALL.get(ch, ()) if ok(t)]
    if not cands:
        cands = [t for t in TONE_DIGITS if ok(t)]
    if len(cands) == 1:
        return cands[0], "字表一個調"
    found = set()
    for w2, s2, t2 in SITE_BY_CHAR.get(ch, ()):
        if len(w2) > len(h):
            continue
        start = h.find(w2)
        while start != -1:
            j = i - start
            if 0 <= j < len(w2) and base[start:start + len(w2)] == s2 and len(t2[j]) == 1:
                found |= t2[j] & set(cands)
            start = h.find(w2, start + 1)
    if len(found) == 1:
        return found.pop(), "含站上說法"
    m = mandarin_tone(h, i)
    if m:
        t = _best(TONE_K.get((ch, b, m), {}), cands)
        if t:
            return t, "普通話對應（本字）"
    t = _best(SITE_SEEN.get((ch, b), {}), cands)
    if t:
        return t, "站上詞常見調"
    t = DEFAULT_TONES.get((ch, b))
    if t in cands:
        return t, "用戶指定默認"
    return cands[0], "字表首選"


def tone_codes(word: str, code: str):
    """帶調的碼（站上說法、源讀音同一個詞記了幾個調的，各出一個，最多 4 個）。"""
    syls = code.split(" ")
    h = han_align(word, len(syls))
    if h is None:
        return [code]
    oword, ocode = ORIGIN.get((word, code), (word, ""))
    base = ocode.split(" ") if ocode else []
    if len(base) != len(syls):
        base = [unmark(x) for x in syls]
        ocode = " ".join(base)
    oh = han_align(oword, len(base)) or h
    wt = WORD_TONES.get((oh, ocode)) or WORD_TONES.get((h, ocode))
    st = SRC_TONES.get((oh, ocode)) or SRC_TONES.get((h, ocode))
    sh = SRC_HOW.get((oh, ocode)) or SRC_HOW.get((h, ocode))
    opts = []
    for i, (syl, b) in enumerate(zip(syls, base)):
        ts, how = pick_tones(h, i, unmark(syl), b, base, wt, st, sh)
        TONE_HOW[how] += 1
        if how in ("普通話對應（本字）", "站上詞常見調", "字表首選", "含站上說法", "用戶指定默認"):
            rec = TONE_LOG.setdefault((TONE_DICT[0], how, h[i], b, ts[0]), [0])
            rec[0] += 1
            if len(rec) < 6:
                rec.append(h)
        opts.append([syl + t for t in ts])
    return [" ".join(c) for c in itertools.islice(itertools.product(*opts), 4)]


def write_tone_report():
    total = sum(TONE_HOW.values())
    print("聲調依據：" + "、".join(f"{k} {v:,}（{v / total:.1%}）" for k, v in TONE_HOW.most_common()))
    print(f"源讀音調和梅惠字表不同、按摺合用字表調：{sum(SRC_VS_TABLE.values()):,} 處，{len(SRC_VS_TABLE)} 種")
    write_tsv(REPORT / "聲調-源讀音和字表不同.tsv", ["字", "音", "源讀音調", "梅惠字表調（採用）", "音節數"],
              [[*k, v] for k, v in SRC_VS_TABLE.most_common()])
    write_tsv(REPORT / "聲調判斷.tsv", ["詞庫", "依據", "字", "音", "調", "音節數", "例詞"],
              [[d, how, ch, b, t, rec[0], "、".join(rec[1:])]
               for (d, how, ch, b, t), rec in sorted(TONE_LOG.items(), key=lambda x: (x[0][0], x[0][1], -x[1][0]))])


def write_dict(path: Path, name: str, entries, blocks=None):
    """blocks：[(塊名, entries)…]，分段寫（段頭 “# ── 塊：名 …”，Rime 把 # 開頭的行當註釋）。"""
    lines = [
        "# Rime dictionary",
        "# encoding: utf-8",
        "# 由 gen.py 生成；請勿手改。編碼為通用客拼，音節帶八調號（依據見 gen.py tone_code）；打字不打調。",
        "---",
        f"name: {name}",
        f'version: "{VERSION}"',
        "sort: by_weight",
        "use_preset_vocabulary: false",
        "...",
        "",
    ]
    TONE_DICT[0] = name.replace(SCHEMA_ID + "_", "")
    for block, part in (blocks or [(None, entries)]):
        if block:
            lines += [f"# ── 塊：{block} {BLOCK_TITLES.get(block, '')} {len(part)} 個詞碼", ""]
        part = add_both_readings(part)
        for (word, code), weight in sorted(part.items(), key=lambda x: (-x[1], x[0][0], x[0][1])):
            # 同詞幾個調的：第一個（首選）全額，其餘減半
            lines += [f"{word}\t{c}\t{weight if k == 0 else round(weight / 2, 3)}"
                      for k, c in enumerate(tone_codes(word, code))]
        if block:
            lines.append("")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_tsv(path: Path, header, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(header)
        w.writerows(rows)


def write_keyboard_html(keymap, site_entries):
    """網頁試打 keyboard.html（發佈成 /shuru/shida.html）和它的詞庫 shida.dict.gz：見 make_shida.py（讀 dist，要在詞庫寫完後跑）。"""
    import make_shida
    n, s = make_shida.build()
    print(f"網頁試打：{n:,} 個詞碼，{s} 個音節")


def main():
    for d in (DIST, REPORT):
        if not d.exists():
            d.mkdir()
    luna_entries, rows, source_counts = load_inputs()
    direct, char_scores, char_sources, defaults, initial_load, body_load, rejected, table_order = build_readings(rows)
    char_m, word_m = load_mandarin()
    examples = load_examples()
    score = train_correspondence(char_m, table_order)
    mand_map = build_mandarin_map(char_m, word_m, examples, table_order, score)
    # 字表沒收的異體字借字表字的讀音（桿→杆、槓→杠），首選讀音再按它自己的普通話讀音挑
    borrowed = {}
    for ch, v in load_variants().items():
        if ch in defaults or v not in defaults or not table_order.get(v):
            continue
        table_order[ch] = list(table_order[v])
        char_scores[ch] = Counter({s: 0.05 for s in table_order[ch]})
        defaults[ch] = defaults[v]
        borrowed[ch] = v
    literary = load_literary(table_order)
    youdu = load_youdu()
    default_changes = refine_defaults(defaults, table_order, char_scores, char_m, mand_map, score, literary)
    init_tones(rows, table_order, char_scores)
    write_tsv(REPORT / "首選讀音依據.tsv", ["字", "詞表加權首選", "實用首選", "依據"],
              [[ch, o, n, why] for ch, (o, n, why) in sorted(default_changes.items())])
    auto, auto_detail, poly_counts = build_entries(luna_entries, direct, char_scores, defaults, table_order,
                                                   (char_m, word_m, examples, mand_map, literary, youdu))
    code_count = validate_syllables()
    for word, code in list(direct) + list(auto):
        if not re.fullmatch(r"[a-z ]+", code):
            raise AssertionError(f"編碼不是標準拼音：{word} {code}")
    # 方案 alphabet 必須涵蓋詞庫用到的每個字母，否則 Rime 會把該字母當成非輸入鍵吃掉
    # （曾漏 c：cai 被打成 ai，c／ch 母整排打不出）。
    used_letters = {ch for _, code in list(direct) + list(auto) for ch in code if ch != " "}
    missing_letters = used_letters - set(ALPHABET)
    if missing_letters:
        raise AssertionError(f"alphabet 缺字母：{''.join(sorted(missing_letters))}")
    keymap = design_keyboard(rows)

    # 詞頻全用八股文次數一個尺度（同普通話明月一樣），組句時“已＋用”才比得過“醫用”這類低頻詞。
    # 站上詞見 site_weights；自動那層的單字用字頻，該字的首選讀音全額，又讀打對折。
    char_counts = load_char_counts()
    site_w = site_weights(rows, luna_entries, char_counts, defaults)
    direct_out = Counter({key: site_w.get(key, LEVEL_WEIGHT[DEFAULT_LEVEL]) for key in direct})
    auto_out = Counter(auto)
    for (word, code) in list(auto_out):
        if len(word) == 1:
            f = char_counts.get(word, 0)
            auto_out[(word, code)] = f if toneless(defaults.get(word, "")) == code else f // 2

    # 惠陽聲詞：和梅惠詞表、自動注音同詞同碼的，不重收，只把那邊的詞頻抬到兩者取大
    huiyang_out, huiyang_bad = huiyang_weights(luna_entries, char_counts)
    for key in list(huiyang_out):
        for tbl in (direct_out, auto_out):
            if key in tbl:
                tbl[key] = max(tbl[key], huiyang_out[key])
                del huiyang_out[key]
                break
    # 梅州詞表不帶調的那部分：同上，和帶調的、惠陽聲、自動注音同詞同碼的不重收
    mz_out, mz_bad = huiyang_weights(luna_entries, char_counts, MEIZHOU_FORMS, MEIZHOU_LEVEL_FILE)
    for key in list(mz_out):
        for tbl in (direct_out, huiyang_out, auto_out):
            if key in tbl:
                tbl[key] = max(tbl[key], mz_out[key])
                del mz_out[key]
                break

    site_marked = mark_entries(direct_out, hakka=True)
    auto_marked = mark_entries(auto_out)
    huiyang_marked = mark_entries(huiyang_out)
    mz_marked = mark_entries(mz_out, hakka=True)
    # 好：單字“好”讀 o 的腔調裏照樣能用 hau 打出（愛好的好）
    if ("好", "hao") in site_marked or ("好", "hao") in auto_marked:
        auto_marked[("好", "hau")] = max(auto_marked.get(("好", "hau"), 0), 1)
    site_bases = {(w, mark_hao(w, c)) for w, c in direct_out}
    site_marked = apply_user_drop(site_marked, single_only=True, base_keys=site_bases)   # 站上詞只去另加的又讀
    auto_marked = apply_user_drop(auto_marked)
    huiyang_marked = apply_user_drop(huiyang_marked, single_only=True,
                                     base_keys={(w, mark_hao(w, c)) for w, c in huiyang_out})
    # 另加打法和梅惠、自動詞庫撞碼的去掉（那邊已有）
    huiyang_marked = Counter({k: v for k, v in huiyang_marked.items()
                              if k not in site_marked and k not in auto_marked})
    mz_marked = apply_user_drop(mz_marked, single_only=True,
                                     base_keys={(w, mark_hao(w, c)) for w, c in mz_out})
    mz_marked = Counter({k: v for k, v in mz_marked.items()
                              if k not in site_marked and k not in auto_marked and k not in huiyang_marked})
    # 2026-12-20 用戶加的常用詞：邇 le2（這）、遐 gai2（那）。gai 要排在箇之後，le 排在了、裏之後。
    tables = (site_marked, auto_marked, huiyang_marked, mz_marked)
    top = lambda key: max(t.get(key, 0) for t in tables)
    for word, code, below, *frac in USER_COMMON:
        floor = min(top(k) for k in below)
        assert floor > 1, f"{word} {code}：比較對象 {below} 沒有詞頻"
        site_marked[(word, code)] = round(floor * (frac[0] if frac else 0.8), 1)
    boost_words(tables)
    # 2026-12-20 用戶：用字 為 要明顯排在 爲 前、吃 在 喫 前（明月詞形用爲、喫）。
    #   同碼的一對取兩邊（各檔）最高詞頻給前者，後者壓到三成；只有後者的詞補出前者寫法，放同一檔。
    pair_top = Counter()
    for t in tables:
        for (word, code), w in t.items():
            if any(b in word or g in word for b, g in VARIANT_PREFER):
                pair_top[(prefer_form(word), code)] = max(pair_top[(prefer_form(word), code)], w)
    for t in tables:
        for (word, code) in list(t):
            pk = (prefer_form(word), code)
            if pk not in pair_top:
                continue
            if pk[0] == word:
                t[pk] = max(t[pk], pair_top[pk])
            else:
                t[(word, code)] = round(pair_top[pk] * 0.3, 3)
                t[pk] = max(t.get(pk, 0), pair_top[pk])
    meizhou_marked = Counter(site_marked)
    for k, v in mz_marked.items():
        meizhou_marked[k] = max(meizhou_marked.get(k, 0), v)
    block_data = {"meizhou": meizhou_marked, "huiyang": huiyang_marked, "auto": auto_marked}
    assert sorted(b for bs in DICT_LAYOUT.values() for b in bs) == sorted(block_data), "DICT_LAYOUT 要正好分完三塊"
    for fname, blocks in DICT_LAYOUT.items():
        parts = [(b, block_data[b]) for b in blocks]
        write_dict(DIST / f"{fname}.dict.yaml", fname, None, parts if len(parts) > 1 else [(None, parts[0][1])])
    global HUIYANG_COUNT
    HUIYANG_COUNT = len(huiyang_out)
    print(f"惠陽聲詞：{len(huiyang_out):,} 條另收（不合格跳過 {huiyang_bad}），寫出 {len(huiyang_marked):,} 個詞碼")
    print(f"梅州詞表（不帶調部分）：{len(mz_out):,} 條另收（不合格跳過 {mz_bad}），梅州詞表共 {len(meizhou_marked):,} 個詞碼")
    write_tone_report()
    (DIST / "LICENSE-luna-pinyin.txt").write_bytes((DATA / "LICENSE-luna-pinyin.txt").read_bytes())
    imports = "".join(f"  - {n}\n" for n in DICT_LAYOUT)
    main_dict = f"""# Rime dictionary
# encoding: utf-8
---
name: {SCHEMA_ID}
version: "{VERSION}"
sort: by_weight
use_preset_vocabulary: false
import_tables:
{imports}...
"""
    (DIST / "meihui_hakka.dict.yaml").write_text(main_dict, encoding="utf-8")

    write_schemas()
    print(f"七調陰陽去表：{write_qu()} 字")
    write_putong_note(site_marked, auto_marked)
    (HERE / "keymap.json").write_text(json.dumps(keymap, ensure_ascii=False, indent=2), encoding="utf-8")
    write_trime(keymap)
    write_glide(site_marked, auto_marked)
    write_keyboard_html(keymap, direct_out)
    print(f"詞表版本：{write_data_version()}")

    covered_missing = {}
    for word in dict.fromkeys(luna_entries):
        missing = [ch for ch in word if ch not in defaults]
        if missing:
            covered_missing[word] = "".join(dict.fromkeys(missing))
    write_tsv(REPORT / "無法注音.tsv", ["明月詞", "缺讀音字"], covered_missing.items())
    write_tsv(REPORT / "站上未收說法.tsv", ["原用字", "原拼音"], rejected)
    write_tsv(REPORT / "自動注音明細.tsv", ["詞", "注音", "多音字", "來源"], [
        [w, c, "".join(poly), src] for (w, c), (src, poly) in sorted(auto_detail.items())
    ])
    poly_rows = []
    for ch in sorted(poly_counts):
        candidates = " / ".join(f"{s}:{char_scores[ch][s]:g}" for s in sorted(char_scores[ch], key=lambda s: -char_scores[ch][s]))
        poly_rows.append([ch, defaults[ch], candidates, poly_counts[ch]])
    write_tsv(REPORT / "多音字待審.tsv", ["字", "暫用讀音", "候選讀音:詞表加權", "受影響自動詞數"], poly_rows)
    ini_w_all, fin_w_all = load_weights(rows)
    write_tsv(REPORT / "聲母詞頻.tsv", ["聲母", "詞表出現次數"], [
        [k, v] for k, v in ini_w_all.most_common()
    ])
    write_tsv(REPORT / "韻母詞頻.tsv", ["韻母", "詞表出現次數", "目前是否專鍵"], [
        [f, n, "是" if f in keymap["finalKeys"] else "否"] for f, n in fin_w_all.most_common()
    ])

    stats = {
        "encoding": "通用客拼，不打聲調",
        "lunaRecords": sum(source_counts.values()),
        "lunaUniqueWords": len(set(luna_entries)),
        "lunaSources": source_counts,
        "siteForms": len(rows),
        "siteValidRows": len(rows) - len(rejected),
        "siteUniqueValidForms": len(direct),
        "siteRejectedForms": len(rejected),
        "siteGrades": {grade: sum(row[4] == grade for row in rows) for grade in ("甲", "乙", "丙", "")},
        "siteDictionaryEntries": len(direct_out),
        "autoDictionaryEntries": len(auto_out),
        "lunaAutoWords": sum(1 for (w, _), (src, _) in auto_detail.items() if src == "明月詞表自動注音"),
        "lunaMissingUniqueWords": len(covered_missing),
        "readableCharacters": len(char_scores),
        "variantBorrowedCharacters": len(borrowed),
        "polyphonicCharacters": len(poly_counts),
        "syllables": code_count,
        "pressStats": keymap["pressStats"],
        "finalKeys": keymap["finalKeys"],
        "keyboardRows": [
            {"left": " ".join(c["label"] for c in row["left"]), "right": " ".join(c["label"] for c in row["right"])}
            for row in keymap["rows"]
        ],
    }
    (REPORT / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    keys = "\n".join(
        "- " + " ".join(c["label"] for side in ("left", "right") for c in row[side])
        for row in keymap["rows"]
    )
    def _nwords(name):   # README 的詞數：詞庫檔裏不同的詞（一詞多讀只算一個）
        body = (DIST / f"{name}.dict.yaml").read_text(encoding="utf-8").split("\n...\n", 1)[1]
        return len({l.split("\t", 1)[0] for l in body.splitlines() if l and not l.startswith("#")})

    readme = f"""# 梅惠客家話 Rime 輸入方案

使用通用客拼（調號可打可不打），附安卓版“客文輸入法”（介紹與下載：https://www.syndict.com/shurufa ）。

- **進度**：已完成{_nwords("meihui_hakka_meizhou") // 100 * 100}個常用方言詞粗審，4000個常用字音粗審，正在整理3000餘個有音無字正字表、多音字標註，自動標{round(_nwords("meihui_hakka_auto") / 10000)}萬通語詞，歡迎愛好者加入協作。
- **拼音**：可參考本倉庫的《通用客拼》`syndict-hakka-general-pinyin-2021.pdf` 及 https://syndict.com/bpmf 。
- **方言詞**：來自梅惠客家話詞表（Meizhou–Huizhou Hakka Wordlist），網站實時更新，歷史見 https://zenodo.org/records/24754884 。
- **方言**：詞表默認使用梅惠參考音，音系來自梅州市豐順縣北部、梅縣區南部，廣收梅州、河源、珠三角一帶詞彙（音系：https://syndict.com/bpmf?s=kejia ）。
- **授權**：代碼 MIT，詞表數據 CC BY-SA 4.0，分開聲明，見文末“授權”。

## 安裝

電腦版方案文件在倉庫根目錄：主方案 `meihui_hakka.schema.yaml` 和它用到的 `meihui_hakka_k`、`meihui_putong`、`meihui_mix` 三個方案，四個 `meihui_hakka*.dict.yaml`，`meihui_glide.txt`、`meihui_putong_note.txt` 和 `lua/`。普通話詞庫用 Rime 的朙月拼音（`luna_pinyin`）。

用 Rime 配方管理器（[rime-cli](https://github.com/lotem/rime-cli)）安裝：

```
rime install syndict/rime-hakka --deploy --frontend auto
```

`--frontend auto` 讓 rime-cli 自動找到本機裝的 Rime 輸入法（鼠鬚管、小狼毫、ibus-rime 等），把方案裝進它的用戶目錄並重新部署。不加的話只裝到 rime-cli 自己的工作區 `~/.rime/target`，輸入法裏看不到。也可以直接寫前端名，如 `--frontend squirrel`、`--frontend weasel`。

方案用到 Lua 插件，前端不能太舊：鼠鬚管要 1.0 以上（macOS 可用 `brew install --cask squirrel-app` 升級）。版本太舊時 Lua 加載不了，按鍵只出英文字母。

也可以手動把上面幾個文件和 `lua/` 文件夾複製到 Rime 用戶目錄，重新部署，再選“梅惠客家話”。

`gen.py` 的產物都寫到 `dist/`；本倉庫把電腦版用的文件放在根目錄，`dist/` 只留安卓版的設定。

- macOS：`~/Library/Rime/`
- Windows：`%APPDATA%\\Rime\\`
- Linux：`~/.config/ibus/rime/`（IBus；其他前端按其設置）

## 打法

- 通用客拼，不打聲調：“我”打 `ngai`，“水”打 `shui`。候選旁的注音帶八調號（`ngai2`；1 陰平 2 陽平 3 上 5 去 7 陰入 8 陽入）。
- 也可以在音節後打調號，只出那個調的字：`ngai2` 出“我”，`ngai3` 出“哪”；打不打、打幾個都行（`ngai2mhe`）。安卓版在設置 → 調號 打開，鍵盤多一排調號鍵。
  可選六調（去聲不分陰陽）或七調（陸河型，陰去、陽去分開；按漢字音典陸河、臺灣海陸腔逐字定，音典沒收的字兩個都認），調號寫成八調號（1 2 3 5 7 8，七調陽去 6）或順序號（六調 1–6、七調 1–7），候選注音跟着用同一套。
  電腦版直接用 `meihui_hakka_t6`（或 `_t7`）方案就能打數字調號；調號寫法改用戶目錄 `meihui_accent.txt` 的 `Y=`（1 七調）、`N=`（1 順序號）。
- 九宮格（安卓版設置 → 鍵盤）：2–9 打字母、1 分音節，上面顯示候選的拼音；也有帶調號鍵的版本。
- `r` `j` `q` `x` 也可以分別當 `ng` `zh` `ch` `sh` 打：“我”打 `rai`，“水”打 `xui`。按回車上屏的是打的字母本身，句中夾英文（如 right）直接打完按回車。
- 韻尾 `ng` 也可以打 `r`：“上”打 `xor`，“用”打 `iur`。
- 簡拼：每個音節只打頭一個字母（`zh` `ch` `sh` 也可打兩個）也出候選，如 `k` 出“看”；單打 `z` `c` `s` 仍先出 `zii` `cii` `sii` 的字。
- 腔調可按口音設定（{'、'.join(q[0] for q in ACCENT_QUESTIONS)}，共 {N_Q} 題），候選和注音跟着變；全部口音共用一份詞庫。安卓版在頂欄 ⚙ → 腔調設置。題目按漢字音典數據、薪典生產庫數據定，覆蓋梅州各縣（梅縣、興寧、五華、平遠、蕉嶺、大埔、豐順）、揭西、陸河、河源紫金、惠陽、深圳、東莞、廣州等地口音和部分方言島。
- 普客混打（安卓版設置 → 客家話鍵盤）：普通話拼音、客拼都能打，兩個詞庫的候選排在一起。
- 詞表更新：網站定期發佈新詞表，安卓版在設置 → 詞表更新 直接下載（只換詞庫，不用重裝 App；沒有新的顯示“暫無更新”）。
- 軟件更新：安卓版在設置 → 軟件更新 直接下載最新版 App 覆蓋安裝（詞庫、腔調、設置都保留；第一次要在系統裏允許“安裝未知應用”）。
- 有新詞表或新 App 時，頂欄 ⚙ 和設置頁對應按鈕上有紅點：輸入法最多每 6 小時到薪典網站看一次版本清單（只下載清單，不傳任何資料）。
- 詞頻採集（安卓版設置 → 詞頻採集，默認關閉）：勾選後，從候選選出的漢字詞每滿 100 個打亂順序傳到薪典網站，協助詞頻建設；只傳詞本身，密碼框、英文、數字、標點、剪貼板不收。
- 安卓版底排語言鍵：點一下 客 → 普 → 英，長按選輸入法。普通話用明月拼音詞庫，候選旁注客拼。普客混打本身能打普通話，語言鍵寫“混”，只在 混 → 英 之間切。

## 薪典極速客鍵

安卓版默認“普客分離”：26 鍵，客家話和普通話按語言鍵切換；q r j x 鍵面仍是原字母，上方淡紅小字 ch ng zh sh（見上“打法”；腔調裏沒有翹舌音、寫香不分、一姨影讀 r 時，對應的小字不標，照樣能打）。設置裏可換成“普客混打”（同一塊 26 鍵，不用切換）或薪典極速客鍵：

{keys}

- 重點九鍵 `n ng m`、`i a u`、`d g b` 加寬到 1.25 格；韻尾 -m -n -ng -b -d -g 用同名聲母鍵。
- 滑行（26 鍵、薪典極速客鍵都能用）：按住從聲母滑到韻尾，鬆手出一個音節；單字母音節（a、m 等）直接點，同一個鍵連按兩下的（zii、sii）要點按。網頁試打：https://www.syndict.com/shuru/shida.html 。
- 極速客鍵滑行：首尾鍵固定，中途路過的聲母刪掉；元音排裏，從上下排進來的第一個元音、左右折返處、停留處算數，順路經過的元音能拼就算上（fmngin＝fin、euai＝ei、ngiaueuai＝ngiei、guain＝guan、kia、koi；fuan 拼不成，fuain＝fun）。要跳過某個元音就從上排或下排繞開它（diu、gun：繞過 a；ki：跳過 o）。只滑兩個鍵也算音節（如 i 上滑到 n 出 in），鍵上小字的符號要長按。

## 詞庫

- 梅州詞 {_nwords("meihui_hakka_meizhou"):,} 個（`meihui_hakka_meizhou.dict.yaml`）：薪典梅州詞表（`data/meihui_forms.tsv`、`data/meizhou_forms.tsv`），讀音用梅惠拼寫。常用度按釋義判斷（`data/site_word_level.tsv`、`data/meizhou_word_level.tsv`），和八股文次數取大，與自動注音詞同一尺度排先後。
- 惠陽詞 {_nwords("meihui_hakka_huiyang"):,} 個（薪典惠陽詞表，讀音摺合成梅惠聲，如 手 siu→shiu、過 go→guo；無 mau 等沒有對應的保留惠陽讀法），另成 `meihui_hakka_huiyang.dict.yaml`，默認啓用；常用度見 `data/huiyang_word_level.tsv`，和網站詞同一尺度（4、5 級人工看過，其餘按釋義詞頻自動估）。
- 其餘詞形來自明月拼音（含八股文 essay.txt），按梅州詞表和梅惠字表自動注音，共 {_nwords("meihui_hakka_auto"):,} 個詞，維持繁體。
- 多音字暫按詞表加權和釋義自動取音，**尚未完成人工審音**。

## 授權

本倉庫按內容分開授權：

| 內容 | 授權 |
|---|---|
| 代碼：`*.py`、`*.sh`、`*.html`、`rime-android/` 的腳本、方案配置（`*.schema.yaml`、`dist/*.custom.yaml`、`lua/`） | MIT（`LICENSE`） |
| 詞表數據：`data/meihui_forms.tsv`、`data/site_word_level.tsv`、`data/huiyang_forms.tsv`、`data/huiyang_word_level.tsv`、`data/meizhou_forms.tsv`、`data/meizhou_word_level.tsv`、`data/meihui_char_table.tsv`、`data/hao_chars.txt`、`data/yindian_alt.tsv`，以及 `meihui_hakka*.dict.yaml` 裏由它們產生的讀音；《通用客拼》PDF | CC BY-SA 4.0（`LICENSE-DATA`）。轉用請署名“薪典（syndict.com）及貢獻者”，改編須以相同授權發布 |
| 明月拼音詞形：`data/luna_pinyin*.dict.yaml`、`data/essay.txt`，以及 `meihui_hakka*.dict.yaml` 的詞形 | LGPL-3.0（`data/LICENSE-luna-pinyin.txt`），來源 rime/rime-luna-pinyin 2024.02.10 |
| 安卓鍵盤主題底本 `rime-android/theme/*.trime.yaml` | MIT（`rime-android/theme/LICENSE-gboard-theme.txt`） |
| `rime-android/theme/emoji-test-18.0.txt` | Unicode License v3 |
| `data/cedict/cedict.txt`（CC-CEDICT，MDBG 發布，只在生成詞庫時用來判斷普通話讀音） | CC BY-SA 4.0 |
| 安卓 APK（Trime 3.3.13 改版，不在本倉庫）和 `rime-android/engine/*.java` | GPL-3.0；對引擎的改動全在 `rime-android/patch_engine.sh` 和 `rime-android/engine/`，Trime 源碼見 https://github.com/osfans/trime/tree/v3.3.13 |

`meihui_hakka*.dict.yaml` 同時含明月詞形（LGPL-3.0）與本站讀音（CC BY-SA 4.0），轉用時兩者都要遵守。
"""
    (HERE / "README.md").write_text(readme, encoding="utf-8")
    (DIST / "README.md").write_text(readme, encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
