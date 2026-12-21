#!/usr/bin/env bash
# 從生產庫導出梅惠字表正本（字表重判表 mh_char_rejudge）到 data/meihui_char_table.tsv，網站詞表到 data/meihui_forms.tsv。
# 全站梅惠只有這一張字表；按取音優先序（sort_no）排，一行＝字頭＋異體欄的字共用一個音。
set -euo pipefail
cd "$(dirname "$0")"
# 生產庫的 SSH 目標（user@host）不寫進腳本：環境變數 SYNDICT_SSH，或本目錄的 .ssh_target（不進倉庫）
TARGET="${SYNDICT_SSH:-$(cat .ssh_target 2>/dev/null || true)}"
[ -n "$TARGET" ] || { echo "缺 SSH 目標：設 SYNDICT_SSH 或寫進 .ssh_target"; exit 1; }
ssh "$TARGET" "mysql dictionary -B -N -e \"SELECT sort_no, head, IFNULL(variants,''), pinyin, IFNULL(alt_py,'') FROM mh_char_rejudge WHERE deleted=0 AND red=0 AND pinyin IS NOT NULL AND pinyin<>'' ORDER BY sort_no, id\"" \
| python3 -c '
import sys, unicodedata
print("id\tdialect\tpinyin")
for line in sys.stdin:
    sn, head, var, py, alt = line.rstrip("\n").split("\t")
    chars = head + "".join(c for c in var if unicodedata.name(c, "").startswith("CJK"))
    print(f"{sn}\t{chars}\t{py}")
    if alt:
        print(f"{sn}\t{chars}\t{alt}")
' > data/meihui_char_table.tsv
wc -l data/meihui_char_table.tsv

# 釋義、備註（例詞“投～”“見“咖～””）：gen.py 用來按例詞和普通話讀音對應挑多音字的讀音
ssh "$TARGET" "mysql dictionary -B -N -e \"SELECT sort_no, head, IFNULL(variants,''), pinyin, IFNULL(alt_py,''), IFNULL(gloss,''), IFNULL(note,'') FROM mh_char_rejudge WHERE deleted=0 AND red=0 AND pinyin IS NOT NULL AND pinyin<>'' ORDER BY sort_no, id\"" \
| python3 -c '
import sys
print("id\thead\tpinyin\tgloss\tnote")
for line in sys.stdin:
    sn, head, var, py, alt, gloss, note = line.rstrip("\n").split("\t")
    for p in [py] + ([alt] if alt else []):
        print(f"{sn}\t{head}\t{p}\t{gloss}\t{note}")
' > data/meihui_char_gloss.tsv
wc -l data/meihui_char_gloss.tsv
# 網站詞表（梅惠客家話詞表的參考音說法，一行一個說法）：gen.py 的詞庫主體
ssh "$TARGET" "mysql dictionary -B -e \"SELECT id, entry_lemma_key, hanzi, pinyin, COALESCE(freq_grade,'') FROM md_region_reading WHERE dialect_classification=1 AND source_type='REFERENCE' ORDER BY id\"" > data/meihui_forms.tsv
wc -l data/meihui_forms.tsv
