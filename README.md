# 月報自動化腳本

把 `input/` 資料夾裡的掃描文件（PDF、Excel、圖片）依檔名順序自動合併成一份
月報 PDF，並自動加上封面標題頁與含頁碼的目錄頁（附書籤，可在 PDF 閱讀器
的側邊欄直接跳頁）。

## 安裝

```bash
pip install -r requirements.txt
```

若資料夾裡有 `.xlsx` / `.xls` 檔案，需要系統已安裝 LibreOffice（用來把
Excel 轉成 PDF）：

```bash
# Ubuntu / Debian
sudo apt-get install libreoffice-calc

# macOS
brew install --cask libreoffice
```

只有掃描 PDF 和圖片的話不需要安裝 LibreOffice。

## 使用方式

1. 把 Google 雲端硬碟裡當月要放進月報的檔案，下載（或用 Google Drive
   同步軟體同步）到本機的 `input/` 資料夾。
2. 用**檔名數字前綴**決定文件在月報裡的順序，例如：

   ```
   input/
     01_合約掃描.pdf
     02_費用明細.xlsx
     03_收據掃描_01.jpg
     03_收據掃描_02.jpg
     04_名片掃描.png
   ```

   - 檔名相同、只有結尾數字不同的圖片（如 `03_收據掃描_01.jpg`、
     `03_收據掃描_02.jpg`）會自動視為同一份文件的多張掃描頁，依序合併成
     一份多頁 PDF。
   - 數字前綴（`01_`、`02_`...）只用來決定順序與去除目錄標題裡的編號，
     不影響其他內容。

3. 執行腳本：

   ```bash
   python3 monthly_report.py --month 2026-08 --title "業務部 月報"
   ```

   輸出檔案預設在 `output/月報_2026-08.pdf`。

4. 想先確認偵測到哪些文件、順序對不對，可以先用 `--dry-run`：

   ```bash
   python3 monthly_report.py --dry-run
   ```

## 參數說明

| 參數 | 說明 | 預設值 |
| --- | --- | --- |
| `--input-dir` | 來源檔案資料夾 | `input` |
| `--output` | 輸出 PDF 路徑 | `output/月報_<月份>.pdf` |
| `--month` | 月份標籤，格式 `YYYY-MM` | 當月 |
| `--title` | 封面主標題 | `月報` |
| `--dry-run` | 只列出偵測到的文件與合併順序，不產生 PDF | 關閉 |
| `--keep-temp` | 保留轉換過程的暫存檔（除錯用） | 關閉 |

## 支援的檔案格式

- PDF：`.pdf`
- Excel：`.xlsx`、`.xls`、`.xlsm`（透過 LibreOffice 轉換）
- 圖片：`.jpg`、`.jpeg`、`.png`、`.tif`、`.tiff`、`.bmp`

## 運作方式

1. 掃描 `input/` 資料夾內支援的檔案，依檔名排序。
2. 檔名結尾為數字的圖片會被歸類成同一份文件的多個掃描頁。
3. 非 PDF 的檔案會先轉成 PDF（Excel 用 LibreOffice、圖片用 img2pdf）。
4. 產生封面頁（標題 + 月份）與目錄頁（文件標題 + 起始頁碼）。
5. 依序合併「封面 → 目錄 → 各份文件」，並在每份文件的起始頁加上 PDF
   書籤，最後輸出成一份完整月報 PDF。
