#!/usr/bin/env python3
"""網頁試打（www.syndict.com/shurufa/shida）的數據：讀 dist 詞庫，寫 shida.dict.gz，頁面由 shida.tpl.html 生成中文及英文版。

gen.py 跑完自動調用；也可單獨跑 python3 make_shida.py（dist 要先生成）。scripts/deploy-shuru.sh 把兩個檔一起傳上去。

網頁按 App 的默認腔調出字（沒做腔調設置）：
  - 每個音節的打法、注音照 dist/lua/meihui_accent_state.lua 的 transform 和 meihui_accent_spell.lua，設定全取 0；
    那兩個 Lua 改了打法，這裏的 transform0 / spellings0 要跟着改。
  - 詞：完整收錄梅州、惠陽及 App 通用詞表，整句也能使用低頻詞。
"""
import gzip
import hashlib
import json
import math
import re
from pathlib import Path

HERE = Path(__file__).absolute().parent
TEMPLATE = Path(__file__).resolve().with_name("shida.tpl.html")
ENGINE = TEMPLATE.parents[2] / "web/app/utils/site/hakkaTyping.js"
DIST = HERE / "dist"

PAGE_TEXT = {
    "zh-Hant": {
        "TITLE": "客家話輸入法網頁試打 - 薪典客文輸入法",
        "DESCRIPTION": "在線試打梅惠客家話客拼，支援全拼、簡拼及整句輸入。使用薪典客文輸入法詞表，可切換 26 鍵與薪典極速客鍵。",
        "HEADING": "客家話輸入法網頁試打",
        "INTRO": "用客拼輸入梅惠客家話，毋使打聲調。空格選第一候選，數字鍵選候選，Enter 輸入原來的字母。",
        "ABOUT": "輸入法介紹", "INSTALL": "安裝說明",
        "THEME_LABEL": "外觀", "SYSTEM": "跟隨系統", "LIGHT": "日間模式", "DARK": "黑夜模式",
        "PLACEHOLDER": "點下面的鍵打字", "COPY": "複製", "COPIED": "已複製", "CLEAR": "清空",
        "QWERTY": "普客分離 26 鍵", "COMPACT": "薪典極速客鍵", "MORE": "更多候選",
        "NUMBERS_APP": "數字鍵盤在 App 裏用", "LANGUAGES_APP": "普通話、英文鍵盤在 App 裏用",
        "H_LANGUAGE": "客", "H_SPACE": "梅惠客家話", "LOADING": "詞庫載入中…",
        "NO_MATCH": "沒有這個音的字", "LOAD_ERROR": "詞庫載入失敗，請刷新頁面", "EXAMPLES": "試試：",
        "ABBREVIATION": "簡拼可打各音節首字母，<code>zh</code>、<code>ch</code>、<code>sh</code> 可打兩個字母。<code>zii</code>、<code>cii</code>、<code>sii</code> 可簡寫為 <code>z</code>、<code>c</code>、<code>s</code>。用 <code>'</code> 分隔音節。",
        "ALIASES": "26 鍵可用 <code>r</code>、<code>j</code>、<code>q</code>、<code>x</code> 打 <code>ng</code>、<code>zh</code>、<code>ch</code>、<code>sh</code>。韻尾 <code>ng</code> 也可打 <code>r</code>，如 <code>xor</code>＝<code>shong</code>。",
        "APP_FEATURES": "網頁按預設腔調出字。腔調設定、滑行輸入及普通話鍵盤可在 App 裏使用。",
        "WORDLIST": "薪典客文輸入法 · 詞表",
    },
    "en": {
        "TITLE": "Hakka Input Method Online - Syndict Hakka Keyboard",
        "DESCRIPTION": "Type Meihui Hakka online with Hakka Romanization. Try full syllables, initials, and whole sentences with the Syndict wordlist and two keyboard layouts.",
        "HEADING": "Type Hakka Online",
        "INTRO": "Type Meihui Hakka in Romanization without tone numbers. Press Space for the first candidate, a number key to select a candidate, or Enter to keep the typed letters.",
        "ABOUT": "About the keyboard", "INSTALL": "Installation guide",
        "THEME_LABEL": "Appearance", "SYSTEM": "System theme", "LIGHT": "Light mode", "DARK": "Dark mode",
        "PLACEHOLDER": "Use the keyboard below to type", "COPY": "Copy", "COPIED": "Copied", "CLEAR": "Clear",
        "QWERTY": "26-key QWERTY", "COMPACT": "Compact Hakka keyboard", "MORE": "More candidates",
        "NUMBERS_APP": "The number keyboard is available in the app", "LANGUAGES_APP": "Mandarin and English keyboards are available in the app",
        "H_LANGUAGE": "HAK", "H_SPACE": "Meihui Hakka", "LOADING": "Loading wordlist…",
        "NO_MATCH": "No matching characters", "LOAD_ERROR": "Could not load the wordlist. Refresh to try again.", "EXAMPLES": "Try:",
        "ABBREVIATION": "For abbreviated input, type the first letter of each syllable. You can also use both letters in <code>zh</code>, <code>ch</code>, and <code>sh</code>. Use <code>z</code>, <code>c</code>, and <code>s</code> for <code>zii</code>, <code>cii</code>, and <code>sii</code>. An apostrophe separates syllables.",
        "ALIASES": "On QWERTY, <code>r</code>, <code>j</code>, <code>q</code>, and <code>x</code> can stand for <code>ng</code>, <code>zh</code>, <code>ch</code>, and <code>sh</code>. You can also use <code>r</code> for final <code>ng</code>, as in <code>xor</code> for <code>shong</code>.",
        "APP_FEATURES": "The online keyboard uses the default accent. Accent settings, glide typing, and the Mandarin keyboard are available in the app.",
        "WORDLIST": "Syndict Hakka Keyboard · Wordlist",
    },
}


def rows(name):
    body = (DIST / f"{name}.dict.yaml").read_text(encoding="utf-8").split("\n...\n", 1)[1]
    for line in body.splitlines():
        if line and not line.startswith("#"):
            p = line.split("\t")
            yield p[0], re.sub(r"[0-9]", "", p[1]), float(p[2]) if len(p) > 2 and p[2] else 1.0   # 試打不顯示聲調


def transform0(x):
    """meihui_accent_state.lua 的 M.transform，設定全 0。"""
    if "w" in x:
        return transform0(x.replace("w", "i"))
    if "x" in x:
        return transform0(x.replace("x", ""))
    m = re.match(r"^([zcs]h|ng)yu$", x)
    if m:
        x = "ng" if m[1] == "ng" else m[1] + "u"
    x = re.sub(r"yen$", "ien", x)
    x = re.sub(r"^sz", "s", x)
    x = re.sub(r"aeng$", "ang", x)
    x = re.sub(r"aeg$", "ag", x)
    x = re.sub(r"aen$", "ang", x)
    x = re.sub(r"aed$", "ag", x)
    x = re.sub(r"^ny", "ng", x)
    x = re.sub(r"ao$", "au", x)
    m = re.match(r"^([bpmzcs])yau$", x)
    if m:
        x = m[1] + "iau"
    return x


def spellings0(x):
    """meihui_accent_spell.lua，設定全 0：[(打法, 注音)…]。"""
    out = [(x, x)]
    if x == "ng":
        out.append(("n", x))
    if re.fullmatch(r"[zcs]ii", x):
        out.append((x[0], x))
    if x.endswith("eu") and x[-3:-2] != "i":
        out.append((x[:-2] + "ieu", x))
    m = re.match(r"^ngu([aoe].*)$", x)
    if m:
        out.append(("ng" + m[1], "ng" + m[1]))
    for y, w in list(out):
        one = {"ng": "r", "zh": "j", "ch": "q", "sh": "x"}.get(y[:2])
        if one and len(y) >= 2:
            out.append((one + y[2:], w))
    for y, w in list(out):
        if len(y) > 2 and y.endswith("ng"):
            out.append((y[:-2] + "r", w))
    seen, uniq = set(), []
    for y, w in out:
        if y not in seen:
            seen.add(y)
            uniq.append((y, w))
    return uniq


def build():
    best = {}
    for name in ("meihui_hakka_meizhou", "meihui_hakka_huiyang"):
        for w, c, x in rows(name):
            best[(w, c)] = max(best.get((w, c), 0), x)
    for w, c, x in rows("meihui_hakka_auto"):
        best[(w, c)] = max(best.get((w, c), 0), x)

    # 試打例句收整句詞條，簡拼時也能一次選出。
    best[("腔調做得設置", "kiong twau zo ded shed zhi")] = 1.0

    by_code = {}
    for (w, c), x in best.items():
        by_code.setdefault(c, []).append((w, round(math.log(max(x, 0.01)) * 8)))
    syls = sorted({s for c in by_code for s in c.split()})
    table = {}
    for s in syls:
        sp = spellings0(transform0(s))
        table[s] = [[y, w] for y, w in sp]
    total = sum(best.values())
    lines = [json.dumps({"syl": table, "lnTotal": round(math.log(total), 3)}, ensure_ascii=False, separators=(",", ":"))]
    for c in sorted(by_code):
        ws = sorted(by_code[c], key=lambda t: -t[1])
        lines.append(c + "\t" + "\t".join(f"{w}\t{q}" for w, q in ws))
    # 服務器 nginx 只壓 html，這裏先 gzip 好，頁面用 DecompressionStream 解（4 MB → 1.5 MB）
    data = gzip.compress(("\n".join(lines) + "\n").encode("utf-8"), 9, mtime=0)
    (HERE / "shida.dict.gz").write_bytes(data)
    cache_key = hashlib.sha256(data).hexdigest()[:16]
    ver = (DIST / "meihui_dict_version.txt").read_text(encoding="utf-8").split()[0]
    tpl = TEMPLATE.read_text(encoding="utf-8")
    engine = ENGINE.read_text(encoding="utf-8").replace(
        "export default Engine", "if (typeof module !== 'undefined') module.exports = Engine"
    )
    paths = {"zh-Hant": "shurufa/shida", "en": "shida-en.html"}
    for lang, copy in PAGE_TEXT.items():
        alternate = "en" if lang == "zh-Hant" else "zh-Hant"
        values = {**copy, "LANG": lang, "ENGINE": engine.rstrip(), "DICT_VER": ver, "DICT_CACHE_KEY": cache_key,
                  "CANONICAL": f"https://www.syndict.com/{paths[lang]}",
                  "OTHER_LANG": alternate, "OTHER_PATH": paths[alternate],
                  "OTHER_LABEL": "English" if alternate == "en" else "繁體中文"}
        html = re.sub(r"\{([A-Z_]+)\}", lambda match: values[match[1]], tpl)
        target = "keyboard.html" if lang == "zh-Hant" else "keyboard-en.html"
        (HERE / target).write_text(html, encoding="utf-8")
    return len(best), len(syls)


if __name__ == "__main__":
    n, s = build()
    print(f"網頁試打：{n:,} 個詞碼，{s} 個音節 → shida.dict.gz、keyboard.html、keyboard-en.html")
