"""頂欄光標鍵的細箭頭（backgrounds/chev_left.png、chev_right.png）。
MDI 的 chevron 筆畫太粗（2026-12-20 用戶），自己畫：黑色、透明底，引擎按 candidate_text_color 着色（patch_engine.sh [2d]）。
圖 120px 見方，頂欄裏縮到約 28dp；筆畫 6px ≈ 1.4dp。"""
from pathlib import Path
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
N, SS, W = 120, 8, 6     # 邊長、超採樣倍數、筆畫寬（px）


def chevron(right):
    big = N * SS
    im = Image.new("L", (big, big), 0)
    d = ImageDraw.Draw(im)
    pts = [(0.56, 0.31), (0.43, 0.5), (0.56, 0.69)]
    if right:
        pts = [(1 - x, y) for x, y in pts]
    xy = [(x * big, y * big) for x, y in pts]
    w = W * SS
    d.line(xy, fill=255, width=w, joint="curve")
    for x, y in (xy[0], xy[-1]):   # 圓頭
        d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=255)
    a = im.resize((N, N), Image.LANCZOS)
    out = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    out.putalpha(a)
    return out


for name, right in (("chev_left", False), ("chev_right", True)):
    chevron(right).save(HERE / "backgrounds" / f"{name}.png", optimize=True)
    print(name)
