# 課讀 · TronClass Subscriber TW

為輔大學生設計的本機複習工具。從課程裡可使用的講義、字幕和影音建立筆記，依頁碼或時間碼回看出處。使用桌面版不需要 GitHub 帳號，也不用安裝 Python。

**[線上筆記庫](https://yu-0312.github.io/TronClass-Subscriber-TW/)　·　[下載 macOS 版](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/download/v0.8.0/Kedu-v0.8-Mac.zip)　·　[下載 Windows 版](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/download/v0.8.0/Kedu-v0.8-Windows.zip)　·　[v0.8.0 預覽版與檔案校驗值](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/tag/v0.8.0)**

[產品首頁](https://yu-0312.github.io/TronClass-Subscriber-TW/kedu.html) · [隱私權政策](https://yu-0312.github.io/TronClass-Subscriber-TW/privacy.html) · [只在 GitHub Actions 失敗時收信](#只在-github-actions-失敗時收信)

## 第一次使用

1. 安裝 Google Chrome，建議預留 12 GiB 可用空間（含選用的本機 AI）。在自己的電腦上下載對應的 ZIP，完整解壓縮。
   - **Mac** 支援 Apple 晶片與 macOS 14 以上。把「課讀.app」放進「應用程式」再開啟。首次會解壓縮內建的 Whisper。
   - **Windows** 支援 Windows 10 / 11 x64。將整個 Kedu 資料夾放在本機固定位置，雙擊 Kedu.exe，保留旁邊的 runtime 資料夾。詳見 [Windows 說明](windows/README.md)。
2. 點「登入 TronClass」，在專用 Chrome 視窗完成輔大驗證。看到課程清單後，勾選一門課試用，按「儲存設定」。
3. 在「新手引導」按「設定本機 AI」→「安裝本機 AI」，完成後勾選每次本機同步後整理並儲存進階設定。要先看逐字稿和原文，也可略過。
4. 視需要設定寄信，再按「一鍵測試」。預設會測試登入、磁碟、排程、Whisper、已設定的本機 AI 和寄信設定。這一步使用測試音訊及範例文字，沒有勾選並確認寄測試信就不寄信。
5. 按「立即同步」。從「筆記庫」看逐字稿與講義，從「待核對」確認缺少的來源。只有 PPT、PPTX 或 PDF 也能產生講義筆記。
6. 開啟「自動同步」，選每天或每週指定日與時間，儲存後由 macOS 或 Windows 本機排程執行。所有勾選的課程共用時間，電腦須開機、已登入且連網。校方驗證失效時需要重新登入。

這是預覽版。Mac 為臨時簽章，尚未經 Apple 公證。Windows 尚未取得程式碼簽章。系統可能阻擋開啟，請先核對來源與 SHA-256，不要關閉整體安全保護。請從 Releases 下載平台 ZIP，GitHub 的 Source code 項目只有原始碼。

## 什麼會被整理？

| 教材 | 處理方式 |
|---|---|
| 老師提供的可下載講義 | 文字型 PDF、PPTX 和可解析的舊式 PPT。Mac 另有 Vision OCR。沒有聲音不生成口述內容。 |
| 授權字幕和影音 | 可用字幕直接整理。授權且能直接取得的影音由本機 Whisper Base 轉錄。Mac 使用 MLX，Windows 使用 CPU。 |
| 藏在活動中的影片 | 需勾選「自動開啟隱藏連結」。只嘗試新增的授課活動，可能留下瀏覽或完成紀錄。首次不逐一打開歷史活動。 |
| 受限、失效或只有同名候選 | 保留待核對，不猜測影片 ID，不繞過登入或下載限制。 |

### AI 整理、Email 與列印

在「AI 筆記與推送」選擇整理方式。新版先顯示作業、考試與繳交提醒的原文，再依課程排列重點、課堂實例和自我檢查題。展開時間碼或頁碼就能核對來源。筆記庫支援搜尋、列印與隱藏答案。AI、語音辨識與 OCR 都可能出錯，重要日期請以校方公告為準。舊筆記可以直接開啟，升級不會自動重寫或重寄。

- **本機摘錄** 不需額外服務，依來源原文擷取重點。
- **本機 AI** 可在 Apple 晶片 Mac 或 Windows x64 一鍵安裝 Qwen3 4B。課讀從官方 Hugging Face 和 GitHub 下載約 2.53 GB 的模型及 llama.cpp，驗證檔案完整性後才啟用。請保持程式開啟，至少預留 3 GB 額外空間。支援離線推論，不必申請 API Key。Whisper 已隨附，任何一種整理方式都可以使用。
- **其他本機選項** 包括 macOS 26 已啟用的 Apple Intelligence、已安裝模型的 Ollama、在本機 18081 連接埠執行的 llama.cpp。舊版 Mac 的 Qwen2.5 3B 仍可使用，安裝新版後優先使用 Qwen3。
- **線上 AI** 填入自己的 Gemini 或 DeepSeek API 金鑰，兩者都有時依序嘗試。這會將已選教材文字傳給供應商，可能產生費用。請先確認有權傳送。
- **Google 寄信** 目前限已配置私人桌面用戶端的測試環境。一般下載版會顯示尚未開放。綁定時只要求確認信箱與代寄郵件，摘要與登入提醒都由授權帳戶寄給本人。連結後另勾選所需通知並儲存，首次推送可能包含已選課程的舊筆記。測試授權可能在七天後失效，請重新連結。此功能只在本機執行，不會把 Google 授權交給 GitHub Actions。詳見[隱私權政策](https://yu-0312.github.io/TronClass-Subscriber-TW/privacy.html)。
- **SMTP 寄信** 可自行設定寄件人、收件人、主機與應用程式密碼。Gmail 通常使用 smtp.gmail.com 與 SSL 465 或 STARTTLS 587。可先按「建立預覽，不寄信」。請勿使用學校密碼。
- **登入失效提醒** 和摘要推送可以分開使用。設定寄信方式，勾選「TronClass 登入失效時寄信提醒我」並儲存。可先按「預覽登入提醒」。本機同步確認登入失效後，成功寄出一次就停止重複通知，直到下次登入恢復。網路中斷或頁面尚未載入不會觸發提醒。收到提醒時，請在課讀按「登入 TronClass」，於校方頁面完成驗證，再按「立即同步」。電腦關機或本機沒有執行同步時無法偵測失效。此提醒不會把校方登入狀態交給 GitHub。
- 要自動執行，勾選「每次本機同步後整理複習筆記」並儲存進階設定。第一次會處理已選課程的既有內容。寄信會彙整新筆記與更新，重複同步不重寄相同版本。若寄送中途斷線，請先確認信箱再重試。
- 按「開啟筆記與列印 PDF」可搜尋、看自測題、展開來源或用瀏覽器另存 PDF。AI 可能誤讀授課內容，作業與考試提示應回到課程公告核對。

## [線上筆記庫](https://yu-0312.github.io/TronClass-Subscriber-TW/)

從「AI 筆記與推送 → GitHub 雲端」選擇以下來源。閱讀器是公開的靜態網站，解密在瀏覽器執行。支援搜尋、原文對照、逐字稿、自測與列印。

- **本機**　先整理複習筆記，按「匯出本機筆記庫」和「顯示本機金鑰」。檔案包含本機全部已整理的筆記，請勿公開分享。
- **校園任務**　以「下載校園筆記庫」取回檔案，按「顯示校園金鑰」。
- **定時同步**　按「下載雲端筆記庫」與「顯示雲端金鑰」。舊版建立的私人工作需重新部署一次才會產生閱讀器檔案。

在閱讀器選取 `library.kedu`，貼上該來源的閱讀金鑰。可先載入網頁再離線開啟檔案，不需要 GitHub 權杖。也可選「GitHub 讀取」，指定自己的私人倉庫，使用只限該倉庫、僅可讀取 Contents 的短效 fine-grained token。請勿在網頁輸入部署權杖或學校帳密。閱讀器只從 GitHub 讀取加密檔，不把閱讀金鑰傳到伺服器。請先核對網址及程式來源，勿在共用裝置或不信任的網站解密。使用後鎖定並清除剪貼簿。

## 關機後也能更新哪些內容？

### 只在 GitHub Actions 失敗時收信

在課讀的「Email 推送」或「GitHub 雲端」按「設定 GitHub 失敗通知」，或直接開啟 [GitHub 通知設定](https://github.com/settings/notifications)。在 **System → Actions** 選 **Email** 和 **Only notify for failed workflows**，按 **Save**。確認已關注自己的課讀私人倉庫。這是 GitHub 帳戶層級偏好，也會影響其他專案。[GitHub 官方說明](https://docs.github.com/en/subscriptions-and-notifications/how-tos/managing-github-actions-notifications)

GitHub 依帳戶通知設定與觸發身分寄出執行狀態。點進失敗的執行紀錄可看修復提示。此方式不需 Gmail 授權、應用程式密碼或額外主機，通知沒有課堂摘要。本機校方登入失效、電腦關機、尚未送出的工作及完全沒有啟動的排程，都不會觸發這項雲端提醒。已有的私人倉庫下次從新版重新部署後才會取得新版提示。

### 從 TronClass 交給 GitHub Actions

輔大在新的 GitHub 執行機要求互動驗證。可從 [公開的登入檢查](.github/workflows/login-check.yml) 檢查校方畫面。這項檢查不提交登入表單。課讀不搬移登入工作階段，也不代解驗證碼。

1. 在已登入的電腦勾選一門課並儲存。到「AI 筆記與推送 → GitHub 雲端 → 單次處理 TronClass 章節」，填課次編號（例如 7-1）。使用已登入的 GitHub CLI 或一次性輸入部署權杖。
2. 確認有權保存該影音、使用講義並交給 GitHub 處理後，勾選本次同意並按「從已登入的 Mac 或 Windows 交給 Actions」。開啟活動可能留下瀏覽或完成紀錄。本機會從當次清單核對影片與同章講義，取得可直接保存的公開音訊，將指定教材加密送至新建或既有的獨立私人倉庫。一個校園倉庫綁定一門課。加密封包上限 24 MiB，適合短片，長片請用本機同步。
3. **送出成功後才可關機**。工作機能解密該次教材，使用 CPU Whisper、PDF 文字辨識與原文摘錄製作筆記。這條路徑不使用線上生成式 AI 或寄信。可按「查詢校園任務」查看結果，再開啟線上筆記庫。它不會主動發現下一支登入限定的影片。
4. 收件驗證成功後會移除暫存分支。GitHub 仍可能留存加密物件，失敗時也可能保留暫存分支。任務完成後可按「移除校園倉庫設定密鑰」，保留本機閱讀金鑰和私有加密筆記。請勿公開倉庫或加入不明工作流程。

### 不需學校登入的教材排程

GitHub Actions 是獨立的選用功能。它會在自己的私有倉庫處理有權直接交給雲端的教材來源，**無法在關機後使用你電腦裡的輔大登入，或代你開啟需登入的 TronClass 活動**。本機與雲端不會互相匯出校方帳密、Cookie 或全部筆記。

1. 在「AI 筆記與推送 → GitHub 雲端」貼上已授權的 HTTPS 直連，或定期更新的 RSS、Atom、JSON URL 清單，每行一個。清單中的檔案必須是同一主機的絕對網址。不能有查詢參數、重新導向或登入要求。若只提供固定連結，更新範圍限於該檔案。
2. 雲端請選摘錄或線上 AI，在主畫面儲存星期與時間（雲端以台灣時間解讀）。儲存進階設定後，使用登入的 GitHub CLI 或短效個人授權碼。建立倉庫和更新工作流程需 repo、workflow 權限。授權碼僅供本次操作，權限廣，建議使用後撤銷。
3. 可以先按「單次示範」用內建合成字幕試跑。正式使用按「部署定時同步」。課讀會建立或更新私人倉庫，寫入工作流程與加密的 Actions Secrets，並要求執行一次。Actions 排程可能延遲或消耗付費額度，請先檢查帳號計費設定。
4. 按「查詢狀態」，完成後「下載並解密 → 雲端筆記」。更改來源或時間後重新部署。雲端使用單獨的推送紀錄，若本機與雲端使用相同教材，兩者可能各寄一次。

**資料保護**　本機進階設定以系統鑰匙圈或認證管理員中的金鑰加密。雲端筆記的密文放在私有倉庫的 kedu-data 分支，解密金鑰存於本機加密設定與 Actions Secrets。執行期間工作機可以讀取所需的資料和秘密。不要公開該倉庫、授予不信任的人寫入權或加入不明工作流程。若不再使用，按「停用雲端」停止排程並移除設定密鑰。已啟動的工作和私人倉庫歷史需另外管理。

## 移除及升級

在控制台停止本機自動同步，必要時另行停用雲端。如已連結 Google，先按「解除 Google 授權」。備份所需筆記後再移除程式。登出會保留本機筆記及進階設定。Mac 資料在 `~/Library/Application Support/課讀`，Windows 在 `%LOCALAPPDATA%\Kedu`。升級後已有設定與本機筆記沿用，請重新儲存本機排程以套用新版本。請勿分享整個資料夾。

## 開發與驗證

- Python 3.12。於已安裝平台所需套件與 Playwright Chromium 的 Mac 執行 `python -B -m unittest discover -v` 和 `python -B test_panel.py`。離線測試使用合成課程與暫存資料夾。
- Apple 晶片 Mac 使用 uv、支援 macOS 26 SDK 的 Swift 工具鏈與 Python 3.12 執行 `python3 mac_build.py`。首次準備需網路取得執行環境和已釘選的模型。建置產物在 dist。Apple 模型只在符合系統條件時執行。
- [Windows 打包與驗收](.github/workflows/windows.yml) 使用 GitHub Windows runner。[跨平台整合驗證](.github/workflows/checks.yml) 不含真實學校帳號或教材。[私有同步範本](.github/workflows/sync.yml) 在公開倉庫不會執行校務工作。

本專案獨立開發，與輔仁大學、TronClass 無隸屬關係。限有權處理的教材供個人學習。請遵守校規、平台條款及教師授權。回報問題前請遮蔽帳號、課名、課程網址、逐字稿和各種授權資訊。[第三方元件說明](NOTICE.md)
