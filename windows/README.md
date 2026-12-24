課讀 v1.0.0 Windows x64 預覽版

1. 先安裝 Google Chrome，建議保留 12 GiB 可用磁碟空間。支援 Windows 10 或 11 的 x64 電腦，請使用本機磁碟。
2. 將 ZIP 全部解壓縮到固定、較短的路徑。請保留 Kedu.exe 旁的 runtime 資料夾。若電腦缺少 Microsoft Visual C++ x64 Runtime，可透過 Microsoft 官方安裝程式補齊。
3. 開啟 Kedu.exe，在控制台選擇學校。清大請依老師使用的平台選 eLearn 或 eeclass。其他使用標準 TronClass 的學校可以貼上「我的課程」網址。核對網域後按登入，在專用 Chrome 視窗完成校方驗證，等待課程清單載入。
4. 第一次建議只勾一門課。確認複習時間和授權範圍，按「同意並開始整理」。也可以改成每週指定日。

各校教學平台可能有不同的登入流程與課程版型。跨校功能仍在測試，實際可用的教材以老師授權和平台提供的選項為準。

課讀會自動準備本機 AI，第一次約需下載 2.53 GB。若無法完成安裝，會先整理原文重點。無需挑選模型、申請 API 金鑰或設定寄信。完成後，可按「複習筆記」閱讀。若關閉控制台分頁超過五分鐘，請重新執行 Kedu.exe 開啟新分頁。

本機排程使用 Windows 工作排程器，只在你登入 Windows 且電腦開機可用時執行。移動或移除程式前先在控制台關閉自動同步並儲存。個人資料存於 %LOCALAPPDATA%\Kedu。僅使用授權教材，請勿分享本機資料夾。此版本未簽章，請核對發布來源與雜湊，不要停用系統安全機制。

Windows 版使用 CPU Whisper Base，首次載入可能較慢。講義支援文字 PDF、PPTX 及部分舊式 PPT，不支援 Mac Vision 的影格及純影像 OCR。遇到畫面無法啟動請檢查是否已完整解壓縮及預設瀏覽器是否可用。

Third-party notices
CPython and its license are in runtime/LICENSE.txt. Python package versions are in packages.txt, with licenses in the corresponding runtime/Lib/site-packages distribution metadata.
Whisper model weights (MIT) https://github.com/openai/whisper/blob/main/LICENSE
Converted model https://huggingface.co/Systran/faster-whisper-base/tree/ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66
FFmpeg, via imageio-ffmpeg https://github.com/imageio/imageio-ffmpeg and https://ffmpeg.org/legal.html
