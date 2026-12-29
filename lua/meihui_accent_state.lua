-- 梅惠客拼設定（腔調、r、鍵盤）：存使用者目錄 meihui_accent.txt；梅惠音→本腔讀音的換算也在這裏。由 gen.py 生成。
local M = {}
local KEYS = {"s", "a", "m", "n", "y", "i", "u", "e", "c", "j", "r", "k", "z", "l", "t", "h", "x", "g", "o", "b", "w", "d", "v", "q", "f", "p", "E", "I", "Z", "T", "Y", "N", "K", "L", "P"}
M.CHORDS = {
  {"Control+Shift+F1", "s", 0},
  {"Control+Shift+F2", "s", 1},
  {"Control+Shift+F3", "s", 2},
  {"Control+Shift+F4", "a", 0},
  {"Control+Shift+F5", "a", 1},
  {"Control+Shift+F6", "m", 0},
  {"Control+Shift+F7", "m", 1},
  {"Control+Shift+F8", "n", 0},
  {"Control+Shift+F9", "n", 1},
  {"Control+Shift+F10", "i", 0},
  {"Control+Shift+F11", "i", 1},
  {"Control+Shift+F12", "u", 0},
  {"Control+Alt+F1", "u", 1},
  {"Control+Alt+F2", "e", 0},
  {"Control+Alt+F3", "e", 1},
  {"Control+Alt+F4", "c", 0},
  {"Control+Alt+F5", "c", 1},
  {"Control+Alt+F6", "c", 2},
  {"Control+Alt+F7", "j", 0},
  {"Control+Alt+F8", "j", 1},
  {"Control+Alt+F9", "j", 2},
  {"Control+Alt+F10", "r", 0},
  {"Control+Alt+F11", "r", 1},
  {"Control+Alt+F12", "k", 0},
  {"Shift+Alt+F1", "k", 1},
  {"Shift+Alt+F2", "mode", "hakka"},
  {"Shift+Alt+F3", "mode", "putong"},
  {"Shift+Alt+F4", "y", 0},
  {"Shift+Alt+F5", "y", 1},
  {"Shift+Alt+F6", "k", 2},
  {"Shift+Alt+F7", "z", 0},
  {"Shift+Alt+F8", "z", 1},
  {"Shift+Alt+F9", "l", 0},
  {"Shift+Alt+F10", "l", 1},
  {"Shift+Alt+F11", "m", 2},
  {"Shift+Alt+F12", "l", 2},
  {"Control+Shift+Alt+F1", "e", 2},
  {"Control+Shift+Alt+F2", "t", 0},
  {"Control+Shift+Alt+F3", "t", 1},
  {"Control+Shift+Alt+F4", "h", 0},
  {"Control+Shift+Alt+F5", "h", 1},
  {"Control+Shift+Alt+F6", "x", 0},
  {"Control+Shift+Alt+F7", "x", 1},
  {"Control+Shift+Alt+F8", "g", 0},
  {"Control+Shift+Alt+F9", "g", 1},
  {"Control+Shift+Alt+F10", "o", 0},
  {"Control+Shift+Alt+F11", "o", 1},
  {"Control+Shift+Alt+F12", "b", 0},
  {"Control+Alt+a", "b", 1},
  {"Control+Alt+b", "w", 0},
  {"Control+Alt+c", "w", 1},
  {"Control+Alt+d", "w", 2},
  {"Control+Alt+e", "d", 0},
  {"Control+Alt+f", "d", 1},
  {"Control+Alt+g", "x", 2},
  {"Control+Alt+h", "x", 3},
  {"Control+Alt+i", "x", 4},
  {"Control+Alt+j", "s", 3},
  {"Control+Alt+k", "v", 0},
  {"Control+Alt+l", "v", 1},
  {"Control+Alt+m", "q", 0},
  {"Control+Alt+n", "q", 1},
  {"Control+Alt+o", "c", 3},
  {"Control+Alt+p", "f", 0},
  {"Control+Alt+q", "f", 1},
  {"Control+Alt+r", "p", 0},
  {"Control+Alt+s", "p", 1},
  {"Control+Alt+t", "p", 2},
  {"Control+Alt+u", "E", 0},
  {"Control+Alt+v", "E", 1},
  {"Control+Alt+w", "I", 0},
  {"Control+Alt+x", "I", 1},
  {"Control+Alt+y", "Z", 0},
  {"Alt+F1", "Z", 1},
  {"Alt+F2", "Z", 2},
  {"Alt+F3", "Z", 3},
  {"Alt+F4", "T", 0},
  {"Alt+F5", "T", 1},
  {"Alt+F6", "Y", 0},
  {"Alt+F7", "Y", 1},
  {"Alt+F8", "N", 0},
  {"Alt+F9", "N", 1},
  {"Alt+F10", "k", 3},
  {"Alt+F11", "K", 0},
  {"Alt+F12", "K", 1},
  {"Shift+F9", "L", 0},
  {"Shift+F10", "L", 1},
  {"Shift+F11", "L", 2},
  {"Shift+F12", "P", 0},
  {"Control+F1", "P", 1}
}
M.HAKKA = {[0] = "meihui_hakka", [1] = "meihui_hakka_k", [2] = "meihui_mix", [3] = "meihui_hakka_9", [4] = "meihui_mix_9"}
M.PUTONG = "meihui_putong"
M.PUTONG9 = "meihui_putong_9"
-- k（方案）由 K（0 普客分離、1 普客混打）和 L（客家話佈局 0 26 鍵、1 薪典極速客鍵、2 九宮格）推出
local K_OF = {[0] = {[0] = 0, [1] = 1, [2] = 3}, [1] = {[0] = 2, [1] = 2, [2] = 4}}
local KL_OF = {[0] = {0, 0}, [1] = {0, 1}, [2] = {1, 0}, [3] = {0, 2}, [4] = {1, 2}}
function M.is_t9(k) return k == 3 or k == 4 end
function M.is_mix(k) return k == 2 or k == 4 end
-- 分離時按“普”切到的普通話方案（P＝1 九宮格）
function M.putong(o)
  o = o or M.get()
  return o.P == 1 and M.PUTONG9 or M.PUTONG
end
function M.is_putong(sid) return sid == M.PUTONG or sid == M.PUTONG9 end
-- 各客家話方案：k＝哪種鍵盤（3 九宮格），tone＝有調號鍵的版本是六調還是七調鍵盤
M.INFO = {}
for k, base in pairs(M.HAKKA) do
  M.INFO[base] = {k = k}
  for _, n in ipairs({6, 7}) do M.INFO[base .. "_t" .. n] = {k = k, tone = n} end
end
-- 調號鍵（Shift+F1…F8）：送的是調類（八調號寫法），Lua 按設定換成用戶那套調號再接進輸入
M.TONE_CHORDS = {{"Shift+F1", "1"}, {"Shift+F2", "2"}, {"Shift+F3", "3"}, {"Shift+F5", "5"}, {"Shift+F6", "6"}, {"Shift+F7", "7"}, {"Shift+F8", "8"}}
M.T9 = "22233344455566677778889999"
M.T9_TONE = "abcdefghi"

-- 按設定該用的方案：k 鍵盤；T＝1 打調號，就用帶調號鍵的版本（Y＝1 七調鍵盤）
function M.schema(o)
  o = o or M.get()
  local base = M.HAKKA[o.k] or M.HAKKA[0]
  if o.T == 1 then return base .. "_t" .. (o.Y == 1 and 7 or 6) end
  return base
end

-- 調類（八調號寫法）→ 用戶打的調號。N＝1 順序號：六調 1 2 3 4 5 6，七調 1 2 3 4 5 6 7
local SEQ = {[0] = {["1"] = "1", ["2"] = "2", ["3"] = "3", ["5"] = "4", ["6"] = "4", ["7"] = "5", ["8"] = "6", ["0"] = "0"},
             [1] = {["1"] = "1", ["2"] = "2", ["3"] = "3", ["5"] = "4", ["6"] = "5", ["7"] = "6", ["8"] = "7", ["0"] = "0"}}
function M.tone_token(cat, o)
  if o.N == 1 then return SEQ[o.Y == 1 and 1 or 0][cat] end
  return cat
end

-- 七調（陸河型）去聲分陰陽：meihui_qu.txt（字<Tab>5／6／56，make_qu.py 按音典海陸片定），沒收的字 5、6 都認
local qu
function M.qu(ch)
  if not qu then
    qu = {}
    for _, dir in ipairs({rime_api.get_user_data_dir(), rime_api.get_shared_data_dir()}) do
      local f = io.open(dir .. "/meihui_qu.txt", "r")
      if f then
        for line in f:lines() do
          local c, t = line:match("^([^\t#]+)\t(%d+)$")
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
  if t == nil or t == "" then return {}, "" end
  local cats = t
  if t == "5" and o.Y == 1 then cats = (ch and M.qu(ch)) or "56" end
  local toks, shown = {}, {}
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
  local o = {}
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
    for _, k in ipairs({"t", "n", "h", "v"}) do M.set(k, 0) end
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
    for _, kk in ipairs(KEYS) do f:write(kk .. "=" .. o[kk] .. "\n") end
    f:close()
  end
end

-- 另外也能打的讀音併成一張表（字串、表、nil 都收，去重）
local function merge(...)
  local out, seen = {}, {}
  for i = 1, select("#", ...) do
    local v = select(i, ...)
    if type(v) == "string" then v = {v} end
    for _, s in ipairs(v or {}) do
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
  x = x:gsub("aeng$", ({[0] = "ang", "en", "iang"})[o.l]):gsub("aeg$", ({[0] = "ag", "ed", "iag"})[o.l])
  x = x:gsub("aen$", o.l == 1 and "en" or "ang"):gsub("aed$", o.l == 1 and "ed" or "ag")
  x = x:gsub("^ny", o.w > 0 and "n" or "ng")                         -- 泥母：年 ngien／nien
  if o.w == 2 then x = x:gsub("^ngi", "ni") end                      -- 興寧：牛 niu
  -- 香寫（p）：1 興寧、五華 hi → sh（香 shong、休 shu、喜 shi）；2 寫香不分 si hi → xi，zi ci → ji qi
  if o.p == 1 then
    if x:match("^hi[aoeu]") then x = "sh" .. x:sub(3) elseif x:match("^hi") then x = "s" .. x end
  elseif o.p == 2 and not x:match("^[zcs]ii") then
    local c = x:match("^([zcsh])i")
    if c then x = ({z = "j", c = "q", s = "x", h = "x"})[c] .. x:sub(2) end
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
    x = x:sub(1, -3) .. ({"a", "ie", "ee"})[o.Z] .. x:sub(-1)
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
