#!/usr/bin/env python3
"""從音典（mcpdict.db）導出 gen.py 用的兩份資料：

1. data/wenbai_literary.tsv：字表多音字的白讀（給明月普通話詞注音時優先用文讀，過程 chin、更多 gen）。
   逐對判斷字表裏同一字的兩個讀音哪個是文讀，只按廣韻攝 + 兩讀差異（梗攝 -ang/-in、非組 p/f…）的規律：
   音典客家點（閩－閩西分區）的“文／白”標注按攝、差異合計，≥10 票、≥80% 一邊倒才成規律；
   該字自己的標注明顯相反（≥2 票、≥75%）的不判。規律只在字表已有的兩讀之間挑文讀，不給字加讀音。
   報告寫到 report/文白讀規律.tsv（規律）和 report/文白讀判斷.tsv（逐字）。
2. data/variant_chars.tsv：字表沒收、但音典異體字裏恰好一個字表有收的字（桿→杆、槓→杠、錶→表），
   gen.py 讓它借那個字的讀音，明月詞（槓桿、手錶）才注得了音。

用法：python3 wenbai.py [mcpdict.db 路徑]；預設是主倉庫 backend/data/mcpdict/mcpdict.db。
"""
from __future__ import annotations

import csv
import difflib
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

import gen

DB = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("mcpdict.db")   # 漢字音典數據庫
OWN_MIN, OWN_PCT = 2, 0.75
RULE_MIN, RULE_PCT = 10, 0.80
# 規律至少要有幾個不同的字提供音典票（山攝 -an/-ien 的票幾乎全是“煙”，套到“刪”就錯）
RULE_CHARS = 3
# 公認的客家文白（白讀是古音保留，各字都成立），票數夠（≥10、≥80%）就用，不受 RULE_CHARS 限制：
# 非組重唇 p/b/m → 文讀 f/v；知組 d → zh；溪母 h → k；曾攝 en → in；梗攝 c/s、ch/sh 隨 -iag/-id、-ang/-in；
# 山攝 -ied/-ed（跌 died／ded 各點都有）。2026-12-18 逐攝看過票數後定。
RULE_FORCE = {
    ("遇", "m/v"), ("遇", "m/v -o/-u"), ("止", "b/f"), ("流", "b/f"), ("臻", "b/f"), ("宕", "b/f -iong/-ong"),
    ("曾", "f/p"), ("蟹", "f/p"), ("山", "b/f -od/-ad"),
    ("止", "d/zh"), ("流", "h/k"), ("曾", "h/k"), ("曾", "-en/-in"), ("山", "-ed/-ied"),
    ("梗", "c/s -iag/-id"), ("梗", "ch/sh -ang/-in"),
}
SHE = "果假遇蟹止效流咸深山臻宕江曾梗通"


def load_table():
    table = defaultdict(list)
    with (gen.DATA / "meihui_char_table.tsv").open(encoding="utf-8") as f:
        for row in csv.reader(f, delimiter="\t"):
            if len(row) < 3 or row[0] == "id":
                continue
            p = gen.parse_pinyin(row[2].split("/")[0].strip())
            if not p or len(p) != 1:
                continue
            for ch in row[1].strip():
                if gen.is_han(ch) and gen.toneless(p[0]) not in table[ch]:
                    table[ch].append(gen.toneless(p[0]))
    return table


def label(note: str):
    n = (note or "").replace(" ", "")
    for l in "文白":
        if n == l or n.startswith(f"({l})") or n.startswith(f"（{l}）") or f"{l}讀" in n:
            return l
    return None


# ── 客拼 ↔ 音典 IPA 粗對照：只用來判斷一條標注的 IPA 較近字表的哪個讀音 ──
INI = {"zh": "ts", "ch": "tsh", "sh": "s", "ng": "ŋ", "b": "p", "p": "ph", "d": "t", "t": "th",
       "g": "k", "k": "kh", "z": "ts", "c": "tsh", "j": "", "y": ""}
IPA_INI = re.compile(r"^(tsʰ|tʃʰ|tɕʰ|tʂʰ|ts|tʃ|tɕ|tʂ|pʰ|tʰ|kʰ|[pbtdkgmnŋȵɲfvszʃʒɕʂhlʋj])?(.*)$")


def norm_ini(i: str):
    i = i.replace("ʰ", "h")
    for a, b in [("tɕ", "ts"), ("tʂ", "ts"), ("tʃ", "ts"), ("ʃ", "s"), ("ʂ", "s"), ("ɕ", "s"),
                 ("ȵ", "ŋ"), ("ɲ", "ŋ"), ("ʋ", "v"), ("ʒ", ""), ("j", "")]:
        i = i.replace(a, b)
    return i


def norm_fin(f: str):
    for a, b in [("ɛ", "e"), ("ə", "e"), ("ɔ", "o"), ("ɐ", "a"), ("ɑ", "a"), ("ɨ", "ɿ"), ("ʅ", "ɿ"),
                 ("ɤ", "o"), ("ʊ", "u"), ("ɪ", "i"), ("ʔ", "k"), ("æ", "a"), ("ø", "e"), ("y", "i"), ("ɯ", "ɿ")]:
        f = f.replace(a, b)
    return re.sub(r"[^a-zɿŋ]", "", f)


def hakka_key(s: str):
    ini, fin = split(s)
    fin = fin.replace("ii", "ɿ")
    fin = re.sub(r"ng$", "ŋ", fin)
    fin = re.sub(r"b$", "p", re.sub(r"d$", "t", re.sub(r"g$", "k", fin)))
    return INI.get(ini, ini), fin


def ipa_key(x: str):
    x = re.sub(r"[0-9¹²³⁴⁵⁶⁷⁸⁹⁰ab]+$", "", x.strip())
    m = IPA_INI.match(x)
    return norm_ini(m.group(1) or ""), norm_fin(m.group(2))


def distance(a, b):
    return (a[0] != b[0]) + 2 * (1 - difflib.SequenceMatcher(None, a[1], b[1]).ratio())


def split(s: str):
    m = re.fullmatch(r"([zcs])ii", s)
    if m:
        return m.group(1), "ii"
    m = gen.SYL_RE.match(s)
    return (m.group(1) or "", (m.group(2) or "") + (m.group(3) or "")) if m else ("", s)


def canon(a: str, b: str):
    """兩讀差異的規範寫法 'X/Y'，回傳（模式, X 那邊的讀音, Y 那邊的讀音）。"""
    def key(x, y):
        (ix, fx), (iy, fy) = split(x), split(y)
        parts = []
        if ix != iy:
            parts.append(f"{ix or '∅'}/{iy or '∅'}")
        if fx != fy:
            parts.append(f"-{fx}/-{fy}")
        return " ".join(parts)
    k1, k2 = key(a, b), key(b, a)
    return (k1, a, b) if k1 <= k2 else (k2, b, a)


def main():
    table = load_table()
    poly = {ch: hs for ch, hs in table.items() if len(hs) > 1}
    con = sqlite3.connect(DB)
    points = [r[0] for r in con.execute("select c1 from info_content where c12 like '閩－閩西%'")]

    def chunked(chars):
        chars = list(chars)
        for i in range(0, len(chars), 900):
            yield chars[i:i + 900]

    she = defaultdict(set)
    for part in chunked(poly):
        q = ",".join("?" * len(part))
        for ch, v in con.execute(f"select c0,c2 from langs_content where c1='廣韻' and c0 in ({q})", part):
            she[ch].update(re.findall(f"([{SHE}])攝", v))

    # 該字每一對讀音的文讀票：標文的那邊、標白的另一邊各算一票
    own = defaultdict(Counter)
    pq = ",".join("?" * len(points))
    for part in chunked(poly):
        q = ",".join("?" * len(part))
        for ch, ipa, note in con.execute(
                f"select c0,c2,c3 from langs_content where c1 in ({pq}) and c0 in ({q})", points + part):
            l = label(note)
            if not l:
                continue
            k = ipa_key(ipa)
            ds = sorted((distance(k, hakka_key(h)), h) for h in poly[ch])
            if ds[0][0] >= ds[1][0] or ds[0][0] >= 1.2:
                continue
            near = ds[0][1]
            for other in poly[ch]:
                if other == near:
                    continue
                pair = tuple(sorted((near, other)))
                own[(ch, pair)][near if l == "文" else other] += 1

    rules = defaultdict(Counter)
    voters = defaultdict(set)
    members = defaultdict(list)
    for ch, hs in poly.items():
        for i, a in enumerate(hs):
            for b in hs[i + 1:]:
                pat, x, y = canon(a, b)
                v = own.get((ch, tuple(sorted((a, b)))), Counter())
                for s in she.get(ch, ()):
                    rules[(s, pat)]["X"] += v[x]
                    rules[(s, pat)]["Y"] += v[y]
                    members[(s, pat)].append(ch)
                    if v[x] + v[y]:
                        voters[(s, pat)].add(ch)
    rule_side = {}
    rule_rows = []
    for (s, pat), c in sorted(rules.items(), key=lambda x: (SHE.index(x[0][0]), -(x[1]["X"] + x[1]["Y"]))):
        tot = c["X"] + c["Y"]
        if tot < 4:
            continue
        x, y = pat.split(" ")[0].split("/") if " " not in pat else (pat, "")
        top = "X" if c["X"] >= c["Y"] else "Y"
        ok = tot >= RULE_MIN and c[top] / tot >= RULE_PCT and (len(voters[(s, pat)]) >= RULE_CHARS or (s, pat) in RULE_FORCE)
        if ok:
            rule_side[(s, pat)] = top
        left, right = describe(pat)
        rule_rows.append([s + "攝", pat, left if top == "X" else right, right if top == "X" else left,
                          f"{c[top]}:{tot - c[top]}（{len(voters[(s, pat)])} 字）",
                          "採用" if ok else "票少或不一致，不用",
                          len(set(members[(s, pat)])), "".join(dict.fromkeys(members[(s, pat)]))[:40]])

    literary = {}
    judged = []
    for ch, hs in sorted(poly.items()):
        wins, loses = Counter(), Counter()
        for i, a in enumerate(hs):
            for b in hs[i + 1:]:
                pat, x, y = canon(a, b)
                v = own.get((ch, tuple(sorted((a, b)))), Counter())
                tot = v[a] + v[b]
                # 只按攝規律判（單字標注靠 IPA 遠近對字表讀音，常對歪：行 hong、區 eu、二 o，不單獨用）；
                # 該字自己的標注明顯相反（≥2 票、≥75%）就不判
                lit, why = None, ""
                sides = {rule_side[(s, pat)] for s in she.get(ch, ()) if (s, pat) in rule_side}
                if len(sides) == 1:
                    lit = x if sides.pop() == "X" else y
                    other = b if lit == a else a
                    if tot >= OWN_MIN and v[other] / tot >= OWN_PCT:
                        lit = None
                    else:
                        why = f"{''.join(sorted(she[ch]))}攝規律 {pat}" + (f"（本字音典 {v[lit]}:{v[other]}）" if tot else "")
                if lit:
                    wh = b if lit == a else a
                    wins[lit] += 1
                    loses[wh] += 1
                    judged.append([ch, lit, wh, why])
        # 白讀＝被判輸過的讀音；gen.py 在其餘讀音裏按普通話對應挑（翻 fan／pon／pan：只排除 pon）
        whites = [h for h in hs if loses[h] and not wins[h]]
        if whites and len(whites) < len(hs):
            literary[ch] = ([h for h in hs if h not in whites], whites)

    with (gen.DATA / "wenbai_literary.tsv").open("w", encoding="utf-8") as f:
        f.write("# wenbai.py 按廣韻攝規律判出的白讀（不帶調）。字\t其餘讀音\t白讀；gen.py 給普通話詞注音時不用白讀\n")
        for ch, (rest, whites) in sorted(literary.items()):
            f.write(f"{ch}\t{' '.join(rest)}\t{' '.join(whites)}\n")
    gen.write_tsv(gen.REPORT / "文白讀規律.tsv", ["攝", "兩讀差異", "文讀", "白讀", "音典票數（文:白）", "判斷", "字數", "字"],
                  rule_rows)
    gen.write_tsv(gen.REPORT / "文白讀判斷.tsv", ["字", "文讀", "白讀", "依據"], judged)

    # 異體借讀
    luna_chars = set()
    for line in (gen.DATA / gen.ESSAY_PATH).read_text(encoding="utf-8").splitlines():
        luna_chars.update(line.split("\t")[0])
    for name in gen.LUNA_FILES:
        path = gen.DATA / name
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                luna_chars.update(line.split("\t")[0])
    missing = sorted(ch for ch in luna_chars if gen.is_han(ch) and ch not in table)
    # 異體字裏字表有收、且普通話讀音相同的（槓 gang → 杠；您 nin ≠ 恁 nen 不借），按異體欄次序取第一個；
    # 該字明月沒有普通話讀音的，只在異體裏恰好一個字表字時借
    char_m, _ = gen.load_mandarin()
    borrow = {}
    for part in chunked(missing):
        q = ",".join("?" * len(part))
        for ch, var in con.execute(f"select c0,c6 from mcpdict_content where c0 in ({q})", part):
            cands = [v for v in dict.fromkeys((var or "").split()) if len(v) == 1 and v in table]
            mine = set(gen.mandarin_readings(char_m, ch))
            if mine:
                cands = [v for v in cands if mine & set(gen.mandarin_readings(char_m, v))]
                if cands:
                    borrow[ch] = cands[0]
            elif len(cands) == 1:
                borrow[ch] = cands[0]
    with (gen.DATA / "variant_chars.tsv").open("w", encoding="utf-8") as f:
        f.write("# wenbai.py 由音典異體字欄導出：字表沒收的字\t借讀音的字表字\n")
        for ch, v in sorted(borrow.items()):
            f.write(f"{ch}\t{v}\n")
    print(f"文讀 {len(literary)} 字（逐對判斷 {len(judged)} 對，規律 {len(rule_side)} 條）；異體借讀 {len(borrow)} 字")


def describe(pat: str):
    """'b/f -iong/-ong' → ('b-iong', 'f-ong')"""
    left, right = [], []
    for part in pat.split(" "):
        x, y = part.split("/")
        left.append(x)
        right.append(y)
    return " ".join(left), " ".join(right)


if __name__ == "__main__":
    main()
