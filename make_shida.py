#!/usr/bin/env python3
"""網頁試打（www.syndict.com/shuru/shida.html）的數據：讀 dist 詞庫，寫 shida.dict.gz，頁面是 shida.tpl.html → keyboard.html。

gen.py 跑完自動調用；也可單獨跑 python3 make_shida.py（dist 要先生成）。scripts/deploy-shuru.sh 把兩個檔一起傳上去。

網頁按 App 的默認腔調出字（沒做腔調設置）：
  - 每個音節的打法、注音照 dist/lua/meihui_accent_state.lua 的 transform 和 meihui_accent_spell.lua，設定全取 0；
    那兩個 Lua 改了打法，這裏的 transform0 / spellings0 要跟着改（verify_shida.py 拿 librime 對比前幾個候選）。
  - 詞：梅州、惠陽詞表全收；通用詞收全部單字、詞頻 ≥ MIN_W2 的兩字詞、≥ MIN_WN 的長詞（全收 78 萬條壓縮後也要 6 MB，現在約 1.7 MB）。
"""
import json
import math
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIST = HERE / "dist"
MIN_W2 = 250
MIN_WN = 800


def rows(name):
    body = (DIST / f"{name}.dict.yaml").read_text(encoding="utf-8").split("\n...\n", 1)[1]
    for line in body.splitlines():
        if line and not line.startswith("#"):
            p = line.split("\t")
            yield p[0], p[1], float(p[2]) if len(p) > 2 and p[2] else 1.0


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
    auto = list(rows("meihui_hakka_auto"))
    for w, c, x in auto:
        if len(w) > 1 and x < (MIN_W2 if len(w) == 2 else MIN_WN):
            continue
        best[(w, c)] = max(best.get((w, c), 0), x)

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
    import gzip
    (HERE / "shida.dict.gz").write_bytes(gzip.compress(("\n".join(lines) + "\n").encode("utf-8"), 9, mtime=0))
    ver = (DIST / "meihui_dict_version.txt").read_text(encoding="utf-8").split()[0] if (DIST / "meihui_dict_version.txt").exists() else ""
    tpl = (HERE / "shida.tpl.html").read_text(encoding="utf-8")
    (HERE / "keyboard.html").write_text(tpl.replace("{DICT_VER}", ver), encoding="utf-8")
    return len(best), len(syls)


if __name__ == "__main__":
    n, s = build()
    print(f"網頁試打：{n:,} 個詞碼，{s} 個音節 → shida.dict.gz、keyboard.html")
