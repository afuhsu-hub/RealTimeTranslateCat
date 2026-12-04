# RealTimeTranslateCat

<p align="left">
  <img src="assets/cat_icon.png" width="72" alt="RealTimeTranslateCat 8-bit Cat Icon"/>
</p>

**RealTimeTranslateCat** 是一款專為 **Windows 11** 設計的免費開源（Freeware / MIT）即時雙語字幕與會議逐字稿工具。結合 **Windows WASAPI 雙軌擷取（系統音訊＋麥克風）** 與 **Gemini 4 Live Translate**，支援中／英／日即時語音轉文字與雙行翻譯字幕，並於結束後自動儲存標準 TTML XML 逐字稿。

## 主要特色
- **雙軌音訊自動偵測**：同時監聽 Windows 系統輸出（Teams、Zoom、YouTube）與電腦麥克風，偵測到音訊進出時自動彈出詢問視窗。
- **即時音量測試**：內建 `Mic` / `Spk` 即時音量錶與「音源測試」檢查，啟動前即可確認收音正常。
- **雙語雙行置頂浮動視窗**：預設浮動於螢幕右上方，支援拖曳與最小化隱藏至 Windows 系統匣（System Tray）。
- **來源與翻譯雙語言選單**：可獨立指定輸入語言（自動偵測／中文／英文／日文）與目標翻譯語言。
- **60 秒無音訊自動結束與流水號存檔**：提供手動「結束並存檔」與 60 秒靜音自動結束，自動寫入 `C:\RealTimeTranslateCat\savefile\YYYYMMDD01.xml`（依當日錄音序號遞增）。
- **多人聲紋辨識（選配）**：支援整合 Sherpa-ONNX 模型於本機即時區分說話者。

## 安裝方式（Freeware 安裝檔）
1. 前往本專案的 **GitHub Releases**（或 GitHub Actions 建置產物）下載 `RealTimeTranslateCat_Setup_Win11.exe`。
2. 執行安裝檔，預設安裝路徑為 `C:\RealTimeTranslateCat`，安裝完成後會自動建立 `savefile` 子目錄與桌面捷徑。
3. 啟動後點擊右上角 **API Key**，輸入您的 Google AI Studio API Key 即可開始使用。

## 專案目錄結構
```text
RealTimeTranslateCat/
├── .github/workflows/build-windows.yml  # GitHub Actions 自動編譯 Win11 安裝檔
├── assets/
│   ├── cat_icon.ico                     # 八位元像素貓頭應用程式圖示
│   └── cat_icon.png
├── installer/
│   └── RealTimeTranslateCat_Setup.iss   # Inno Setup 6 安裝檔腳本
├── src/
│   ├── main.py                          # 主程式與系統匣管理
│   ├── audio_capture.py                 # WASAPI 系統輸出 + 麥克風雙軌擷取
│   ├── gemini_live_client.py            # Gemini 4 Live Translate WebSocket 客戶端
│   ├── voiceprint.py                    # Sherpa-ONNX 多人聲紋辨識
│   ├── ttml_exporter.py                 # 標準雙語 TTML XML 匯出 (YYYYMMDD01.xml)
│   └── ui_overlay.py                    # 置頂半透明雙語字幕視窗
├── RealTimeTranslateCat.spec            # PyInstaller 封裝設定
├── requirements.txt
├── LICENSE                              # MIT Freeware License
└── README.md
```

## 開發者自行編譯（Windows 11）
將本專案上傳至 GitHub 後，**GitHub Actions** 會自動在雲端 `windows-latest` 環境幫您打包出 `RealTimeTranslateCat_Setup_Win11.exe`，無需在本機設定編譯環境。若需在本機手動編譯：
```bat
pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm RealTimeTranslateCat.spec
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\RealTimeTranslateCat_Setup.iss
```

## 授權條款
本專案以 [MIT License](LICENSE) 免費開源釋出（Freeware）。
