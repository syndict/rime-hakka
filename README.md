# 梅惠客家話 Rime 輸入方案

使用通用客拼（調號可打可不打），附安卓版“客文輸入法”（介紹與下載：https://www.syndict.com/shurufa ）。

- **進度**：已完成9200個常用方言詞粗審，4000個常用字音粗審，正在整理3000餘個有音無字正字表、多音字標註，自動標45萬通語詞，歡迎愛好者加入協作。
- **拼音**：可參考本倉庫的《通用客拼》`syndict-hakka-general-pinyin-2021.pdf` 及 https://syndict.com/bpmf 。
- **方言詞**：來自梅惠客家話詞表（Meizhou–Huizhou Hakka Wordlist），網站實時更新，歷史見 https://zenodo.org/records/24754884 。
- **方言**：詞表默認使用梅惠參考音，音系來自梅州市豐順縣北部、梅縣區南部，廣收梅州、河源、珠三角一帶詞彙（音系：https://syndict.com/bpmf?s=kejia ）。
- **授權**：代碼 MIT，詞表數據 CC BY-SA 4.0，分開聲明，見文末“授權”。

## 安裝

電腦版方案文件在倉庫根目錄：主方案 `meihui_hakka.schema.yaml` 和它用到的 `meihui_hakka_k`、`meihui_putong`、`meihui_mix` 三個方案，四個 `meihui_hakka*.dict.yaml`，`meihui_glide.txt`、`meihui_putong_note.txt` 和 `lua/`。普通話詞庫用 Rime 的朙月拼音（`luna_pinyin`）。

用 Rime 配方管理器（[rime-cli](https://github.com/lotem/rime-cli)）安裝：

```
rime install syndict/rime-hakka --deploy --frontend auto
```

`--frontend auto` 讓 rime-cli 自動找到本機裝的 Rime 輸入法（鼠鬚管、小狼毫、ibus-rime 等），把方案裝進它的用戶目錄並重新部署。不加的話只裝到 rime-cli 自己的工作區 `~/.rime/target`，輸入法裏看不到。也可以直接寫前端名，如 `--frontend squirrel`、`--frontend weasel`。

方案用到 Lua 插件，前端不能太舊：鼠鬚管要 1.0 以上（macOS 可用 `brew install --cask squirrel-app` 升級）。版本太舊時 Lua 加載不了，按鍵只出英文字母。

也可以手動把上面幾個文件和 `lua/` 文件夾複製到 Rime 用戶目錄，重新部署，再選“梅惠客家話”。

`gen.py` 的產物都寫到 `dist/`；本倉庫把電腦版用的文件放在根目錄，`dist/` 只留安卓版的設定。

- macOS：`~/Library/Rime/`
- Windows：`%APPDATA%\Rime\`
- Linux：`~/.config/ibus/rime/`（IBus；其他前端按其設置）

## 打法

- 通用客拼，不打聲調：“我”打 `ngai`，“水”打 `shui`。候選旁的注音帶八調號（`ngai2`；1 陰平 2 陽平 3 上 5 去 7 陰入 8 陽入）。
- 也可以在音節後打調號，只出那個調的字：`ngai2` 出“我”，`ngai3` 出“哪”；打不打、打幾個都行（`ngai2mhe`）。安卓版在設置 → 調號 打開，鍵盤多一排調號鍵。
  可選六調（去聲不分陰陽）或七調（陸河型，陰去、陽去分開；按漢字音典陸河、臺灣海陸腔逐字定，音典沒收的字兩個都認），調號寫成八調號（1 2 3 5 7 8，七調陽去 6）或順序號（六調 1–6、七調 1–7），候選注音跟着用同一套。
  電腦版直接用 `meihui_hakka_t6`（或 `_t7`）方案就能打數字調號；調號寫法改用戶目錄 `meihui_accent.txt` 的 `Y=`（1 七調）、`N=`（1 順序號）。
- 九宮格（安卓版設置 → 鍵盤）：2–9 打字母、1 分音節，上面顯示候選的拼音；也有帶調號鍵的版本。
- `r` `j` `q` `x` 也可以分別當 `ng` `zh` `ch` `sh` 打：“我”打 `rai`，“水”打 `xui`。按回車上屏的是打的字母本身，句中夾英文（如 right）直接打完按回車。
- 韻尾 `ng` 也可以打 `r`：“上”打 `xor`，“用”打 `iur`。
- 簡拼：每個音節只打頭一個字母（`zh` `ch` `sh` 也可打兩個）也出候選，如 `k` 出“看”；單打 `z` `c` `s` 仍先出 `zii` `cii` `sii` 的字。
- 腔調可按口音設定（泥來、年娘牛、字牆集、一姨影、詩四、香寫、老豪寶、煙冤圓、天見間、天鳥點、心金音、豬書鼠、戰善舌、子詞思、飛杯配、鬼雷水、頭狗猴、燒叫腰、瓜光官、冷釘聽、深身直、三生心，共 22 題），候選和注音跟着變；全部口音共用一份詞庫。安卓版在頂欄 ⚙ → 腔調設置。題目按漢字音典數據、薪典生產庫數據定，覆蓋梅州各縣（梅縣、興寧、五華、平遠、蕉嶺、大埔、豐順）、揭西、陸河、河源紫金、惠陽、深圳、東莞、廣州等地口音和部分方言島。
- 普客混打（安卓版設置 → 客家話鍵盤）：普通話拼音、客拼都能打，兩個詞庫的候選排在一起。
- 詞表更新：網站定期發佈新詞表，安卓版在設置 → 詞表更新 直接下載（只換詞庫，不用重裝 App；沒有新的顯示“暫無更新”）。
- 軟件更新：安卓版在設置 → 軟件更新 直接下載最新版 App 覆蓋安裝（詞庫、腔調、設置都保留；第一次要在系統裏允許“安裝未知應用”）。
- 有新詞表或新 App 時，頂欄 ⚙ 和設置頁對應按鈕上有紅點：輸入法最多每 6 小時到薪典網站看一次版本清單（只下載清單，不傳任何資料）。
- 詞頻採集（安卓版設置 → 詞頻採集，默認關閉）：勾選後，從候選選出的漢字詞每滿 100 個打亂順序傳到薪典網站，協助詞頻建設；只傳詞本身，密碼框、英文、數字、標點、剪貼板不收。
- 安卓版底排語言鍵：點一下 客 → 普 → 英，長按選輸入法。普通話用明月拼音詞庫，候選旁注客拼。普客混打本身能打普通話，語言鍵寫“混”，只在 混 → 英 之間切。

## 薪典極速客鍵

安卓版默認“普客分離”：26 鍵，客家話和普通話按語言鍵切換；q r j x 鍵面仍是原字母，上方淡紅小字 ch ng zh sh（見上“打法”；腔調裏沒有翹舌音、寫香不分、一姨影讀 r 時，對應的小字不標，照樣能打）。設置裏可換成“普客混打”（同一塊 26 鍵，不用切換）或薪典極速客鍵：

- sh s t l n ng m f v
- zh z k o i a u e
- ' ch c p d g b h ⌫
- ?123 客 ， 梅惠客家話 。 換行

- 重點九鍵 `n ng m`、`i a u`、`d g b` 加寬到 1.25 格；韻尾 -m -n -ng -b -d -g 用同名聲母鍵。
- 滑行（26 鍵、薪典極速客鍵都能用）：按住從聲母滑到韻尾，鬆手出一個音節；單字母音節（a、m 等）直接點，同一個鍵連按兩下的（zii、sii）要點按。網頁試打：https://www.syndict.com/shuru/shida.html 。
- 極速客鍵滑行：首尾鍵固定，中途路過的聲母刪掉；元音排裏，從上下排進來的第一個元音、左右折返處、停留處算數，順路經過的元音能拼就算上（fmngin＝fin、euai＝ei、ngiaueuai＝ngiei、guain＝guan、kia、koi；fuan 拼不成，fuain＝fun）。要跳過某個元音就從上排或下排繞開它（diu、gun：繞過 a；ki：跳過 o）。只滑兩個鍵也算音節（如 i 上滑到 n 出 in），鍵上小字的符號要長按。

## 詞庫

- 梅州詞 9,299 個（`meihui_hakka_meizhou.dict.yaml`）：薪典梅州詞表（`data/meihui_forms.tsv`、`data/meizhou_forms.tsv`），讀音用梅惠拼寫。常用度按釋義判斷（`data/site_word_level.tsv`、`data/meizhou_word_level.tsv`），和八股文次數取大，與自動注音詞同一尺度排先後。
- 惠陽詞 20,672 個（薪典惠陽詞表，讀音摺合成梅惠聲，如 手 siu→shiu、過 go→guo；無 mau 等沒有對應的保留惠陽讀法），另成 `meihui_hakka_huiyang.dict.yaml`，默認啓用；常用度見 `data/huiyang_word_level.tsv`，和網站詞同一尺度（4、5 級人工看過，其餘按釋義詞頻自動估）。
- 其餘詞形來自明月拼音（含八股文 essay.txt），按梅州詞表和梅惠字表自動注音，共 453,156 個詞，維持繁體。
- 多音字暫按詞表加權和釋義自動取音，**尚未完成人工審音**。

## 授權

本倉庫按內容分開授權：

| 內容 | 授權 |
|---|---|
| 代碼：`*.py`、`*.sh`、`*.html`、`rime-android/` 的腳本、方案配置（`*.schema.yaml`、`dist/*.custom.yaml`、`lua/`） | MIT（`LICENSE`） |
| 詞表數據：`data/meihui_forms.tsv`、`data/site_word_level.tsv`、`data/huiyang_forms.tsv`、`data/huiyang_word_level.tsv`、`data/meizhou_forms.tsv`、`data/meizhou_word_level.tsv`、`data/meihui_char_table.tsv`、`data/hao_chars.txt`、`data/yindian_alt.tsv`，以及 `meihui_hakka*.dict.yaml` 裏由它們產生的讀音；《通用客拼》PDF | CC BY-SA 4.0（`LICENSE-DATA`）。轉用請署名“薪典（syndict.com）及貢獻者”，改編須以相同授權發布 |
| 明月拼音詞形：`data/luna_pinyin*.dict.yaml`、`data/essay.txt`，以及 `meihui_hakka*.dict.yaml` 的詞形 | LGPL-3.0（`data/LICENSE-luna-pinyin.txt`），來源 rime/rime-luna-pinyin 2024.02.10 |
| 安卓鍵盤主題底本 `rime-android/theme/*.trime.yaml` | MIT（`rime-android/theme/LICENSE-gboard-theme.txt`） |
| `rime-android/theme/emoji-test-18.0.txt` | Unicode License v3 |
| `data/cedict/cedict.txt`（CC-CEDICT，MDBG 發布，只在生成詞庫時用來判斷普通話讀音） | CC BY-SA 4.0 |
| 安卓 APK（Trime 3.3.13 改版，不在本倉庫）和 `rime-android/engine/*.java` | GPL-3.0；對引擎的改動全在 `rime-android/patch_engine.sh` 和 `rime-android/engine/`，Trime 源碼見 https://github.com/osfans/trime/tree/v3.3.13 |

`meihui_hakka*.dict.yaml` 同時含明月詞形（LGPL-3.0）與本站讀音（CC BY-SA 4.0），轉用時兩者都要遵守。
