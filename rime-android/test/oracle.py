# 從腔調題的選項讀音推出各設定下“小字該不該畫”，不抄引擎的判斷
import importlib.util, itertools, json, re, sys
spec = importlib.util.spec_from_file_location('g', sys.argv[1]); g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
opts = {}
for chip, q, ans, *_ in g.ACCENT_QUESTIONS:
    for lab, _, steps in ans:
        for k, v in steps:
            if k in "spr" and len(steps) == 1:
                opts.setdefault(k, {})[v] = lab
cases = []
for s, p, r in itertools.product(sorted(opts["s"]), sorted(opts["p"]), sorted(opts["r"])):
    words = (opts["s"][s] + " " + opts["p"][p] + " " + opts["r"][r]).split()
    retro = any(re.match(r"[zcs]h", w) for w in opts["s"][s].split())      # 詩四：還有翹舌聲母嗎
    jqx_native = any(re.match(r"[jqx]", w) for w in opts["p"][p].split())  # 香寫：j q x 自己拼音
    r_native = any(re.match(r"r", w) for w in opts["r"][r].split())        # 一姨影：r 自己是聲母
    cases.append({"s": s, "p": p, "r": r, "labels": " / ".join([opts["s"][s], opts["p"][p], opts["r"][r]]),
                  "zh": retro and not jqx_native, "ng": not r_native})
json.dump(cases, sys.stdout, ensure_ascii=False)
