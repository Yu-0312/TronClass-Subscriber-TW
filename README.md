# 課讀 · TronClass Subscriber TW

選校登入、勾選課程和複習時間，課讀就會在電腦上把可下載的講義、授權字幕和影音整理成附來源的重點與自測題。**本機整理不用選模型、申請 API 金鑰、註冊 GitHub 或安裝 Python。**

## 下載 v1.0.0 多平台公開測試版

| 你的電腦 | 直接下載 | 完整解壓縮後 |
| --- | --- | --- |
| Apple 晶片 Mac · macOS 14 以上 | [下載 Mac 版](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/download/v1.0.0/Kedu-v1.0-Mac.zip) | 把「課讀.app」移到「應用程式」再開啟。 |
| Windows 10／11 x64 | [下載 Windows 版](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/download/v1.0.0/Kedu-v1.0-Windows.zip) | 保留整個 Kedu 資料夾，雙擊 `Kedu.exe`。[Windows 說明](windows/README.md) |

[發布說明](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/tag/v1.0.0) · [SHA-256 校驗值](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/download/v1.0.0/SHA256SUMS.txt) · [圖解教學](USAGE.md) · [從舊版升級](#從舊版升級) · [手機試讀](https://yu-0312.github.io/TronClass-Subscriber-TW/index.html#demo)

先安裝 [Google Chrome](https://www.google.com/chrome/)，建議預留 12 GiB 的磁碟空間。選擇上方對應的 ZIP 即可，不必登入 GitHub 或下載 Source code。

> **第一次開啟前**　請核對 ZIP 的 [SHA-256 校驗值](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/download/v1.0.0/SHA256SUMS.txt)。Mac 版採用臨時簽章，尚未經 Apple 公證，Gatekeeper 可能阻擋開啟。請參閱 [Apple 安全開啟說明](https://support.apple.com/zh-tw/102445)。Windows 版尚未簽章，可能出現 SmartScreen 警告。請保留系統防護，來源或校驗值有疑問時請勿執行。

## 我的學校怎麼選？

| 學校 | 在「學校與教學平台」選擇 | 校方課程入口 |
| --- | --- | --- |
| 國立臺灣大學 | NTU COOL · Canvas | [cool.ntu.edu.tw](https://cool.ntu.edu.tw/courses) |
| 國立清華大學 | eLearn · Moodle | [elearn.nthu.edu.tw](https://elearn.nthu.edu.tw/my/courses.php) |
| 國立清華大學 | eeclass | [eeclass.nthu.edu.tw](https://eeclass.nthu.edu.tw/dashboard) |
| 國立陽明交通大學 | E3 · Moodle | [e3p.nycu.edu.tw](https://e3p.nycu.edu.tw/my/courses.php) |
| 國立成功大學 | Moodle | [moodle.ncku.edu.tw](https://moodle.ncku.edu.tw/my/) |
| 國立政治大學 | Moodle | [moodle45.nccu.edu.tw](https://moodle45.nccu.edu.tw/my/courses.php) |
| 輔仁大學 | TronClass | [elearn2.fju.edu.tw](https://elearn2.fju.edu.tw/user/courses#/?pageIndex=1) |
| 國立中山大學 | TronClass | [elearn.nsysu.edu.tw](https://elearn.nsysu.edu.tw/user/courses#/?pageIndex=1) |

**清大同學**請先看老師提供的課程網址，依網域選 eLearn 或 eeclass。兩邊的課程清單分開顯示。

**其他使用 TronClass 的學校**可選「其他學校 · TronClass」，貼上「我的課程」網址，例如 `https://learn.example.edu.tw/user/courses`。請換成校方實際網址，使用 HTTPS，勿貼上含驗證碼的轉址。其他 Moodle、Canvas 或 eeclass 站台目前無法自訂。

> **測試範圍**　已在未登入的 Chrome 檢查臺、清、交、成、政五校共六個公開入口。登入後的選課、下載和筆記流程使用模擬課程與合成教材測試，尚未以五校正式學生帳號驗收。實際可讀內容會受校方驗證、修課權限和課程版型影響。

## 第一次使用

### 1. 選學校並登入

1. 打開課讀，在「學校與教學平台」選學校，核對下方的校方網址。
2. 按登入按鈕，例如 **登入 NTU COOL · Canvas**。在課讀開啟的 Google Chrome 視窗完成校方驗證。帳密和驗證碼只填在校方登入頁。
3. 等課讀列出「訂閱課程」，再確認看得到你這學期的課。

![課讀首頁選擇國立臺灣大學，顯示 NTU COOL 校方網址與登入按鈕](docs/guide/school-1160.png)

### 2. 選課與設定時間

首次使用 Moodle、Canvas 或 eeclass 時，請自行勾選想整理的課程。TronClass 首次會預選清單中的課程，可以先按「取消全選」。

建議先試一門有 PDF 或 PPTX 的課。在「訂閱課程」搜尋課名或課程編號，例如「普通心理學」，勾選後確認上方顯示「已選 1 門」。

在「複習時間」開啟「自動同步」，選「每週」，勾選「一、三、五」，將「開始整理」設為 **19:30**。也可以沿用預設的每天 20:00，或關閉自動同步，只在需要時手動更新。

<details>
<summary>查看選課和每週排程的示範畫面</summary>

![模擬課程清單，勾選普通心理學，每週一、三、五晚上 7 點半整理](docs/guide/school-courses.png)

</details>

### 3. 開始整理

確認有權保存和整理教材，再按 **同意並開始整理**。第一輪會立即開始。讀取課程和下載附件可能留下校方存取紀錄。

首次需要整理教材時，課讀會自動準備約 2.53 GB 的本機 AI。請保持連網。模型暫時無法使用時會先摘錄原文。筆記預設保存在這台電腦，寄信功能需另行設定。

本機排程需要電腦開機、登入系統且連網。校方驗證過期時，請重新登入。

### 4. 打開筆記

首頁出現「每週一、三、五 19:30 自動同步」後，可以看上次同步結果。想在考前提早整理，按 **立即同步** 就好。

- **複習筆記**　先讀重點和例子，再做自測。遇到不確定的地方，從來源回查投影片頁碼或逐字稿時間。
- **教材與逐字稿**　回看可用的講義和老師的口述內容。只有 PPT 時也能整理，沒有音訊就不會產生逐字稿。
- **待核對**　檢查還缺哪些來源。若平台只允許線上播放，或附件來自無法核對的網域，課讀可能無法自動處理。

![每週一、三、五 19:30 自動同步，示範課程已產生兩份筆記](docs/guide/weekly.png)

[產品首頁](https://yu-0312.github.io/TronClass-Subscriber-TW/kedu.html) · [線上筆記庫](https://yu-0312.github.io/TronClass-Subscriber-TW/) · [隱私權政策](https://yu-0312.github.io/TronClass-Subscriber-TW/privacy.html) · [v0.9.2](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/tag/v0.9.2) · [v0.9.0](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/tag/v0.9.0) · [v0.8.0](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/tag/v0.8.0)

## 用手機接著讀

1. 在電腦版「進階設定 → GitHub 雲端」按「匯出本機筆記庫」，再按「顯示本機金鑰」。匯出本機筆記免用 GitHub 帳號。
2. 把匯出的 `library.kedu` 傳到自己的手機，另用安全方式取得金鑰。在[線上筆記庫](https://yu-0312.github.io/TronClass-Subscriber-TW/)選取檔案並貼上對應金鑰。匯出檔是當下的副本，更新後請重新匯出。
3. 手機點「目錄」切換課程或搜尋，電腦可以按 `/` 聚焦搜尋。選「大字」可放大內文。閱讀後請鎖定，閒置 15 分鐘會自動鎖定。

## 切換學校與登入排錯

- **切換學校**　先儲存變更，再按「切換學校」。若已開啟自動同步，先按「停止原排程」。選擇新平台，按「切換並登入」。各站台的登入狀態、選課和筆記分開保存，一次只有一個站台能啟用本機排程。切回原站台時，請再確認是否要開啟排程。
- **登入後沒看到課程**　請在課讀開啟的 Chrome 完成校方驗證，確認「我的課程」或「所有課程」看得到這學期的課。清大請核對平台，自訂 TronClass 請檢查網域。若已登入，按「更新清單」。仍有問題時，可回報學校、平台、作業系統與卡住的步驟，請勿提供帳密、學號或私人課程連結。
- **附件沒有自動下載**　請先確認課程頁是否提供可保存的附件。若檔案在未確認的網域，課讀會略過該來源。

## 從舊版升級

更新程式後請確認原有課程、時間與本機筆記。原本已開啟自動同步的人，請在首頁按「更新本機排程」以改用新版程式。若調整了課程或時間，請按「儲存設定」。原本使用手動同步的人可以直接按「立即同步」。

## 什麼會被整理？

**Moodle、Canvas 和 eeclass** 會檢查課程頁上可見且允許下載的附件。只限預覽、巢狀資料夾裡的檔案、校外連結或限線上播放的影片，可能無法自動取得。新平台不會自動下載外部 YouTube 影片。沒有音訊或字幕時，仍可整理講義。

| 教材 | 處理方式 |
|---|---|
| 老師提供的可下載講義 | 文字型 PDF、PPTX 和可解析的舊式 PPT。Mac 另有 Vision OCR。沒有聲音不生成口述內容。 |
| 授權字幕和影音 | 可用字幕直接整理。授權且能直接取得的影音由本機 Whisper Base 轉錄。Mac 使用 MLX，Windows 使用 CPU。 |
| 藏在 TronClass 活動中的影片 | 需勾選「自動開啟隱藏連結」。只嘗試新增的授課活動，可能留下瀏覽或完成紀錄。首次不逐一打開歷史活動。 |
| 受限、失效或只有同名候選 | 保留待核對，不猜測影片 ID，不繞過登入或下載限制。 |

## AI 整理、Email 與列印

需要自訂整理方式、設定寄信或測試環境時，請按首頁的「進階設定」。舊版的「AI 筆記與推送」功能都在這裡。

複習筆記會先列出可辨識的作業、考試與繳交提醒，再依課程排列重點、課堂實例和自我檢查題。可搜尋、列印或隱藏答案。AI、語音辨識與 OCR 都可能出錯，重要日期請以校方公告為準。升級本身不會重寫或重寄舊筆記。

- **一鍵測試** 可檢查登入、磁碟、排程、Whisper、本機 AI 和寄信設定。使用測試音訊與範例文字。只有勾選並確認寄測試信才會寄出。
- **本機摘錄** 不需額外服務，依來源原文擷取重點。
- **本機 AI** 新安裝按「同意並開始整理」後，有需要整理的教材時，課讀才會從 Hugging Face 和 GitHub 下載約 2.53 GB 的 Qwen3 4B 模型與 llama.cpp，驗證檔案完整性後才啟用。請至少預留 3 GB 的模型安裝空間。下載完成後可離線推論，取得校內新教材仍需網路。Whisper 已隨附，任何一種整理方式都能使用。
- **其他本機選項** 包括 macOS 26 已啟用的 Apple Intelligence、已安裝模型的 Ollama、在本機 18081 連接埠執行的 llama.cpp。舊版 Mac 的 Qwen2.5 3B 仍可使用，安裝新版後優先使用 Qwen3。
- **線上 AI** 填入自己的 Gemini 或 DeepSeek API 金鑰，兩者都有時依序嘗試。這會將已選教材文字傳給供應商，可能產生費用。請先確認有權傳送。
- **Google 寄信** 目前限已配置私人桌面用戶端的測試環境。一般下載版會顯示尚未開放。綁定時只要求確認信箱與代寄郵件，摘要與登入提醒都由授權帳戶寄給本人。連結後另勾選所需通知並儲存，首次推送可能包含已選課程的舊筆記。測試授權可能在七天後失效，請重新連結。此功能只在本機執行，不會把 Google 授權交給 GitHub Actions。詳見[隱私權政策](https://yu-0312.github.io/TronClass-Subscriber-TW/privacy.html)。
- **SMTP 寄信** 可自行設定寄件人、收件人、主機與應用程式密碼。Gmail 通常使用 smtp.gmail.com 與 SSL 465 或 STARTTLS 587。可先按「建立預覽，不寄信」。請勿使用學校密碼。
- **登入失效提醒** 和摘要推送可以分開使用。設定寄信方式，勾選「教學平台登入失效時寄信提醒我」並儲存。可先按「預覽登入提醒」。本機同步確認登入失效後，成功寄出一次就停止重複通知，直到下次登入恢復。網路中斷或頁面尚未載入不會觸發提醒。收到提醒時，請在課讀重新登入教學平台，於校方頁面完成驗證，再按「立即同步」。電腦關機或本機沒有執行同步時無法偵測失效。此提醒不會把校方登入狀態交給 GitHub。
- 若要替舊版設定啟用自動整理，勾選「每次本機同步後整理複習筆記」並儲存進階設定。第一次會處理已選課程的既有內容。寄信會彙整新筆記與更新，重複同步不重寄相同版本。若寄送中途斷線，請先確認信箱再重試。
- 按「開啟筆記與列印 PDF」可搜尋、看自測題、展開來源或用瀏覽器另存 PDF。AI 可能誤讀授課內容，作業與考試提示應回到課程公告核對。

## [線上筆記庫](https://yu-0312.github.io/TronClass-Subscriber-TW/)

從「進階設定 → GitHub 雲端」選擇以下來源。閱讀器是公開的靜態網站，解密在瀏覽器執行。支援搜尋、原文對照、逐字稿、自測與列印。

- **本機**　先整理複習筆記，按「匯出本機筆記庫」和「顯示本機金鑰」。檔案包含本機全部已整理的筆記，請勿公開分享。
- **校園任務**　以「下載校園筆記庫」取回檔案，按「顯示校園金鑰」。
- **定時同步**　按「下載雲端筆記庫」與「顯示雲端金鑰」。舊版建立的私人工作需重新部署一次才會產生閱讀器檔案。

在閱讀器選取 `library.kedu`，貼上該來源的閱讀金鑰。可先載入網頁再離線開啟檔案，不需要 GitHub 權杖。也可選「GitHub 讀取」，指定自己的私人倉庫，使用只限該倉庫、僅可讀取 Contents 的短效 fine-grained token。請勿在網頁輸入部署權杖或學校帳密。閱讀器只從 GitHub 讀取加密檔，不把閱讀金鑰傳到伺服器。請先核對網址及程式來源，勿在共用裝置或不信任的網站解密。使用後鎖定並清除剪貼簿。

## 關機後也能更新哪些內容？

### 只在 GitHub Actions 失敗時收信

在「進階設定」的「Email 推送」或「GitHub 雲端」按「設定 GitHub 失敗通知」，或直接開啟 [GitHub 通知設定](https://github.com/settings/notifications)。在 **System → Actions** 選 **Email** 和 **Only notify for failed workflows**，按 **Save**。確認已關注自己的課讀私人倉庫。這是 GitHub 帳戶層級偏好，也會影響其他專案。[GitHub 官方說明](https://docs.github.com/en/subscriptions-and-notifications/how-tos/managing-github-actions-notifications)

GitHub 依帳戶通知設定與觸發身分寄出執行狀態。點進失敗的執行紀錄可看修復提示。此方式不需 Gmail 授權、應用程式密碼或額外主機，通知沒有課堂摘要。本機校方登入失效、電腦關機、尚未送出的工作及完全沒有啟動的排程，都不會觸發這項雲端提醒。已有的私人倉庫下次從新版重新部署後才會取得新版提示。

### 從 TronClass 交給 GitHub Actions

單次交付章節僅限 TronClass。Moodle、Canvas 和 eeclass 的校內課程需由已登入的電腦同步。

[公開的登入檢查](.github/workflows/login-check.yml) 只檢查固定示範站台的登入畫面，不會提交表單，也無法判斷你的學校是否支援自動登入。課讀不會把本機登入狀態移到雲端，也不會代解驗證碼。

1. 在已登入的電腦勾選一門課並儲存。到「進階設定 → GitHub 雲端 → 單次處理 TronClass 章節」，填課次編號（例如 7-1）。使用已登入的 GitHub CLI 或一次性輸入部署權杖。
2. 確認有權保存該影音、使用講義並交給 GitHub 處理後，勾選本次同意並按「從已登入的 Mac 或 Windows 交給 Actions」。開啟活動可能留下瀏覽或完成紀錄。本機會從當次清單核對影片與同章講義，取得可直接保存的公開音訊，將指定教材加密送至新建或既有的獨立私人倉庫。每個校園倉庫只綁定一個學校網域和一門課。加密封包上限 24 MiB，適合短片，長片請用本機同步。
3. **送出成功後才可關機**。工作機能解密該次教材，使用 CPU Whisper、PDF 文字辨識與原文摘錄製作筆記。這條路徑不使用線上生成式 AI 或寄信。可按「查詢校園任務」查看結果，再開啟線上筆記庫。它不會主動發現下一支登入限定的影片。
4. 收件驗證成功後會移除暫存分支。GitHub 仍可能留存加密物件，失敗時也可能保留暫存分支。任務完成後可按「移除校園倉庫設定密鑰」，保留本機閱讀金鑰和私有加密筆記。請勿公開倉庫或加入不明工作流程。

### 不需學校登入的教材排程

GitHub Actions 是選用功能，只能在你的私有倉庫處理你有權交給雲端的教材。**GitHub Actions 無法沿用你電腦上的校方登入狀態，也無法代你開啟需要登入的校內活動。** 本機與雲端不會互相匯出校方帳密、Cookie 或全部筆記。

1. 在「進階設定 → GitHub 雲端」貼上已授權的 HTTPS 直連，或定期更新的 RSS、Atom、JSON URL 清單，每行一個。清單中的檔案必須是同一主機的絕對網址。不能有查詢參數、重新導向或登入要求。若只提供固定連結，更新範圍限於該檔案。
2. 雲端請選摘錄或線上 AI，在主畫面儲存星期與時間（雲端以台灣時間解讀）。儲存進階設定後，使用登入的 GitHub CLI 或短效個人授權碼。建立倉庫和更新工作流程需 repo、workflow 權限。授權碼僅供本次操作，權限廣，建議使用後撤銷。
3. 可以先按「單次示範」用內建合成字幕試跑。正式使用按「部署定時同步」。課讀會建立或更新私人倉庫，寫入工作流程與加密的 Actions Secrets，並要求執行一次。Actions 排程可能延遲或消耗付費額度，請先檢查帳號計費設定。
4. 按「查詢狀態」，完成後「下載並解密 → 雲端筆記」。更改來源或時間後重新部署。雲端使用單獨的推送紀錄，若本機與雲端使用相同教材，兩者可能各寄一次。

**資料保護**　本機進階設定以系統鑰匙圈或認證管理員中的金鑰加密。雲端筆記的密文放在私有倉庫的 kedu-data 分支，解密金鑰存於本機加密設定與 Actions Secrets。執行期間工作機可以讀取所需的資料和秘密。不要公開該倉庫、授予不信任的人寫入權或加入不明工作流程。若不再使用，按「停用雲端」停止排程並移除設定密鑰。已啟動的工作和私人倉庫歷史需另外管理。

## 停止排程或移除課讀

在控制台停止本機自動同步，必要時另行停用雲端。如已連結 Google，先按「解除 Google 授權」。備份所需筆記後再移除程式。登出會保留本機筆記及進階設定。Mac 資料在 `~/Library/Application Support/課讀`，Windows 在 `%LOCALAPPDATA%\Kedu`。請勿分享整個資料夾。

## 開發與驗證

- Python 3.12。於已安裝平台所需套件與 Playwright Chromium 的 Mac 執行 `python -B -m unittest discover -v` 和 `python -B test_panel.py`。離線測試使用合成課程與暫存資料夾。可用 `python -B -m unittest -v test_school_ui test_lms_portal test_lms_flow` 單獨驗證新平台。
- Apple 晶片 Mac 使用 uv、支援 macOS 26 SDK 的 Swift 工具鏈與 Python 3.12 執行 `python3 mac_build.py`。首次準備需網路取得執行環境和已釘選的模型。建置產物在 dist。Apple 模型只在符合系統條件時執行。
- [Windows 打包與驗收](.github/workflows/windows.yml) 使用 GitHub Windows runner。[跨平台整合驗證](.github/workflows/checks.yml) 不含真實學校帳號或教材。[私有同步範本](.github/workflows/sync.yml) 在公開倉庫不會執行校務工作。

課讀是獨立開發的學習工具，與各教學平台及學校均無隸屬關係。限有權處理的教材供個人學習。請遵守校規、平台條款及教師授權。回報問題前請遮蔽帳號、課名、課程網址、逐字稿和各種授權資訊。[第三方元件說明](NOTICE.md)
