-- 按腔調設定篩候選、改注音。詞庫碼是梅惠音（豪韻記作 ao）。由 gen.py 生成。
local state = require("meihui_accent_state")
local transform, display = state.transform, state.display

local spellings = require("meihui_accent_spell")

-- 輸入能否切成各音節的某種打法；能的話 pick 記下各音節用的那種打法的注音。
-- 簡拼：一個音節可以只打頭一個字母（zh ch sh 可打兩個），同方案的 abbrev 規則；注音照出全音。
-- bad 記已知切不通的 (位置, 音節序)，免得長詞反覆回溯。
local function match(s, pos, alts, idx, pick, bad, abbr)
  if idx > #alts then return pos > #s end
  local key = pos * 64 + idx
  if bad[key] then return false end
  local list = alts[idx].list
  for k, v in ipairs(list) do
    if s:sub(pos, pos + #v - 1) == v and match(s, pos + #v, alts, idx + 1, pick, bad, abbr) then
      pick[idx] = alts[idx].shows[k]
      return true
    end
  end
  if not abbr then
    bad[key] = true
    return false
  end
  for k, v in ipairs(list) do
    local n = v:match("^[zcs]h.") and 2 or 1
    for m = n, 1, -1 do
      if #v > m and s:sub(pos, pos + m - 1) == v:sub(1, m) and match(s, pos + m, alts, idx + 1, pick, bad, abbr) then
        pick[idx] = alts[idx].shows[k]
        return true
      end
    end
  end
  bad[key] = true
  return false
end

local function init(env)
  state.load()
end

local function func(input, env)
  local o = state.get()
  local r = o.r == 1
  local text = env.engine.context.input
  -- 靠簡拼才對得上的候選壓在同長度的全拼候選後面（只打 s 先出 sii 的字、mhe 先出 m he），最多壓 100 個
  local held = {}
  local function flush()
    for _, c in ipairs(held) do yield(c) end
    held = {}
  end
  for cand in input:iter() do
    local code = cand.comment
    if #held > 0 and cand._end < held[1]._end then flush() end
    if code == nil or not code:match("^[a-z]+[a-z ]*$") then
      yield(cand)
    else
      local seg = text:sub(cand.start + 1, cand._end):gsub("[' ]", "")
      local alts, shown = {}, {}
      for syl in code:gmatch("%S+") do
        local x, xau = transform(syl, o)
        alts[#alts + 1] = spellings(x, o, r, xau)
      end
      if match(seg, 1, alts, 1, shown, {}, false) then
        yield(ShadowCandidate(cand, cand.type, cand.text, table.concat(shown, " ")))
      elseif match(seg, 1, alts, 1, shown, {}, true) then
        held[#held + 1] = ShadowCandidate(cand, cand.type, cand.text, table.concat(shown, " "))
        if #held >= 100 then flush() end
      end
    end
  end
  flush()
end

return {init = init, func = func}
