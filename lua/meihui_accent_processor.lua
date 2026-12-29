-- 收設置頁、客／普／英鍵送來的快捷鍵：存設定、切方案。由 gen.py 生成。
-- 要排在 ascii_composer 前面：英文狀態下也得收到“切回客家話”。
local state = require("meihui_accent_state")
local spellings = require("meihui_accent_spell")

-- ── 滑行輸入 ──
-- 引擎（Kewen.java）送：Control+Alt+z、手指經過的字母（有意的：首尾、拐彎、停留，連送兩次）、Control+Alt+z。
-- 這裏按本腔調能打的音節挑一個：首尾字母固定；用上有意字母越多越好，路過的輔音少用，路過的元音、
-- 聲母 ng zh ch sh 的第二個字母可用可不用；再比頻次（同一條軌跡取常用的，要冷僻的就在那個字母上拐彎或停一下）。音節表 meihui_glide.txt（gen.py 生成）。
-- 薪典極速客鍵（meihui_hakka_k）：zh ch sh ng 各是一個鍵，引擎送成 j q x r；候選音節照樣換算再比（r 聲母那一鍵沒有，先換成 y 讓它對不上）。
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
        local sp, fl, w = line:match("^(%l+)\t([hp])\t(%d+)$")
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
  env.glide = KeyEvent("Control+Alt+z")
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
