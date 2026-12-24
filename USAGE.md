# 課讀 v0.9.2 跨校使用教學

這學期修了三門課，想先把普通心理學整理好？下面用「每週一、三、五晚上 7 點半」示範。課讀會在指定時間檢查你勾選的課，把可用講義整理成重點。遇到可取得且獲准使用的影音，還能用 Whisper 轉逐字稿。

**本機整理只需要 Chrome、學校帳號和課讀。** 不用寫程式、安裝 Python、選模型、申請 AI 金鑰或註冊 GitHub。

## 1. 下載與安裝

到 [課讀 GitHub 發布頁](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/tag/v0.9.2) 找 **v0.9.2**，展開 **Assets**。跨校功能從這版開始提供。請選 ZIP，完整解壓縮。

- **Apple 晶片 Mac，macOS 14 以上**　選 [Kedu-v0.9-Mac.zip](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/download/v0.9.2/Kedu-v0.9-Mac.zip)，把「課讀.app」移到「應用程式」再打開。
- **Windows 10 或 11，x64**　選 [Kedu-v0.9-Windows.zip](https://github.com/Yu-0312/TronClass-Subscriber-TW/releases/download/v0.9.2/Kedu-v0.9-Windows.zip)。把整個 Kedu 資料夾放在固定位置，保留 runtime 資料夾，雙擊 `Kedu.exe`。

建議預留 12 GiB 空間，並先裝好 [Google Chrome](https://www.google.com/chrome/)。

> **第一次開啟前**　兩個 ZIP 都能免登入下載，請先核對 SHA-256。Mac 版使用臨時簽章，尚未經 Apple 公證。這次測試中，App 可在隔離環境啟動，但未通過 Gatekeeper 評估，從瀏覽器下載後可能被 macOS 阻擋。請參閱 [Apple 的安全開啟說明](https://support.apple.com/zh-tw/102445)。Windows 版尚未簽章，可能出現 SmartScreen 警告。請保留系統防護，來源或校驗值有疑問時請勿執行。

## 2. 貼上自己學校的網址

1. 從學校官網進入 TronClass，打開「我的課程」。等校方驗證完成後，從瀏覽器網址列複製這一頁的網址。
2. 貼進課讀首頁的「學校的 TronClass 網址」。像 `https://learn.example.edu.tw/user/courses#/?pageIndex=1` 這種網址可以整串貼，也可以只填網域。請把範例換成自己學校的網址。
3. 按 **登入 TronClass**，在課讀開啟的專用 Chrome 視窗完成驗證。只在校方頁面輸入帳密和驗證碼。等課讀列出「訂閱課程」，再關閉登入視窗。

![在課讀填入學校的 TronClass 網址，然後按登入](docs/guide/login.png)

## 3. 選好一門課，設定每週整理

第一次載入時，課程會預先勾選。按 **取消全選**，搜尋「普通心理學」，勾選後看一下上方是不是「已選 1 門」。

![第一次會預先勾選課程，示範畫面使用虛構的學校網址與課名](docs/guide/courses.png)

在「複習時間」開啟「自動同步」，選「每週」，讓「一、三、五」亮起來，再把開始時間設為 **19:30**。想每天讀也可以保留預設的每天 20:00。

確認有權處理這門課的教材，再按 **同意並開始整理**。第一輪會立即開始。首次遇到需要整理的教材，課讀會自動準備約 2.53 GB 的本機 AI。請保持電腦連網，模型暫時無法啟用時會先摘錄原文。

## 4. 打開第一份筆記

首頁出現「每週一、三、五 19:30 自動同步」後，可以看上次同步結果。想在考前提早整理，按 **立即同步** 就好。

![每週一、三、五晚上 7 點半整理一門課，已產生兩份示範筆記](docs/guide/weekly.png)

- **複習筆記**　先讀重點和例子，再做自測。遇到不確定的地方，從來源回查投影片頁碼或逐字稿時間。
- **教材與逐字稿**　回看可用的講義和老師的口述內容。只有 PPT 時也能整理，沒有音訊就不會產生逐字稿。
- **待核對**　檢查還缺哪些來源。若平台只允許線上播放，或附件來自無法核對的網域，課讀可能無法自動處理。

## 常見問題

**登入後看不到課程？** 請在課讀開啟的 Chrome 視窗點「我的課程」，確認最後顯示的網域與輸入的相同。請勿貼上校務入口或驗證轉址。使用自訂路徑、客製版型的學校可能需要另外適配，目前支援標準 HTTPS 站台和 `/user/courses` 課程頁。

**可以關機嗎？** 要自動檢查需登入的課程，電腦在排程時間要開機、登入系統且連網。校方登入過期需要重新驗證。GitHub Actions 可處理另外授權的來源或已送出的單次教材，無法在關機後沿用你的校方登入。

**怎麼切換學校？** 按右上角「切換學校」。如果已經開啟自動同步，先按「停止原排程」，填入新網址後按「切換並登入」。各校登入、選課和筆記分開保存，一次只同步一個站台。從舊版升級的人，原本已開啟排程的話，記得按「更新本機排程」。

**能用手機看嗎？** 從電腦的「進階設定 → GitHub 雲端」匯出本機筆記庫。把 `library.kedu` 傳到自己的手機，另用安全方式取得本機金鑰，再到[線上筆記庫](https://yu-0312.github.io/TronClass-Subscriber-TW/)開啟。匯出的是當下的副本，有新筆記時請重新匯出。

[先試讀示範筆記](https://yu-0312.github.io/TronClass-Subscriber-TW/index.html#demo) · [查看完整設定與 Email 說明](https://github.com/Yu-0312/TronClass-Subscriber-TW#readme)
