# Windows 本機客戶端

將 screens.json 的 window_title 與 process_exe 改成測試視窗標題及擁有該視窗的執行檔完整路徑。設定檔內 Windows 路徑可用正斜線。launch 留空代表手動啟動；若需自動啟動或卡死重啟，將自己平常使用的啟動器和各個參數依序填進 launch 陣列，可另設 launch_cwd 為工作目錄。控制器從畫面取得狀態；伺服器選擇由客戶端的既有連線設定或啟動參數處理。

在本資料夾執行：
```
py -3 -m pip install -r requirements.txt
py -3 controller.py preview
py -3 controller.py run
```
preview 和 run 擇一執行。preview 不送出任何輸入，也不會自動啟動或重啟客戶端。視窗置於前景，內容區需為 1920×1080；尺寸不符時會在記錄中提示並暫停辨識。停止時按住 F12 約一秒。

也可以直接執行 `run.bat`：第一次會建立 .venv，之後每次啟用 .venv、安裝 requirements，再執行 `controller.py run`。離線測試：`.venv\Scripts\python -m unittest discover -s tests -t .`。

screen_refs 內必須有 normal、queue、accept、board、surrender 範本；若有 leave 也必須有 result。confirm（投降確認視窗的 ✓ 按鈕）與 again（結算頁的「再來一場」按鈕）為選用；有 again 時，結算頁會自動點再來一場並回到大廳重新排隊。

對局中開始走動後、投降前，每隔 key_interval 秒（預設 [5, 15]，區間內隨機）按一次 D（重抽）或 F（購買經驗值），比例由 key_weights 決定（預設 {"d": 1, "f": 5}，即 D:F = 1:5）。key_weights 設為 {} 可關閉。

surrender_after_minutes 預設 11，最小 10。由第一次穩定辨識到棋盤（或局內設定）開始，以本機經過時間計算。前景切換或同局客戶端重開不會讓仍在執行的控制器重新計時；控制器本身重開則重新計時。辨識到大廳或下一次配對會重設。已知起始時間而提早完賽時，等時間到才點現在離開；若程式啟動時已在結算頁，可直接離開。

時間到而仍在棋盤，按 Esc，等待設定標題及投降按鈕符合截圖才點。Esc 最多嘗試三次，間隔五秒。投降只送一次，開始等待結算。投降後會出現確認視窗，screen_refs/confirm.npz 已附 ✓ 按鈕範本；若改版後不符，可從一張原尺寸確認畫面，用下面的命令擷取確認按鈕（用實際像素取代座標）：
```
py -3 calibrate.py confirm.png screen_refs LEFT TOP RIGHT BOTTOM --name confirm
```
重新啟動控制器後，只有本局已發出投降且符合該按鈕範本才會點確認。未提供確認畫面時不會猜座標。

launch 也可填完整的 Windows 命令列。JSON 字串中的路徑引號與反斜線需跳脫。

```json
{
  "launch": "\"D:\\My Client\\Launcher.exe\" --profile=test --windowed"
}
```
