# 課讀 · TronClass Subscriber TW

為輔大學生設計的本機複習工具。從課程裡可使用的講義、字幕和影音建立筆記，依頁碼或時間碼回看出處。使用桌面版不需要 GitHub 帳號，也不用安裝 Python。

**[下載 macOS 版](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/download/v0.6.0/Kedu-v0.6-Mac.zip)　·　[下載 Windows 版](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/download/v0.6.0/Kedu-v0.6-Windows.zip)　·　[版本與檔案校驗值](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/tag/v0.6.0)**

## 第一次使用

1. 安裝 Google Chrome，預留至少 9 GiB 可用空間。在自己的電腦上下載對應的 ZIP，完整解壓縮。
   - **Mac** 支援 Apple 晶片與 macOS 14 以上。把「課讀.app」放進「應用程式」再開啟。首次會解壓縮內建的 Whisper。
   - **Windows** 支援 Windows 10 / 11 x64。將整個 Kedu 資料夾放在本機固定位置，雙擊 Kedu.exe，保留旁邊的 runtime 資料夾。詳見 [Windows 說明](windows/README.md)。
2. 點「登入 TronClass」，在專用 Chrome 視窗完成輔大驗證。看到課程清單後，勾選一門課試用，按「儲存設定」。
3. 按「立即同步」。從「筆記庫」看逐字稿與講義，從「待核對」確認缺少的來源。只有 PPT、PPTX 或 PDF 也能產生講義筆記。
4. 開啟「自動同步」，選每天或每週指定日與時間，儲存後由 macOS 或 Windows 本機排程執行。所有勾選的課程共用時間，電腦須開機、已登入且連網。校方驗證失效時需要重新登入。

這是預覽版。Mac 為臨時簽章，尚未經 Apple 公證。Windows 尚未取得程式碼簽章。系統可能阻擋開啟，請先核對來源與 SHA-256，不要關閉整體安全保護。請從 Releases 下載平台 ZIP，GitHub 的 Source code 項目只有原始碼。

## 什麼會被整理？

| 教材 | 處理方式 |
|---|---|
| 老師提供的可下載講義 | 文字型 PDF、PPTX 和可解析的舊式 PPT。Mac 另有 Vision OCR。沒有聲音不生成口述內容。 |
| 授權字幕和影音 | 可用字幕直接整理。授權且能直接取得的影音由本機 Whisper Base 轉錄。Mac 使用 MLX，Windows 使用 CPU。 |
| 藏在活動中的影片 | 需勾選「自動開啟隱藏連結」。只嘗試新增的授課活動，可能留下瀏覽或完成紀錄。首次不逐一打開歷史活動。 |
| 受限、失效或只有同名候選 | 保留待核對，不猜測影片 ID，不繞過登入或下載限制。 |

### AI 整理、Email 與列印

打開「AI 筆記與推送」，選擇其中一種筆記方式。

- **本機摘錄** 不需額外服務，依來源原文擷取重點。
- **本機 AI** 可用 macOS 26 已啟用的 Apple Intelligence、已裝好模型的 Ollama，或在本機 18081 連接埠執行的 llama.cpp。生成式模型另備，安裝包附有語音轉文字模型。
- **線上 AI** 填入自己的 Gemini 或 DeepSeek API 金鑰，兩者都有時依序嘗試。這會將已選教材文字傳給供應商，可能產生費用。請先確認有權傳送。
- **Email 推送** 需設定寄件與收件信箱、SMTP 和應用程式密碼。Gmail 通常使用 smtp.gmail.com 與 SSL 465 或 STARTTLS 587。可先按「建立預覽，不寄信」。請勿使用學校密碼。
- 要自動執行，勾選「每次本機同步後整理複習筆記」並儲存進階設定。第一次會處理已選課程的既有內容。寄信會彙整新筆記與更新，重複同步不重寄相同版本。若寄送中途斷線，請先確認信箱再重試。
- 按「開啟筆記與列印 PDF」可搜尋、看自測題、展開來源或用瀏覽器另存 PDF。AI 可能誤讀授課內容，作業與考試提示應回到課程公告核對。

## 關機後也能更新哪些內容？

GitHub Actions 是獨立的選用功能。它會在自己的私有倉庫處理有權直接交給雲端的教材來源，**無法在關機後使用你電腦裡的輔大登入，或代你開啟需登入的 TronClass 活動**。本機與雲端不會互相匯出校方帳密、Cookie 或全部筆記。

1. 在「AI 筆記與推送 → GitHub 雲端」貼上已授權的 HTTPS 直連，或定期更新的 RSS、Atom、JSON URL 清單，每行一個。清單中的檔案必須是同一主機的絕對網址。不能有查詢參數、重新導向或登入要求。若只提供固定連結，更新範圍限於該檔案。
2. 雲端請選摘錄或線上 AI，在主畫面儲存星期與時間（雲端以台灣時間解讀）。儲存進階設定後，使用登入的 GitHub CLI 或短效個人授權碼。建立倉庫和更新工作流程需 repo、workflow 權限。授權碼僅供本次操作，權限廣，建議使用後撤銷。
3. 可以先按「單次示範」用內建合成字幕試跑。正式使用按「部署定時同步」。課讀會建立或更新私人倉庫，寫入工作流程與加密的 Actions Secrets，並要求執行一次。Actions 排程可能延遲或消耗付費額度，請先檢查帳號計費設定。
4. 按「查詢狀態」，完成後「下載並解密 → 雲端筆記」。更改來源或時間後重新部署。雲端使用單獨的推送紀錄，若本機與雲端使用相同教材，兩者可能各寄一次。

**資料保護**　本機進階設定以系統鑰匙圈或認證管理員中的金鑰加密。雲端筆記的密文放在私有倉庫的 kedu-data 分支，解密金鑰存於本機加密設定與 Actions Secrets。執行期間工作機可以讀取所需的資料和秘密。不要公開該倉庫、授予不信任的人寫入權或加入不明工作流程。若不再使用，按「停用雲端」停止排程並移除設定密鑰。已啟動的工作和私人倉庫歷史需另外管理。

## 移除及升級

在控制台停止本機自動同步，必要時另行停用雲端。備份所需筆記後再移除程式。登出會保留本機筆記及進階設定。Mac 資料在 `~/Library/Application Support/課讀`，Windows 在 `%LOCALAPPDATA%\Kedu`。升級後已有設定與本機筆記沿用，請重新儲存本機排程以套用新版本。請勿分享整個資料夾。

## 開發與驗證

- Python 3.12。於已安裝平台所需套件與 Playwright Chromium 的 Mac 執行 `python -B -m unittest discover -v` 和 `python -B test_panel.py`。離線測試使用合成課程與暫存資料夾。
- Apple 晶片 Mac 使用 uv、支援 macOS 26 SDK 的 Swift 工具鏈與 Python 3.12 執行 `python3 mac_build.py`。首次準備需網路取得執行環境和已釘選的模型。建置產物在 dist。Apple 模型只在符合系統條件時執行。
- [Windows 打包與驗收](.github/workflows/windows.yml) 使用 GitHub Windows runner。[跨平台整合驗證](.github/workflows/checks.yml) 不含真實學校帳號或教材。[私有同步範本](.github/workflows/sync.yml) 在公開倉庫不會執行校務工作。

本專案獨立開發，與輔仁大學、TronClass 無隸屬關係。限有權處理的教材供個人學習。請遵守校規、平台條款及教師授權。回報問題前請遮蔽帳號、課名、課程網址、逐字稿和各種授權資訊。[第三方元件說明](NOTICE.md)
