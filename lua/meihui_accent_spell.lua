-- 本腔讀音的各種打法（濾鏡、滑行輸入共用）。由 gen.py 生成。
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
