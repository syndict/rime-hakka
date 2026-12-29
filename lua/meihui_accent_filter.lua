-- 按腔調設定篩候選、改注音。詞庫碼是梅惠音（豪韻記作 ao）、帶八調號。由 gen.py 生成。
local state = require("meihui_accent_state")
local transform = state.transform

local spellings = require("meihui_accent_spell")

-- 單打 z c s 先出 zii cii sii 的字（2026-12-28）：s 現在是簡拼，Rime 會混出兩三千個 s／sh 字，同字只給一個候選
-- （事 先給 she5、做 先給 zo5），等它排完太慢。這些字由濾鏡自己按這個讀音的詞頻先出，Rime 給的同字跳過。
-- 字表由 gen.py 從詞庫生成：{字, 讀音}，按詞頻排好。
local ZCS = {
  z = {{"做", "zii5"}, {"之", "zii1"}, {"組", "zii3"}, {"子", "zii3"}, {"租", "zii1"}, {"紫", "zii3"}, {"祖", "zii3"}, {"資", "zii1"}, {"茲", "zii1"}, {"仔", "zii3"}, {"阻", "zii3"}, {"姿", "zii1"}, {"梓", "zii3"}, {"籽", "zii3"}, {"滋", "zii1"}, {"齜", "zii1"}, {"吱", "zii1"}, {"孜", "zii1"}, {"諮", "zii1"}, {"緇", "zii1"}, {"狙", "zii1"}, {"賜", "zii5"}, {"甾", "zii1"}, {"孖", "zii1"}, {"笫", "zii3"}, {"雎", "zii1"}, {"淄", "zii1"}, {"訾", "zii1"}, {"俎", "zii3"}, {"咨", "zii1"}, {"倳", "zii5"}, {"耔", "zii3"}, {"錙", "zii1"}, {"菹", "zii1"}, {"粢", "zii1"}, {"菑", "zii1"}, {"詛", "zii3"}, {"貲", "zii1"}, {"髭", "zii1"}, {"呰", "zii3"}, {"嗞", "zii1"}, {"嵫", "zii1"}, {"茬", "zii1"}, {"秭", "zii3"}, {"孳", "zii1"}, {"澬", "zii1"}, {"鯔", "zii1"}, {"漬", "zii5"}, {"輜", "zii1"}, {"杍", "zii3"}, {"虸", "zii3"}, {"秄", "zii3"}, {"蒩", "zii1"}, {"靻", "zii3"}, {"珇", "zii3"}, {"鎡", "zii1"}, {"鼒", "zii1"}, {"疵", "zii1"}, {"爼", "zii3"}, {"鰦", "zii1"}, {"姕", "zii1"}, {"胾", "zii5"}, {"沮", "zii1"}, {"孶", "zii1"}, {"胏", "zii3"}, {"鮆", "zii1"}, {"剚", "zii5"}, {"訿", "zii3"}, {"齍", "zii1"}, {"茈", "zii3"}, {"觜", "zii1"}, {"齎", "zii1"}, {"葘", "zii1"}, {"椔", "zii1"}, {"鄑", "zii1"}, {"湽", "zii1"}, {"頿", "zii1"}, {"頾", "zii1"}, {"輺", "zii1"}, {"鶅", "zii1"}, {"媊", "zii1"}, {"鍿", "zii1"}, {"跐", "zii3"}, {"啙", "zii3"}, {"鈭", "zii1"}, {"稵", "zii1"}, {"搊", "zii1"}, {"蒫", "zii1"}, {"賫", "zii1"}, {"欸", "zii3"}, {"㑳", "zii1"}, {"㜽", "zii3"}, {"㠿", "zii1"}, {"㧗", "zii3"}, {"㰣", "zii1"}, {"䊷", "zii1"}, {"䎩", "zii1"}, {"䔂", "zii3"}, {"䔃", "zii3"}, {"䖪", "zii1"}, {"䣎", "zii1"}, {"䶥", "zii1"}, {"兹", "zii1"}, {"缁", "zii1"}, {"谘", "zii1"}, {"𠂔", "zii3"}, {"𣳩", "zii1"}, {"𣸆", "zii3"}, {"𥀜", "zii1"}, {"𦎸", "zii5"}, {"𦸜", "zii1"}, {"𦺱", "zii1"}, {"𧂐", "zii5"}, {"𧄗", "zii1"}, {"𧞓", "zii1"}, {"𨚖", "zii1"}, {"𩄠", "zii1"}, {"𩆂", "zii1"}, {"𪑿", "zii1"}, {"𪕊", "zii1"}, {"𪗉", "zii1"}, {"𪗋", "zii1"}},
  c = {{"此", "cii3"}, {"字", "szii5"}, {"次", "cii5"}, {"自", "cii5"}, {"詞", "cii2"}, {"飼", "cii5"}, {"初", "cii1"}, {"試", "cii5"}, {"楚", "cii3"}, {"粗", "cii1"}, {"助", "cii5"}, {"刺", "cii3"}, {"醋", "cii5"}, {"辭", "cii2"}, {"措", "cii3"}, {"磁", "cii2"}, {"瓷", "cii2"}, {"慈", "cii2"}, {"茨", "cii2"}, {"雌", "cii1"}, {"祠", "cii2"}, {"蛆", "cii1"}, {"廁", "cii5"}, {"雛", "cii1"}, {"鋤", "cii2"}, {"祚", "cii5"}, {"疵", "cii2"}, {"礎", "cii3"}, {"恣", "cii5"}, {"芻", "cii1"}, {"佽", "cii5"}, {"疽", "cii1"}, {"蚝", "cii5"}, {"齟", "cii5"}, {"憷", "cii3"}, {"鶿", "cii2"}, {"牸", "cii5"}, {"徂", "cii2"}, {"胙", "cii5"}, {"殂", "cii2"}, {"茬", "cii2"}, {"濋", "cii3"}, {"辤", "cii2"}, {"佌", "cii3"}, {"芓", "cii5"}, {"茌", "cii2"}, {"阼", "cii5"}, {"趄", "cii1"}, {"嗣", "cii2"}, {"茡", "cii5"}, {"絘", "cii5"}, {"颸", "cii1"}, {"麤", "cii1"}, {"鉏", "cii2"}, {"朿", "cii3"}, {"稚", "cii1"}, {"跐", "cii3"}, {"莿", "cii3"}, {"鈭", "cii1"}, {"椘", "cii3"}, {"儊", "cii5"}, {"鶵", "cii2"}, {"犓", "cii1"}, {"庛", "cii3"}, {"厝", "cii5"}, {"薋", "cii2"}, {"礠", "cii2"}, {"垐", "cii2"}, {"伹", "cii1"}, {"砠", "cii1"}, {"胔", "cii2"}, {"岨", "cii1"}, {"孖", "cii5"}, {"齹", "cii2"}, {"濨", "cii2"}, {"沮", "cii1"}, {"漦", "cii2"}, {"鷀", "cii2"}, {"眥", "cii5"}, {"蚩", "cii2"}, {"甆", "cii2"}, {"螆", "cii5"}, {"骴", "cii2"}, {"蛓", "cii3"}, {"齭", "cii3"}, {"苴", "cii1"}, {"薺", "cii2"}, {"茈", "cii2"}, {"蒭", "cii1"}, {"嵯", "cii1"}, {"柌", "cii2"}, {"麁", "cii1"}, {"齼", "cii3"}, {"麆", "cii1"}, {"稺", "cii5"}, {"泚", "cii3"}, {"觕", "cii1"}, {"麄", "cii1"}, {"髊", "cii5"}, {"孠", "cii2"}, {"媰", "cii2"}, {"辝", "cii2"}, {"飺", "cii2"}, {"欼", "cii3"}, {"孳", "cii5"}, {"澬", "cii2"}, {"豠", "cii2"}, {"駔", "cii1"}, {"蒩", "cii1"}, {"玼", "cii2"}, {"遟", "cii5"}, {"穉", "cii1"}, {"飵", "cii5"}, {"秨", "cii5"}, {"縒", "cii1"}, {"孶", "cii5"}, {"菆", "cii5"}, {"萕", "cii2"}, {"坥", "cii1"}, {"蔖", "cii3"}, {"謘", "cii5"}, {"耡", "cii2"}, {"厠", "cii5"}, {"㓨", "cii3"}, {"㡹", "cii3"}, {"㢀", "cii3"}, {"㤵", "cii2"}, {"㧘", "cii5"}, {"㱀", "cii3"}, {"㱴", "cii5"}, {"㳻", "cii5"}, {"䅳", "cii2"}, {"䆅", "cii2"}, {"䏣", "cii1"}, {"䐢", "cii5"}, {"䔘", "cii5"}, {"䕌", "cii1"}, {"䙘", "cii3"}, {"䛋", "cii3"}, {"䜴", "cii5"}, {"䝒", "cii5"}, {"䢐", "cii2"}, {"䢸", "cii1"}, {"䯸", "cii5"}, {"䰍", "cii5"}, {"䳐", "cii5"}, {"刾", "cii3"}, {"厕", "cii5"}, {"荠", "cii2"}, {"辞", "cii2"}, {"锄", "cii2"}, {"飤", "cii5"}, {"饲", "cii5"}, {"鴜", "cii2"}, {"鹚", "cii2"}, {"𠈈", "cii3"}, {"𠊷", "cii5"}, {"𠟴", "cii3"}, {"𠿝", "cii1"}, {"𡘌", "cii3"}, {"𡳆", "cii1"}, {"𢴧", "cii5"}, {"𣐑", "cii2"}, {"𣣌", "cii5"}, {"𣨐", "cii2"}, {"𣻐", "cii1"}, {"𤿚", "cii1"}, {"𥼡", "cii1"}, {"𥿆", "cii2"}, {"𦃘", "cii5"}, {"𦍧", "cii1"}, {"𦎸", "cii5"}, {"𦥐", "cii5"}, {"𦷝", "cii1"}, {"𧃘", "cii5"}, {"𧆓", "cii1"}, {"𧇣", "cii5"}, {"𧉠", "cii5"}, {"𧊒", "cii5"}, {"𧐅", "cii1"}, {"𧓉", "cii2"}, {"𧧒", "cii3"}, {"𧱑", "cii2"}, {"𧱛", "cii5"}, {"𧺼", "cii3"}, {"𨌅", "cii2"}, {"𩆂", "cii2"}, {"𩋩", "cii5"}, {"𩜴", "cii2"}, {"𩢑", "cii3"}, {"𩹈", "cii5"}, {"𩾔", "cii5"}, {"𪆷", "cii2"}, {"𪓐", "cii3"}, {"𪙉", "cii1"}, {"𪙳", "cii5"}},
  s = {{"事", "sii5"}, {"使", "sii3"}, {"字", "szii5"}, {"數", "sii5"}, {"斯", "sii2"}, {"酥", "sii1"}, {"師", "sii1"}, {"素", "sii5"}, {"蘇", "sii1"}, {"思", "sii1"}, {"似", "sii5"}, {"史", "sii3"}, {"司", "sii1"}, {"絲", "sii1"}, {"士", "sii5"}, {"寺", "sii5"}, {"食", "sii5"}, {"世", "sii5"}, {"私", "sii1"}, {"訴", "sii5"}, {"仕", "sii5"}, {"疏", "sii1"}, {"賜", "sii5"}, {"獅", "sii1"}, {"梳", "sii1"}, {"駛", "sii3"}, {"巳", "sii5"}, {"嗣", "sii5"}, {"飼", "sii1"}, {"祀", "sii5"}, {"廝", "sii1"}, {"甦", "sii1"}, {"柿", "sii5"}, {"蔬", "sii1"}, {"伺", "sii5"}, {"鍶", "sii1"}, {"俟", "sii5"}, {"厶", "sii1"}, {"笥", "sii5"}, {"姒", "sii5"}, {"汜", "sii5"}, {"亊", "sii5"}, {"愫", "sii5"}, {"穌", "sii1"}, {"緦", "sii1"}, {"嗉", "sii5"}, {"兕", "sii3"}, {"愬", "sii5"}, {"涘", "sii5"}, {"螄", "sii1"}, {"鷥", "sii1"}, {"疋", "sii1"}, {"菥", "sii1"}, {"耜", "sii5"}, {"攺", "sii5"}, {"澌", "sii5"}, {"葸", "sii3"}, {"屣", "sii3"}, {"佀", "sii5"}, {"禩", "sii5"}, {"綀", "sii1"}, {"凘", "sii1"}, {"虒", "sii1"}, {"纚", "sii3"}, {"疎", "sii1"}, {"蓰", "sii3"}, {"傃", "sii5"}, {"蕬", "sii1"}, {"覗", "sii1"}, {"恖", "sii1"}, {"杫", "sii5"}, {"枲", "sii3"}, {"毹", "sii1"}, {"蒒", "sii1"}, {"籔", "sii5"}, {"楒", "sii1"}, {"鐁", "sii1"}, {"泤", "sii5"}, {"踈", "sii1"}, {"竢", "sii5"}, {"簁", "sii1"}, {"罳", "sii1"}, {"戺", "sii5"}, {"橾", "sii1"}, {"鈶", "sii5"}, {"蘓", "sii1"}, {"禗", "sii1"}, {"褷", "sii1"}, {"飠", "sii5"}, {"鼶", "sii1"}, {"捒", "sii5"}, {"洍", "sii5"}, {"禠", "sii1"}, {"蹝", "sii3"}, {"鋖", "sii1"}, {"悤", "sii1"}, {"縰", "sii3"}, {"躧", "sii3"}, {"偲", "sii1"}, {"儩", "sii5"}, {"簛", "sii1"}, {"柹", "sii5"}, {"萆", "sii3"}, {"籭", "sii1"}, {"襹", "sii1"}, {"磃", "sii1"}, {"羠", "sii3"}, {"蜤", "sii1"}, {"蟴", "sii1"}, {"燍", "sii1"}, {"欐", "sii1"}, {"膆", "sii5"}, {"謕", "sii1"}, {"塐", "sii5"}, {"榹", "sii1"}, {"矖", "sii3"}, {"螋", "sii1"}, {"薙", "sii3"}, {"傂", "sii1"}, {"螔", "sii1"}, {"厮", "sii1"}, {"矋", "sii3"}, {"囌", "sii1"}, {"諰", "sii3"}, {"鰤", "sii1"}, {"㒋", "sii1"}, {"㡏", "sii1"}, {"㢝", "sii1"}, {"㨞", "sii5"}, {"㫹", "sii5"}, {"㭒", "sii5"}, {"㴲", "sii1"}, {"㺇", "sii1"}, {"㺨", "sii1"}, {"㽄", "sii1"}, {"㽰", "sii1"}, {"㾷", "sii1"}, {"䈚", "sii3"}, {"䌳", "sii1"}, {"䒨", "sii3"}, {"䔮", "sii1"}, {"䛾", "sii5"}, {"䟽", "sii5"}, {"䫢", "sii1"}, {"丝", "sii1"}, {"稣", "sii1"}, {"苏", "sii1"}, {"赐", "sii5"}, {"饣", "sii5"}, {"饲", "sii1"}, {"騃", "sii5"}, {"𠒃", "sii3"}, {"𠒅", "sii3"}, {"𠪙", "sii3"}, {"𢓪", "sii5"}, {"𢨪", "sii5"}, {"𣩠", "sii5"}, {"𣳪", "sii5"}, {"𤕟", "sii1"}, {"𤟧", "sii3"}, {"𤢘", "sii5"}, {"𤤐", "sii5"}, {"𤴙", "sii1"}, {"𥄶", "sii1"}, {"𥏳", "sii5"}, {"𥕶", "sii1"}, {"𥘰", "sii5"}, {"𥾩", "sii5"}, {"𥿇", "sii1"}, {"𦌿", "sii1"}, {"𦓨", "sii5"}, {"𦮺", "sii1"}, {"𧀩", "sii5"}, {"𧕯", "sii1"}, {"𧪜", "sii5"}, {"𧰽", "sii3"}, {"𧱅", "sii3"}, {"𧳅", "sii5"}, {"𨽄", "sii5"}, {"𩆵", "sii1"}, {"𩌦", "sii3"}, {"𩎉", "sii3"}, {"𩛌", "sii5"}, {"𩢲", "sii5"}, {"𩰢", "sii3"}, {"𪆁", "sii1"}, {"𪊍", "sii5"}}
}

-- 輸入能否切成各音節的某種打法；能的話 pick 記下各音節用的那種打法的注音。
-- 音節後可以跟一個調號（tk＝調號字元的樣式：26 鍵是數字，九宮格是 a–i），要是本音節認的（alts[i].toks）。
-- 簡拼：一個音節可以只打頭一個字母（zh ch sh 可打兩個），同方案的 abbrev 規則；注音照出全音。
-- bad 記已知切不通的 (位置, 音節序)，免得長詞反覆回溯。
local function match(s, pos, alts, idx, pick, bad, abbr, tk)
  if idx > #alts then return pos > #s end
  local key = pos * 64 + idx
  if bad[key] then return false end
  local a = alts[idx]
  local function rest(np, k)
    local c = s:sub(np, np)
    local typed = false
    if c ~= "" and c:match(tk) then
      if not a.toks[c] then return false end
      np = np + 1
      typed = c
    end
    if match(s, np, alts, idx + 1, pick, bad, abbr, tk) then
      pick[idx] = a.shows[k]
      -- 打了調號的音節記下調號字元：九宮格的 preedit 要寫出來（2026-12-27 用戶：打的時候都顯示調號）
      pick.typed = pick.typed or {}
      pick.typed[idx] = typed
      return true
    end
    return false
  end
  for k, v in ipairs(a.keys) do
    if s:sub(pos, pos + #v - 1) == v and rest(pos + #v, k) then return true end
  end
  if abbr then
    for k, v in ipairs(a.keys) do
      local n = a.list[k]:match("^[zcs]h.") and 2 or 1
      for m = n, 1, -1 do
        if #v > m and s:sub(pos, pos + m - 1) == v:sub(1, m) and rest(pos + m, k) then return true end
      end
    end
  end
  bad[key] = true
  return false
end

local T9 = {}
for i = 1, 26 do T9[string.char(96 + i)] = state.T9:sub(i, i) end

local function init(env)
  state.load()
  local info = state.INFO[env.engine.schema.schema_id] or {}
  env.t9 = state.is_t9(info.k)
  env.tk = env.t9 and "[a-i]" or "%d"
end

-- 候選詞的各個字（UTF-8），字數和音節數對得上才拿來查七調的陰陽去
local function chars(text)
  local t = {}
  for _, c in utf8.codes(text) do t[#t + 1] = utf8.char(c) end
  return t
end

local function func(input, env)
  local o = state.get()
  local r = o.r == 1
  local text = env.engine.context.input
  local t9 = env.t9
  local zcs = not t9 and text:match("^([zcs])%d?$")
  zcs = zcs and ZCS[zcs]
  -- 靠簡拼才對得上的候選壓在同長度的全拼候選後面（只打 s 先出 sii 的字、mhe 先出 m he），最多壓 100 個
  local held = {}
  local function flush()
    for _, c in ipairs(held) do yield(c) end
    held = {}
  end
  local function handle(cand)
    local code = cand.comment
    if #held > 0 and cand._end < held[1]._end then flush() end
    if code == nil or not code:match("^[a-z]+[a-z0-9 ]*$") then
      yield(cand)
    else
      local seg = text:sub(cand.start + 1, cand._end):gsub("[' ]", "")
      -- 篩候選用不帶調的讀音，調號另按設定（八調號／順序號、六調／七調）比對、寫注音
      local alts, shown, tones = {}, {}, {}
      local syls = {}
      for syl in code:gmatch("%S+") do syls[#syls + 1] = syl end
      local hz = o.Y == 1 and chars(cand.text) or {}
      if #hz ~= #syls then hz = {} end
      for i, syl in ipairs(syls) do
        local bare, tone = syl:match("^([a-z]+)(%d*)$")
        local x, xau = transform(bare, o)
        local a = spellings(x, o, r, xau, t9)
        local toks, tshow = state.tones(tone, hz[i], o)
        if t9 then
          local m = {}
          for d in pairs(toks) do m[state.T9_TONE:sub(d + 1, d + 1)] = true end
          toks = m
          a.keys = {}
          for k, v in ipairs(a.list) do a.keys[k] = v:gsub("%l", T9) end
        else
          a.keys = a.list
        end
        a.toks = toks
        alts[i], tones[i] = a, tshow
      end
      local function note()
        local t = {}
        for i, v in ipairs(shown) do t[i] = v .. (tones[i] or "") end
        return table.concat(t, " ")
      end
      local hit = match(seg, 1, alts, 1, shown, {}, false, env.tk)
      if hit or match(seg, 1, alts, 1, shown, {}, true, env.tk) then
        -- 九宮格：上面的輸入碼（數字）換成候選的拼音（要設在原候選上，ShadowCandidate 的 preedit 取原候選的）
        if t9 then
          local p = {}
          for i, v in ipairs(shown) do
            local tc = shown.typed and shown.typed[i]
            p[i] = v .. (tc and (state.T9_TONE:find(tc, 1, true) - 1) or tones[i] or "")
          end
          cand.preedit = table.concat(p, " ")
        end
        local c = ShadowCandidate(cand, cand.type, cand.text, note())
        -- 多音節只打聲母（ss zz cc）：全是簡拼，照詞頻排，不讓 事事 做做 這類 zii 詞搶前（2026-12-28）
        if hit or (not t9 and #syls > 1 and not seg:find("[aeiou]")) then yield(c) else
          held[#held + 1] = c
          if #held >= 100 then flush() end
        end
      end
    end
  end
  if zcs then
    local seen = {}
    for _, it in ipairs(zcs) do
      seen[it[1]] = true
      handle(Candidate("zcs", 0, #text, it[1], it[2]))   -- 調號對不上的 handle 自己篩掉
    end
    for cand in input:iter() do
      if not seen[cand.text] then handle(cand) end
    end
  else
    for cand in input:iter() do handle(cand) end
  end
  flush()
end

return {init = init, func = func}
