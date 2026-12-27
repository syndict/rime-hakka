-- 普通話（明月）候選旁注客拼，按腔調設定顯示。由 gen.py 生成。
-- meihui_putong_note.txt：每行“詞<Tab>讀音”，按 UTF-8 位元組排序；讀音音節空格分隔，單字多音用 / 分隔。
-- 檔案六七 MB，不整個載入：在檔內二分查找。查不到的詞拆成表裏最長的詞＋單字首選音拼出（都有音才拼）。
local state = require("meihui_accent_state")

local function open_note()
  for _, dir in ipairs({rime_api.get_user_data_dir(), rime_api.get_shared_data_dir()}) do
    local f = io.open(dir .. "/meihui_putong_note.txt", "rb")
    if f then return f, f:seek("end") end
  end
end

local function find(env, key)
  local f = env.f
  local lo, hi = 0, env.size   -- 要找的行的起點在 [lo, hi) 裏；lo 永遠是行首
  while hi - lo > 512 do
    local mid = (lo + hi) // 2
    f:seek("set", mid - 1)
    f:read("l")                -- 跳到 mid 起第一個行首
    local pos = f:seek()
    local line = pos < hi and f:read("l") or nil
    if not line then
      hi = mid
    else
      local w = line:match("^[^\t]*")
      if w == key then return line:match("\t(.*)$") end
      if w < key then lo = pos + #line + 1 else hi = mid end
    end
  end
  f:seek("set", lo)
  for line in f:lines() do
    local w = line:match("^[^\t]*")
    if w == key then return line:match("\t(.*)$") end
    if w > key then return nil end
  end
end

local function lookup(env, text)
  local v = env.cache[text]
  if v ~= nil then return v end
  v = find(env, text)
  if not v and (utf8.len(text) or 0) > 1 then
    -- 查不到的詞從左往右取表裏最長的詞（最長 8 字），剩單字取首選音：你中國＝你＋中國
    local cps = {}
    for _, cp in utf8.codes(text) do cps[#cps + 1] = utf8.char(cp) end
    local parts, i = {}, 1
    while i <= #cps do
      local hit
      for j = math.min(#cps, i + 7), i, -1 do
        local r = not (i == 1 and j == #cps) and find(env, table.concat(cps, "", i, j))
        if r then
          hit = r:match("^[^/]*")
          parts[#parts + 1] = hit
          i = j + 1
          break
        end
      end
      if not hit then parts = nil break end
    end
    v = parts and table.concat(parts, " ")
  end
  env.n = env.n + 1
  if env.n > 3000 then env.cache, env.n = {}, 0 end
  env.cache[text] = v or false
  return v
end

local function init(env)
  state.load()
  env.f, env.size = open_note()
  env.cache, env.n = {}, 0
end

local function fini(env)
  if env.f then env.f:close() end
end

local function func(input, env)
  local o = state.get()
  local r = o.r == 1
  for cand in input:iter() do
    -- 已有注音的（普客混打裏客家話翻譯器的候選）不再查
    local v = cand.comment == "" and env.f and lookup(env, cand.text)
    if v then
      local shown = v:gsub("[a-z]+", function(s) return state.display(state.transform(s, o), r) end)
      yield(ShadowCandidate(cand, cand.type, cand.text, shown))
    else
      yield(cand)
    end
  end
end

return {init = init, func = func, fini = fini}
