# 梅惠客拼：Trime 整合安裝版

1. 安裝 `meihui_hakka_trime.apk`。若手機已有其他簽名的 Trime，先備份其用戶數據再卸載舊版。
2. 打開 App，第一步選數據存放方式：選“App 專用存儲”（Use app-specific storage）最省事，不用另外授權。不選這一步，Rime 引擎不會啟動，鍵盤只會一片空白。
3. 按提示到 Android 系統的“鍵盤／輸入法”設置裏啟用 Trime，並切換成當前輸入法。
4. 首次啟用會自動複製內置數據並部署，稍候（模擬器上約半分鐘）即可輸入。默認方案已是“梅惠客家話”，不用導入配置、選方案或手動重新部署。

分詞、候選、詞頻與剩碼續選全部由 librime 處理。`meihui_hakka_trime_config.zip` 僅供已安裝其他 Trime 版本的人手動應用，整合 APK 的用戶不需要它。

`meihui_hakka.table.txt` 是電腦版 Rime 編譯驗證產物，不需要複製到手機。APK 已完成簽名與首次部署數據驗證；已在 Android 模擬器試過安裝、打字、長按與滑動，尚未在真手機測試。

主題與配色：`theme/build_theme.py` 生成，默認淡化薪典黑白灰（`SYNDICT` 表）。模擬器測試時無窗口模式要用 `-gpu host`，用 `swiftshader_indirect` 截圖會一片白。

引擎補丁：`patch_engine.sh`（apktool 解包→改→重打，可重複跑），之後跑 `repack.sh`。改了三處：長按彈出面板每排 5 個改 8 個；系統“選擇輸入法”框主標題“客文輸入法”、副標題“Rime引擎”（要改 `res/xml-v30/method.xml`，Android 11 起讀這份）；emoji 面板格寬改成最小 `single_width`、按內容加寬（顏文字）。頂欄、符號頁、emoji 頁在 `theme/gboard_parts.py`。反編譯看到的 `LANGUAGE_SWITCH` 條件是反的：實測不寫 `select` 才彈選擇框，`.last` 切回上一個。

### 包名

patch_engine.sh 把應用 ID 從 `com.osfans.trime` 換成 `com.syndict.kewen`，和手機上任何版本的同文（Trime）並存，不會再報“簽名不一致／應用未安裝”。
類名沒動（輸入法服務仍是 `com.osfans.trime.ime.core.TrimeInputMethodService`），數據目錄變成 `Android/data/com.syndict.kewen/files/rime`。
裝過舊包名（com.osfans.trime）本站版本的人要當新應用裝，舊的手動卸載。

### 三種輸入與設置頁

- 方案：`meihui_hakka`（客家話 26 鍵：r→ng，j q x→zh ch sh）、`meihui_hakka_k`（同一詞庫，只換成自定義鍵盤）、`meihui_putong`（明月拼音，候選旁注客拼）；英文是 Trime 鍵盤 `meihui_en`（ascii_mode）。
- 底排語言鍵客→普→英→客：鍵送快捷鍵給 `meihui_accent_processor.lua`，由它 `apply_schema` 切方案（排在 ascii_composer 前，英文狀態也收得到），再補一個 `Keyboard_default` 讓 Trime 換回該方案的鍵盤。
- 頂欄 ⚙／長按空格 → 設置頁 `meihui_settings`：腔調設置、客家話鍵盤（存設置項 k）、App 設置。一姨影讀 r 改存設置項 r，舊方案 `meihui_hakka_r` 撤了。
- Trime 怪癖：西文（ascii）鍵盤、沒寫 `ascii_mode: 0` 的鍵盤，鍵面顯示**動作**的 label 而不是鍵自己的 label，所以語言鍵、空格各用自己的動作（`Lang_*`、`Space_*`）。
- 頂欄天氣（engine/Weather.java）：設置頁“天氣”勾了，頂欄“拼”那格天氣、溫度、溼度每 4 秒輪流（如“陰”→“8°C”→“87%”），點它開天氣對話框（內有“拼音方案”）。手機大致位置（網絡→fused→GPS，取到小數一位），直接查 Open-Meteo（開源、免金鑰、CC BY 4.0），30 分鐘一次，數據超 3 小時換回“拼”。模擬器沒有網絡定位，要 `adb emu geo fix 經 緯`。
- 功能鍵（?123、回車、返回）圓角同其他鍵（底本 round3 由 50 改 8，build_theme.py）。
- 回車、Shift、退格用主題圖標字體（Community Material Design Icons 7.0.96，`ic@名稱`＝`cmd_名稱`）。
