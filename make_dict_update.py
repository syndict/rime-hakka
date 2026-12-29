#!/usr/bin/env python3
"""把 dist 的詞表做成 App 內“更新詞表”用的網站更新包（先跑 gen.py）。

輸出 dict-update/：
  manifest.json                         版本、說明、各檔 SHA-256／大小／壓縮包路徑
  files/<sha256 前 16 位>/<檔名>.gz     內容定址：同內容同路徑，CDN 快取不會拿錯版本
App（rime-android/engine/DictUpdate.java）讀 manifest，版本比本機新才下載，只下 SHA-256 不同的檔。
上傳到網站 /shuru/dict/ 由網站倉庫的 scripts/ime-dict-update.sh 做（本倉庫不寫服務器地址）。

manifest 的 format：App 認得的格式號（DictUpdate.FORMAT）。改了 App 讀不懂的東西（新方案要新 Lua 等）時加 1，
舊 App 會提示去下載新版，而不是裝上用不了的詞表。
用法：python3 make_dict_update.py
"""
import ast
import datetime
import gzip
import hashlib
import json
import re
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIST = HERE / "dist"
OUT = HERE / "dict-update"
FORMAT = 3   # 2026-12-25：詞庫碼帶聲調（ngai2），舊 Lua 認不得；2：2026-12-21 遇攝三等標記 zhyu ngyu


def gen_const(name):
    """從 gen.py 取常量（清單只在 gen.py 定一處）。"""
    tree = ast.parse((HERE / "gen.py").read_text(encoding="utf-8"))
    consts = {t.id: node.value for node in tree.body if isinstance(node, ast.Assign)
              for t in node.targets if isinstance(t, ast.Name)}

    def ev(n):   # 清單裏可以寫別的常量名（DATA_TEXT_FILES 有 QU_FILE）
        if isinstance(n, ast.Name):
            return ev(consts[n.id])
        if isinstance(n, (ast.List, ast.Tuple)):
            return [ev(e) for e in n.elts]
        return ast.literal_eval(n)
    if name not in consts:
        raise SystemExit(f"gen.py 裏找不到 {name}")
    return ev(consts[name])


def forms(path):
    """惠陽聲／梅州詞表說法表（build.py、sync.py 生成）裏不同的詞形。"""
    out = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        p = line.split("\t")
        if line.startswith("#") or len(p) < 3 or p[0] == "lemma_key":
            continue
        out.add(p[2])
    return out


def words(path, block=None):
    """詞庫裏不同的詞（第一欄）；block＝只算某一段（gen.py 分段寫的“# ── 塊：名”）。"""
    seen, body, cur = set(), False, None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line == "...":
            body = True
            continue
        m = re.match(r"# ── 塊：(\w+)", line)
        if m:
            cur = m.group(1)
            continue
        if body and line and not line.startswith("#") and "\t" in line and (block is None or cur == block):
            seen.add(line.split("\t", 1)[0])
    return seen


def updatable_files():
    """同 gen.py 的 UPDATABLE_FILES：主詞庫、它 import 的各檔、DATA_TEXT_FILES。"""
    main = (DIST / "meihui_hakka.dict.yaml").read_text(encoding="utf-8")
    tables = re.findall(r"^  - (\S+)$", main.split("import_tables:", 1)[1], re.M)
    return ["meihui_hakka.dict.yaml", *(f"{t}.dict.yaml" for t in tables), *gen_const("DATA_TEXT_FILES")]


def main():
    files = updatable_files()
    vfile = DIST / gen_const("DATA_VERSION_FILE")
    version, digest = vfile.read_text(encoding="utf-8").split()[:2]
    assert re.fullmatch(r"\d{8}-\d{4}", version), version
    h = hashlib.sha256()   # 和 gen.py write_data_version 同算法：dist 改過而沒重跑 gen.py 就不出包
    for name in files:
        h.update(name.encode() + b"\0" + hashlib.sha256((DIST / name).read_bytes()).digest())
    if h.hexdigest() != digest:
        raise SystemExit("dist 的數據檔和版本號對不上：先重跑 gen.py")

    if OUT.exists():
        shutil.rmtree(OUT)
    entries = []
    for name in files:
        data = (DIST / name).read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        rel = f"files/{sha[:16]}/{name}.gz"
        dst = OUT / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(gzip.compress(data, compresslevel=9, mtime=0))
        entries.append({"name": name, "sha256": sha, "size": len(data), "path": rel, "gz_size": dst.stat().st_size})

    # 說明按各詞表本身收了多少個詞算（不是各詞庫檔的條數：三表重複的詞、和自動注音同詞同碼的只在一個檔裏）
    # 按話分：梅州話＝梅州詞表（meizhou 檔），惠陽話＝惠陽聲
    hy = forms(HERE / "data/huiyang_forms.tsv")
    mz = words(DIST / "meihui_hakka_meizhou.dict.yaml") | forms(HERE / "data/meizhou_forms.tsv")
    note = (f"梅州話 {len(mz):,} 個詞、惠陽話 {len(hy):,} 個，"
            f"合計 {len(mz | hy):,} 個（同一個詞只收一次）")
    manifest = {
        "format": FORMAT,
        "version": version,
        "published": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": note,
        "files": entries,
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    total = sum(e["gz_size"] for e in entries)
    print(f"詞表更新包 {version}：{len(entries)} 個檔，壓縮後 {total / 1048576:.1f} MB → {OUT}")
    print(note)


if __name__ == "__main__":
    main()
