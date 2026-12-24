# 課讀 v1.0.0 多平台使用教學

第一次使用可以先選一門有講義的課，試著讓課讀在每週一、三、五晚上 7 點半整理筆記。以下以臺大 NTU COOL 和模擬的「普通心理學」課程示範。

**本機整理只需要 Google Chrome、學校帳號和課讀。** 不用寫程式、安裝 Python、選模型、申請 AI 金鑰或註冊 GitHub。

## 1. 下載與安裝

到 [課讀 GitHub 發布頁](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/tag/v1.0.0) 展開 **Assets**，完整解壓縮對應的 ZIP。也可以直接使用下方連結。

- **Apple 晶片 Mac，macOS 14 以上**　選 [Kedu-v1.0-Mac.zip](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/download/v1.0.0/Kedu-v1.0-Mac.zip)，把「課讀.app」移到「應用程式」再打開。
- **Windows 10 或 11，x64**　選 [Kedu-v1.0-Windows.zip](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/download/v1.0.0/Kedu-v1.0-Windows.zip)。把整個 Kedu 資料夾放在固定位置，保留 runtime 資料夾，雙擊 `Kedu.exe`。

建議預留 12 GiB 空間，並先裝好 [Google Chrome](https://www.google.com/chrome/)。

> **第一次開啟前**　請核對 ZIP 的 [SHA-256 校驗值](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/download/v1.0.0/SHA256SUMS.txt)。Mac 版採用臨時簽章，尚未經 Apple 公證，Gatekeeper 可能阻擋開啟。請參閱 [Apple 安全開啟說明](https://support.apple.com/zh-tw/102445)。Windows 版尚未簽章，可能出現 SmartScreen 警告。請保留系統防護，來源或校驗值有疑問時請勿執行。

**從舊版升級**　更新程式後請確認原有課程、時間與本機筆記。原本已開啟自動同步的人，請在首頁按「更新本機排程」以改用新版程式。若調整了課程或時間，請按「儲存設定」。原本使用手動同步的人可以直接按「立即同步」。

## 2. 選學校並登入

1. 打開課讀，在「學校與教學平台」選學校，核對下方的校方網址。
2. 按登入按鈕，例如 **登入 NTU COOL · Canvas**。在課讀開啟的 Google Chrome 視窗完成校方驗證。帳密和驗證碼只填在校方登入頁。
3. 等課讀列出「訂閱課程」，再確認看得到你這學期的課。

![課讀首頁選擇國立臺灣大學，顯示 NTU COOL 校方網址與登入按鈕](docs/guide/school-1160.png)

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

## 3. 選好一門課，設定每週整理

首次使用 Moodle、Canvas 或 eeclass 時，請自行勾選想整理的課程。TronClass 首次會預選清單中的課程，可以先按「取消全選」。

建議先試一門有 PDF 或 PPTX 的課。在「訂閱課程」搜尋課名或課程編號，例如「普通心理學」，勾選後確認上方顯示「已選 1 門」。

在「複習時間」開啟「自動同步」，選「每週」，勾選「一、三、五」，將「開始整理」設為 **19:30**。也可以沿用預設的每天 20:00，或關閉自動同步，只在需要時手動更新。

![模擬課程清單，勾選普通心理學，每週一、三、五晚上 7 點半整理](docs/guide/school-courses.png)

確認有權保存和整理教材，再按 **同意並開始整理**。第一輪會立即開始。讀取課程和下載附件可能留下校方存取紀錄。

首次需要整理教材時，課讀會自動準備約 2.53 GB 的本機 AI。請保持連網。模型暫時無法使用時會先摘錄原文。筆記預設保存在這台電腦，寄信功能需另行設定。

## 4. 打開第一份筆記

首頁出現「每週一、三、五 19:30 自動同步」後，可以看上次同步結果。想在考前提早整理，按 **立即同步** 就好。

![每週一、三、五晚上 7 點半整理一門課，已產生兩份示範筆記](docs/guide/weekly.png)

- **複習筆記**　先讀重點和例子，再做自測。遇到不確定的地方，從來源回查投影片頁碼或逐字稿時間。
- **教材與逐字稿**　回看可用的講義和老師的口述內容。只有 PPT 時也能整理，沒有音訊就不會產生逐字稿。
- **待核對**　檢查還缺哪些來源。若平台只允許線上播放，或附件來自無法核對的網域，課讀可能無法自動處理。

## 常見問題

**登入後看不到課程？** 請在課讀開啟的 Chrome 完成校方驗證，確認「我的課程」或「所有課程」看得到這學期的課。清大請核對平台，自訂 TronClass 請檢查網域。若已登入，按「更新清單」。仍有問題時，可回報學校、平台、作業系統與卡住的步驟，請勿提供帳密、學號或私人課程連結。

**只能下載講義怎麼辦？** 有講義就可以開始整理，支援文字型 PDF、PPTX 和部分舊式 PPT。若有可供保存的授權影音，課讀也能用 Whisper 轉逐字稿。

**Moodle、Canvas 和 eeclass** 會檢查課程頁上可見且允許下載的附件。只限預覽、巢狀資料夾裡的檔案、校外連結或限線上播放的影片，可能無法自動取得。新平台不會自動下載外部 YouTube 影片。沒有音訊或字幕時，仍可整理講義。

**可以關機嗎？** 要自動檢查需登入的課程，電腦在排程時間要開機、登入系統且連網。校方登入過期需要重新驗證。GitHub Actions 可處理另外授權的來源或已送出的單次教材，無法在關機後沿用你的校方登入。

**怎麼切換學校？** 先儲存變更，再按「切換學校」。若已開啟自動同步，先按「停止原排程」。選擇新平台，按「切換並登入」。各站台的登入狀態、選課和筆記分開保存，一次只有一個站台能啟用本機排程。切回原站台時，請再確認是否要開啟排程。

**能用手機看嗎？** 從電腦的「進階設定 → GitHub 雲端」匯出本機筆記庫。把 `library.kedu` 傳到自己的手機，另用安全方式取得本機金鑰，再到[線上筆記庫](https://yu-0312.github.io/TronClass-Subscriber-TW/)開啟。匯出的是當下的副本，有新筆記時請重新匯出。

[先試讀示範筆記](https://yu-0312.github.io/TronClass-Subscriber-TW/index.html#demo) · [查看完整設定與 Email 說明](https://github.com/Yu-0312/TronClass-Subscriber-TW#readme)
