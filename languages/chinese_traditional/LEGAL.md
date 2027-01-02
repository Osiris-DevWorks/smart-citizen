# 智慧公民 — 法律與合規

本頁面在一處彙總了智慧公民所有的法律、許可及資料處理披露資訊。如果此處內容與可執行檔案旁附帶的 `LICENSE` 或 `NOTICE` 檔案有衝突，以那些檔案為準。

## 星際公民 / Cloud Imperium 致謝宣告

智慧公民是《星際公民》的**非官方社群工具**。它並非由 Cloud Imperium Games（CIG）或 Roberts Space Industries（RSI）開發、認可、贊助或以任何方式關聯。智慧公民遵循 CIG 針對粉絲製作內容和工具的“由社群製作”準則。

**Star Citizen®**、**Roberts Space Industries®** 和 **Cloud Imperium®** 是 Cloud Imperium Rights LLC 和 Cloud Imperium Rights Ltd. 的註冊商標。所有《星際公民》遊戲資料，包括 `Data.p4k` 的內容、飛船和元件模型、物品名稱、任務文字及背景設定，均為 Cloud Imperium Rights LLC 的智慧財產權。

除疊加層顯示的艦船圖片和廠商標誌（見*捆綁的第三方軟體*）外，智慧公民不會重新分發任何 CIG 或 RSI 的內容。該應用讀取的是**你本機上自己已授權的《星際公民》安裝檔案**，並將使用者自定義的字串寫回同一安裝目錄。任何 CIG 擁有的內容都不會透過智慧公民離開你的電腦。

## 智慧公民許可證

智慧公民是採用 **Apache 許可證 2.0 版** 授權的開源軟體。你可以在 [apache.org/licenses/LICENSE-2.0](https://www.apache.org/licenses/LICENSE-2.0) 獲取許可證副本。完整的許可證文字隨附於可執行檔案旁的 `LICENSE` 檔案中，原始碼可在 [GitHub 倉庫](https://github.com/Osiris-DevWorks/smart-citizen) 獲取。

除非適用法律要求或經書面同意，根據本許可證分發的軟體是按“**原樣**”提供的，不附帶任何明示或暗示的保證或條件。有關許可證下許可權和限制的具體規定，請參閱許可證原文。

## 捆綁的第三方軟體

智慧公民的安裝程式中捆綁了以下第三方軟體。每項的完整署名文字均位於可執行檔案旁的 `NOTICE` 檔案中。

- **unp4k / unforge** —— 捆綁於 `assets/unp4k/`，即 `unp4k.exe` 和 `unforge.exe`。Osiris DevWorks 提供自己的分支（[odw-fast-unp4k](https://github.com/Osiris-DevWorks/odw-fast-unp4k)），基於原始的 [dolkensp/unp4k](https://github.com/dolkensp/unp4k) 專案，帶有並行提取和效能改進。用於解包 `Data.p4k` 並將 DataForge 實體檔案轉換為 XML。採用 **MIT 許可證**。
- **PyQt6** —— 圖形介面框架，由 Riverbank Computing 提供。非商業分發採用 **GNU 通用公共許可證 v3（GPL-3.0）**；Riverbank 也提供商業許可。智慧公民是免費的開源社群工具，符合 GPL-3.0 條款。
- **lxml** —— XML 解析庫，由 lxml.de 提供。採用 **BSD-3-Clause 許可證**。
- **grpcio** —— gRPC 函式庫，由 gRPC Authors 提供。採用 **Apache 2.0 許可證**，僅在你開啟時用於遊戲本身的遙測資料流。
- **疊加層主題字型**：Audiowide、Cinzel、Exo 2、Jura、Krona One、Metal Mania、Michroma、Orbitron、Oswald、Rajdhani、Righteous、Russo One、Stardos Stencil 和 Teko，隨飛船製造商主題打包在 `assets/fonts/makers/`。每種字型均採用 **SIL Open Font License 1.1**，授權文字放在旁邊。這些主題顯示的製造商名稱和標誌是 Cloud Imperium Rights LLC 的 Star Citizen 商標，在此作為粉絲內容使用。
- **飛船製造商標誌**：疊加層和平板檢視顯示的標誌，隨附於 `assets/sco_logos/`。這些標誌是 Cloud Imperium Rights LLC 的 Star Citizen 商標，在此作為粉絲內容使用。
- **segno** —— QR 碼函式庫，由 Lars Heuer 提供。採用 **BSD 3-Clause 許可證**，僅用於繪製疊加層分頁中平板檢視的 QR 碼。
- **PyAV** 和 **FFmpeg**（含 x264）— 影片庫，由 PyAV 專案以及 FFmpeg 和 x264 開發者提供。PyAV 依據 **BSD 3-Clause 許可證** 使用，FFmpeg 和 x264 依據 **GNU 通用公共許可證 v2 或更高版本** 使用，僅用於寫入 Citizen Guard 的螢幕片段。
- **艦船俯視圖**：疊加層「艦船」分頁在護盾顯示中繪製的每艘艦船的俯視圖片，隨附於 `assets/ship_tops/`。艦船渲染圖由 [Starjump Fleetviewer](https://hangar.link/fleet/canvas) 惠允提供，經由 Osiris DevWorks 的 Battlestations。艦船本身是 Cloud Imperium Rights LLC 的《星際公民》內容，在此作為粉絲內容使用。
- **安全公民語音**：隨附於 `assets/sounds/safe_citizen/` 的語音警報，事先使用 hexgrad 的 Kokoro 語音合成模型（英式女聲、英式男聲和美式女聲，採用 **Apache License 2.0**）以及 Supertone 的 Supertonic 語音合成模型（美式男聲，採用 **OpenRAIL-M 授權**）產生。智慧公民只播放這些錄音，不捆綁任何一個模型。

由 PyInstaller 捆綁的 Python 標準庫及其他執行時依賴項各自擁有自己的許可證；請參閱 Python 軟體基金會許可證 [docs.python.org/3/license.html](https://docs.python.org/3/license.html)。

## 隱私與資料處理

智慧公民是一款**本地桌面應用程式**。它不會將你的編輯內容、`user.ini`、`base.ini`、自定義內容或電腦中的任何其他內容傳輸到 Osiris DevWorks 或任何第三方運營的伺服器。

### 保留在你電腦上的內容

一切內容。你的本地化編輯、備份、應用設定和 DataForge 快取均僅存放在你的本地磁碟上：

- **設定** —— 預設安裝方式下位於 Windows 登錄檔 `HKEY_CURRENT_USER\Software\Osiris DevWorks\Smart Citizen`；便攜版則位於可執行檔案旁的 `config.json`。
- **使用者編輯內容與備份** —— 預設位於 `文件\Smart Citizen\{頻道}\`（可在配置標籤頁中修改；便攜版則使用 `<可執行檔案目錄>\data\`）。
- **DataForge XML 快取** —— `%LOCALAPPDATA%\Smart Citizen\{頻道}\cache\dataforge\`。
- **崩潰轉儲與手動匯出的日誌** —— `文件\Smart Citizen\logs\`（或便攜版對應位置），僅在應用崩潰或你在日誌標籤頁點選“匯出”時才會寫入。
- **智慧同步（Smart Sync）** —— 僅在你開啟時。智慧公民會把你已擁有的藍圖、字串修改和設定寫入你在設定分頁中選擇的資料夾，並從中讀取你其他電腦的檔案。如果該資料夾是雲端資料夾（OneDrive、Dropbox、Google 雲端硬碟），檔案由該服務複製；智慧公民本身不傳送任何內容。

### 透過網路傳輸的內容

智慧公民僅在以下八種情況下發出出站網路請求：

- **更新檢查** —— 大約每 6 小時向 `api.github.com/repos/Osiris-DevWorks/smart-citizen/releases/latest` 傳送一次小型的未經身份驗證的請求，以比較已安裝版本與最新 GitHub 釋出版本。僅返回釋出後設資料（標籤名稱、釋出頁面地址）；不會傳送任何智慧公民的狀態資料。
- **語言下載** —— 當你切換到非英語語言時，智慧公民會從配置的地址下載該語言社群翻譯的 `global.ini`（預設來自 [Dymerz/StarCitizen-Localization](https://github.com/Dymerz/StarCitizen-Localization) GitHub 倉庫）。下載內容會在本地快取；你機器上的任何內容都不會被髮送出去。
- **使用者自定義的遠端來源** —— 如果你在配置標籤頁中配置了指向 `http(s)://` 地址的資料來源，智慧公民會在重新整理原始檔時獲取該地址。預設情況下，這僅適用於 `global` 來源的 GitHub-raw 地址形式；自 v1.0 起，標準配置改為從你本地的 Data.p4k 提取內容中讀取 `base.ini`。
- **SCO 物品搜尋商店清單** — 在開啟物品搜尋分區並執行覆蓋層時，Smart Citizen 會從 [UEX](https://uexcorp.space) 的 API（`api.uexcorp.uk`）下載商店和物品價格清單，最多每 12 小時一次。這只是兩個僅攜帶應用程式名稱和版本的簡單請求，不會傳送你電腦上的任何內容。清單會快取在本機。在覆蓋層分頁關閉物品搜尋即可停止。
- **SCO 商品分頁價格** — 在疊加層開啟商品區塊執行期間,Smart Citizen 會從 [UEX](https://uexcorp.space) API(`api.uexcorp.uk`)下載商品價格、交易終端和飛船貨艙大小,最多每小時一次,或在你按重新整理時下載。當你設定位置或依最近排序時,它也會向 UEX 請求交易終端兩兩之間的距離,每對一個小請求,並保存 30 天。請求只包含應用程式名稱、版本和終端編號;你的餘額、飛船和位置都留在你的電腦上。所有內容都快取在本機。在疊加層分頁關閉商品區塊即可停止。
- **SCO 行政機庫計時器** — 在疊加層開啟資訊區塊執行期間,Smart Citizen 會從 [exec.xyxyll.com](https://exec.xyxyll.com)(Xyxyll 的行政機庫計時器,MIT 授權)讀取機庫計時器的設定,最多每 6 小時一次。這是一個只攜帶應用程式名稱和版本的簡單請求;不會傳送你電腦上的任何內容。設定會快取在本機,上方的世界時鐘只使用你電腦的時鐘。在疊加層分頁關閉資訊區塊即可停止。
- **Battlestations 帳號連結** —— 僅當你在疊加層分頁點擊 **連結帳號** 時。瀏覽器會開啟 Battlestations（`battlestations.osiris-devworks.com`，由 Osiris DevWorks 製作），你在那裡用 Discord 登入並點擊「允許」；智慧公民從不接觸你的 Discord 登入資訊。之後它會儲存一個以你的 Windows 帳號加密的連結金鑰，該金鑰不會進入設定備份或 Smart Sync。連結期間，破碎解算會向 `api-battlestations.osiris-devworks.com` 請求你為目前採礦船儲存的配置，每次工作階段每艘船一次；請求只包含金鑰和飛船名稱。在疊加層分頁點擊 **取消連結**，或在網站的已連結應用程式中，即可刪除該金鑰。
- **艦船分頁配裝** —— 僅當疊加層執行且「艦船」分頁與遊戲遙測都已開啟時。每次工作階段中你第一次駕駛某艘艦船時，智慧公民會向 `api-battlestations.osiris-devworks.com` 詢問該艦船的配裝：已連結時為你儲存的配裝，否則為出廠配置。請求只包含艦船名稱，已連結時另含連結金鑰。關閉「艦船」分頁即可停止。

### 智慧公民疊加層

疊加層在你啟動它之前一直處於關閉狀態。執行時，它讀取的所有內容都留在你的電腦上：

- **螢幕** — 它擷取採礦掃描器讀數周圍的一小塊區域，用來讀取訊號數值。「設定掃描區域」視窗中的 **自動偵測** 會在整個螢幕上尋找數字。擷取畫面只在記憶體中讀取，不會儲存。
- **Game.log** — 它讀取 Star Citizen 的日誌，以找到你獲得的藍圖。
- **Windows** — 它詢問 Windows 哪個視窗在最前面以及滑鼠指標是否顯示，以便你瞄準時抽屜讓點擊穿透到遊戲。它還會詢問遊戲在哪個螢幕上。疊加層分頁開啟時也會詢問這一點，隨 Star Citizen 啟動的 **自動啟動** 也會詢問，以便知道遊戲何時啟動和關閉。
- **視窗模式** — 疊加層分頁讀取你遊戲設定檔中儲存的視窗模式，以便在遊戲未設定為無邊框（Borderless）時提醒你。
- **抽屜快速鍵** — 僅在你設定了快速鍵時。當 Star Citizen 在最前面時，它詢問 Windows 快速鍵的按鍵是否被按下，只有在按下時才詢問 Ctrl、Alt、Shift 和 Win 鍵。它不詢問任何其他按鍵，也從不接收你輸入的內容。

它從不讀取遊戲記憶體，也從不掛鉤或注入遊戲。除非你開啟 **啟用遊戲控制**（見下文），否則它不會向遊戲傳送任何內容。

疊加層標籤頁中的 **啟用遊戲遙測** 在你開啟之前一直關閉。開啟後，智慧公民會在每個已安裝頻道的 Star Citizen `user.cfg` 中加入三行（關閉則將其移除），並在疊加層執行時讀取遊戲本身在本機提供的遙測資料流（127.0.0.1，連接埠 2942），用來填寫抽屜中的艦船、玩家和資訊分頁，以及平板檢視的分頁。單就這個開關而言，它只讀取該資料流，從不向遊戲傳送任何指令。除了 **平板檢視** 在你自己的網路上顯示的內容之外，讀取的任何內容都不會離開你的電腦。 在星際公民 5.0 中，它每次連線時還會從你的遊戲設定檔讀取資料流的通關密語，並且只傳送給這台電腦上的遊戲。你在疊加層標籤頁貼上的通關密語保存在這台電腦上智慧公民的設定中，從不匯出或同步。

**安全公民（Safe Citizen）** 只在你點按平板上的按鈕時才會請求遊戲執行操作：「退出量子」向遊戲的遙測資料流請求遊戲自身的 `v_toggle_qdrive_engagement` 操作，「關閉電源」請求 `v_power_set_off`，每點按一次只請求一次。它絕不會因為遙測或螢幕顯示的內容而傳送任何東西，也不傳送按鍵或其他輸入。安全公民開啟時，即使疊加層已停止，它也會讀取遙測資料流（在「啟用遊戲遙測」開啟時）。為了顯示你自己的按鍵，它會讀取儲存在你遊戲設定檔中的按鍵綁定（`actionmaps.xml`）。為了發現攔截，飛行時它大約每秒擷取一次你在螢幕上設定的框，並在你的電腦上用 Windows 內建的文字辨識讀取。擷取的畫面不會保存，也不會傳送到任何地方。

**Citizen Guard** 在你開啟之前是關閉的。開啟期間，它每隔幾秒詢問 Windows 哪些程式連線到遊戲的遙測埠（127.0.0.1:2942），以及每個程式的檔案和簽名者，並讀取 `user.cfg` 和你的遊戲配置檔案以獲取遙測設定。開啟按鍵檢查時，它只詢問 Windows 你繫結到斷電、彈射和自毀的鍵和搖桿按鈕是否按下，不詢問其他任何鍵。開啟儲存片段時，它在記憶體中保留遊戲畫面的最後幾秒。事件、片段和你信任的程式都留在這臺電腦上，位於 `Documents\Smart Citizen\incidents` 和 Smart Citizen 的設定中；不會向任何地方傳送任何內容，附加什麼到 CIG 客服工單由你決定。只有在你按下「修復」或「關閉」時它才會更改 `user.cfg`，只有在你按下「關閉程式」時它才會關閉程式。

疊加層標籤頁中的 **啟用遊戲控制** 在你開啟之前一直關閉，而且還需要在遊戲本身的選項中開啟 **Game Telemetry Actions**。開啟後，你可以從疊加層使用艦船、採礦、打撈和第一人稱控制，例如起落架、艙門、電源、飛行輔助、開火設定、著陸請求、對接和啟動量子航行。智慧公民只在你使用某項控制時才傳送它，從不自行傳送，並且只透過遊戲在這台電腦上提供的資料流傳送。它不傳送按鍵或滑鼠輸入，也不能開火、彈射或自毀。

疊加層分頁中的 **平板檢視** 在你開啟前保持關閉。開啟且疊加層執行時，Smart Citizen 會從這台電腦（連接埠 8765，或下一個空閒連接埠）以網頁形式向你本地網路中的平板、手機和其他電腦提供抽屜的分頁。此網路上的任何人都可以開啟該頁面，看到抽屜顯示的內容（開啟遊戲遙測時也包括你的錢包和位置），並像在抽屜中一樣使用。沒有任何內容傳送到網際網路。除非你也開啟 **在平板檢視中啟用遊戲控制**（在你開啟前保持關閉），否則頁面無法使用遊戲控制。開啟後，該網路上的任何人都可以使用它們。

### 智慧公民**不會**做的事

- 不進行任何形式的遙測、分析或使用情況報告。
- 不收集、儲存或傳輸任何個人身份資訊。
- 不進行後臺資料上傳。
- 不向遠端伺服器自動上報崩潰——崩潰轉儲**僅在本地**寫入 `文件\Smart Citizen\logs\`。如果你想為 Bug 報告分享一份，需要你自己手動複製貼上該檔案。
- 沒有賬號、沒有登入、沒有遠端身份。

如果你發現有與上述內容不符的行為，請在 [github.com/Osiris-DevWorks/smart-citizen/issues](https://github.com/Osiris-DevWorks/smart-citizen/issues) 提交 Bug 報告。

## AI 使用宣告

智慧公民的部分原始碼是在 Anthropic 的 AI 程式設計助手 **Claude** 的協助下編寫的。生成的程式碼在合併前**由人類維護者審閱並批准**——AI 不會直接提交程式碼，其待遇與任何其他程式碼貢獻相同：經過閱讀、測試後再基於其本身價值決定是否採納。

具體而言：

- AI 協助加速了生成器、分類器、重構和測試的開發；由 AI 協助編寫的提交在提交資訊中帶有 `Co-Authored-By: Claude` 尾註，因此歷史記錄可供審計。
- 所有《星際公民》遊戲資料解析邏輯、任務分類和字串處理規則均由人類維護者設計，並針對真實的 DataForge 快取樣本進行驗證。
- 智慧公民的部分介面和文件翻譯是 AI 生成的佔位翻譯，直到有人類翻譯到來為止。這些內容會按語言、按字串在 `languages/TRANSLATIONS.md` 中進行追蹤，並在人類翻譯完成後被替換。現有的人類翻譯永遠不會被 AI 修改。
- **應用程式本身不包含任何 AI 或機器學習功能。** 智慧公民不捆綁任何模型，執行時不呼叫任何 AI 服務，也不會將你的編輯內容或《星際公民》遊戲資料傳輸給任何 AI 提供商。
- 安全公民的語音台詞是在發布前用語音合成模型產生的（見上方致謝）。應用程式只播放這些錄音，不執行任何模型。

## 報告法律相關問題

如果你認為智慧公民侵犯了你持有的版權、商標或其他權利——或者你對該應用如何處理你的資料有疑問——請提交 issue，或透過 [Osiris DevWorks Discord](https://discord.gg/BNzRegKZ7k) 聯絡維護者。
