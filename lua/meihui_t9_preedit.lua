-- 九宮格普通話候選（明月，注音是不帶調的拼音）：上面的輸入碼（數字）換成拼音，注音清空讓 meihui_putong_note 補客拼。
-- 客家話候選的注音帶調號，不動（meihui_accent_filter 自己換）。由 gen.py 生成。
local function func(input, env)
  for cand in input:iter() do
    local code = cand.comment
    if code and code:match("^[a-z][a-z ]*$") then
      -- 都改在原候選上：ShadowCandidate 的 preedit 取原候選的，注音給空字串也會退回原候選的
      cand.preedit = code
      cand.comment = ""
    end
    yield(cand)
  end
end

return func
