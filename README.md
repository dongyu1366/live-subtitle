# Live Subtitle：日文直播即時翻譯字幕（全本地）

把 YouTube 日文直播的語音即時轉成文字，翻譯成繁體中文，以「懸浮字幕」疊在影片上。
語音辨識、翻譯都在自己的電腦上執行，不需要付費 API，音訊與文字不離開本機。

```text
YouTube 直播 ─ yt-dlp ─ ffmpeg ─ VAD 切句 ─ faster-whisper (GPU) ─ 幻覺過濾
                                                     │
              懸浮字幕 (Windows) ◄─ SSE ◄─ Ollama translategemma:4b (GPU)
```

> 狀態：**MVP**。已能運作，但穩定性、翻譯品質仍在優化（見第 8 節）。
> 設計思路參考 [VocaLume](https://github.com/4yuying/VocaLume) 的公開架構，**未使用其程式碼**。

---

## 1. 已驗證的環境

| 項目 | 本專案開發與測試時的版本 |
|---|---|
| 作業系統 | Windows 11（build 26300） |
| WSL | 2.6.1，Ubuntu（Python 3.12.3），**mirrored 網路模式** |
| GPU | NVIDIA RTX 3080 10GB（Windows 驅動 32.0.15.x） |
| Ollama | 0.40.15（Windows 版） |
| 翻譯模型 | `translategemma:4b`（約 3.3GB） |
| 語音模型 | `faster-whisper large-v3`（約 3GB，首次執行自動下載） |

顯存占用實測：Whisper + translategemma 合計約 **5.4GB**。
低於 8GB 顯存的環境我沒有測過，可能需要改用較小的 Whisper 模型（見 `config.toml`）。

> **誠實聲明**：下列「從零安裝」步驟是依我實際操作整理，但我並沒有在一台全新的機器上完整重跑過一遍。
> 標有「未驗證」的地方請多留意。

---

## 2. 從零安裝

### 2.1 準備 Windows 與 NVIDIA 驅動

1. Windows 11（需支援 WSL2 mirrored 網路，建議 22H2 以上並保持更新）。
2. 安裝最新的 **NVIDIA 驅動（裝在 Windows 上）**。
   - **不要**在 WSL 內安裝 Linux 版 NVIDIA 驅動；WSL 會直接使用 Windows 驅動。
3. 到 PowerShell 確認 GPU：
   ```powershell
   nvidia-smi
   ```

### 2.2 安裝 WSL2 與 Ubuntu

以系統管理員開啟 PowerShell：

```powershell
wsl --install -d Ubuntu
```

重新開機並建立 Linux 使用者後，確認是 WSL2：

```powershell
wsl -l -v      # VERSION 應為 2
```

### 2.3 設定 WSL 為 mirrored 網路（重要）

讓 WSL 內的 `localhost` 能連到 Windows 上的 Ollama。建立或編輯 `C:\Users\<你的使用者名稱>\.wslconfig`：

```ini
[wsl2]
networkingMode=mirrored
```

可再依需求加上資源限制，例如：

```ini
memory=12GB
processors=6
```

套用設定：

```powershell
wsl --shutdown
```

再開啟 Ubuntu，確認 GPU 在 WSL 內可見：

```bash
nvidia-smi     # 應顯示你的 GPU
```

### 2.4 安裝 Ollama（Windows 版）並下載翻譯模型

1. 到 <https://ollama.com/download> 下載 Windows 安裝程式並安裝。
2. 在 PowerShell 下載翻譯模型：
   ```powershell
   ollama pull translategemma:4b
   ollama list
   ```
3. **從 WSL 內**確認連得到（這步最重要）：
   ```bash
   curl http://localhost:11434/api/version
   # 應回傳 {"version":"..."}
   ```

注意事項：
- 本專案**不需要**設定 `OLLAMA_HOST=0.0.0.0`。我的開發機因為另有用途設成 `0.0.0.0:11434`，所以 `localhost` 一定通；
  若使用預設的 `127.0.0.1` 綁定，mirrored 模式理論上也通，**但我沒有實測（未驗證）**。
- 若 `curl` 失敗，先看第 7 節疑難排解。
- 在 PowerShell 內 `ollama` 指令若找不到，使用完整路徑
  `%LOCALAPPDATA%\Programs\Ollama\ollama.exe`。

### 2.5 在 WSL 安裝 uv 與專案相依套件

專案放在 WSL 檔案系統內（例如 `~/projects/live-subtitle`）。

```bash
# 1) 安裝 uv（官方安裝腳本，裝到 ~/.local/bin，不需 sudo）
curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"     # 建議寫進 ~/.bashrc
uv --version

# 2) 取得專案後，安裝相依套件（依 uv.lock，版本固定）
cd ~/projects/live-subtitle
uv sync
```

說明：
- `curl | sh` 會執行遠端腳本。若有供應鏈疑慮，可先下載檢視腳本內容再執行，
  或改用其他官方安裝方式（見 uv 文件）。
- WSL 內**不需要** sudo、不需要系統層級的 ffmpeg 或 Python venv 套件：
  ffmpeg 由 `imageio-ffmpeg`（pip）提供，CUDA 執行庫由 `nvidia-cublas-cu12`、`nvidia-cudnn-cu12`（pip）提供。
- `faster-whisper` 與 `av` 的版本有相依性問題：`pyproject.toml` 已把 `av` 限制在 `>=14,<16`，
  **請勿隨意升級**，否則會出現 `open() got an unexpected keyword argument 'metadata_errors'`。

### 2.6 第一次執行（會下載模型）

第一次辨識時，`faster-whisper` 會從 HuggingFace 下載 `large-v3`（約 3GB，
放在 `~/.cache/huggingface`）。我當時從下載到載入約花 **150 秒**，之後載入只要約 4 秒。
請先確認網路與磁碟空間（建議保留 10GB 以上）。

### 2.7 懸浮字幕程式（Windows，自動建置）

懸浮字幕是一個小型 WPF 程式，用 Windows 內建的 .NET Framework 編譯器建置，
**不需要安裝 Visual Studio、.NET SDK 或 Python**。

`start.sh` 偵測不到 `overlay.exe` 時會自動建置。也可手動：

```bash
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w overlay/build.ps1)"
```

輸出位置：`%LOCALAPPDATA%\LiveSubtitle\overlay.exe`。
原始碼是 `overlay/Overlay.cs`，約 300 行，可自行檢視。

---

## 3. 使用方式

```bash
cd ~/projects/live-subtitle
./start.sh "https://www.youtube.com/watch?v=XXXXXXXXXXX"
```

會同時：
1. 啟動懸浮字幕（Windows 系統匣出現圖示）
2. 啟動翻譯管線（終端機顯示每句的日文、譯文與耗時）

按 **Ctrl+C** 會一併關閉兩者。

接著在瀏覽器開啟同一個直播觀看即可。**字幕來自程式自己抓的串流，不是瀏覽器播放的聲音**，
所以暫停、跳轉影片不會影響字幕，字幕會跟著直播的「最新進度」走（與你畫面的同步性見第 6 節）。

### 3.1 調整字幕位置與大小

系統匣圖示 **雙擊**（或右鍵 → `Unlock to move / resize`）：

| 操作 | 效果 |
|---|---|
| 拖曳 | 移動 |
| 滾輪 | 調字體大小 |
| Shift + 滾輪 | 調寬度 |
| 再雙擊圖示（或 `Lock`） | 鎖定並存檔，之後滑鼠可穿透字幕 |

- 設定存於 `%LOCALAPPDATA%\LiveSubtitle\layout.txt`
- 右鍵選單：`Show original (Japanese)` 開關日文原文、`Reset position` 還原預設、`Exit` 結束
- 解鎖期間會暫停顯示新字幕，鎖定後恢復。
- 命令列參數（直接執行 `overlay.exe`）：`--font 36`、`--width 0.8`、`--bottom 70`、`--url http://localhost:8765/events`

### 3.2 只開瀏覽器字幕頁（備用）

不想用懸浮視窗時，管線啟動後可開 `http://localhost:8765/`。
可加參數：`?ja=0` 隱藏日文。這個頁面也能當 OBS 的「瀏覽器來源」（我沒有在 OBS 內實測，未驗證）。

### 3.3 只跑單一環節（除錯與評估用）

```bash
# 翻譯模型 A/B 比較（讀 eval/ja_samples.txt）
uv run python eval/compare.py translategemma:4b
uv run python eval/compare.py --enhanced translategemma:4b   # 帶直播背景提示與術語表

# 離線管線：wav -> 雙語 SRT
uv run python src/offline.py eval/audio/live_sample.wav

# 只測語音辨識
uv run python eval/stt_test.py eval/audio/live_sample.wav large-v3 cuda
```

---

## 4. 設定（`config.toml`）

| 區段 | 重要參數 | 說明 |
|---|---|---|
| `[ollama]` | `host`、`translate_model`、`keep_alive` | `keep_alive = "30m"` 表示翻譯模型閒置 30 分鐘後才卸載，期間占用約 3GB 顯存 |
| `[translate]` | `target_lang`、`temperature`、`max_tokens` | 目標語言預設 `Traditional Chinese (Taiwan)` |
| `[stt]` | `model`、`compute_type`、`beam_size` | 顯存不足可改 `medium` / `small`（準確度會下降） |
| `[filter]` | `blocklist`、`max_no_speech_prob`… | 幻覺過濾（例如結尾常被誤生成的「ご視聴ありがとうございました」） |
| `[live]` | `end_silence_sec`、`max_segment_sec`、`port` | 見下方延遲說明 |

**延遲與斷句的取捨**：`end_silence_sec`（預設 0.6）越小字幕越快，但句子容易被切碎；越大越完整但更慢。
`max_segment_sec`（預設 10）是長句強制切斷點。

### 術語表

`glossary/default.txt`，格式為一行一筆：

```text
ボス = 頭目（遊戲 Boss）
スパチャ = Super Chat（贊助留言）
```

只有「原文中出現」的詞會被帶入提示詞，因此術語表可以放心加長。
針對特定頻道的角色名、遊戲用語，加在這裡能直接改善誤譯。

---

## 5. 專案結構

```text
live-subtitle/
├─ start.sh               一鍵啟動
├─ config.toml            全部設定
├─ pyproject.toml / uv.lock   相依套件（版本鎖定）
├─ src/
│  ├─ live.py             即時管線（主程式）
│  ├─ stt.py              faster-whisper 包裝（含 CUDA 庫預載）
│  ├─ filters.py          幻覺過濾
│  ├─ translate.py        Ollama 翻譯、術語表、重複偵測
│  ├─ server.py           SSE 推送（只用標準函式庫）
│  └─ offline.py          離線管線：wav → SRT
├─ overlay/
│  ├─ Overlay.cs          懸浮字幕（Windows，WPF）
│  └─ build.ps1           用內建 csc.exe 建置
├─ web/overlay.html       瀏覽器版字幕頁
├─ glossary/              術語表
├─ eval/                  評估腳本與測試句
└─ logs/                  每次執行的 JSONL 記錄與評估結果
```

每次即時執行會寫入 `logs/live-<時間>.jsonl`，每行包含日文、譯文、片段長度、STT／翻譯耗時，
可用來事後檢查延遲與品質。

---

## 6. 實測效能（單一測試直播、約 1～2 分鐘）

| 項目 | 結果 |
|---|---|
| STT（large-v3，GPU） | 90 秒音訊轉錄 2.9 秒；單句約 0.2～0.6 秒 |
| 翻譯（translategemma:4b） | 約 0.07～0.27 秒／句（含術語與提示詞） |
| 句尾後處理合計 | 約 0.25～0.9 秒 |
| 體感延遲 | 句尾後約 1.5～2 秒（含 0.6 秒靜音判定與輪詢） |
| 與畫面同步 | 使用者回報「可接受」，**未做量測** |

**樣本很小**：只有一個直播、數分鐘。不代表其他主播、遊戲、歌回、多人對話的表現。

---

## 7. 疑難排解

| 症狀 | 原因與處理 |
|---|---|
| `curl localhost:11434` 在 WSL 不通 | 確認 `.wslconfig` 有 `networkingMode=mirrored` 並已 `wsl --shutdown`；確認 Ollama 正在執行（系統匣）；Windows 防火牆是否擋住 |
| `Library libcublas.so.12 is not found` | 套件沒裝齊，執行 `uv sync`；程式會自動預載 pip 版 CUDA 庫，**不需要**設 `LD_LIBRARY_PATH` |
| `open() got an unexpected keyword argument 'metadata_errors'` | `av` 版本過新，保持 `uv.lock` 的版本（`av>=14,<16`） |
| 啟動後很久沒反應 | 第一次在下載 Whisper 模型（約 3GB）。注意：不要把輸出接 `tail`，會看不到進度 |
| 字幕完全不出現 | ① 看終端機有沒有輸出句子；② 看 `%LOCALAPPDATA%\LiveSubtitle\overlay.log` 是否有 `recv`；③ 系統匣有沒有圖示；④ 是否處於「解鎖」模式（解鎖時不顯示新字幕） |
| 字幕位置跑到畫面外／多螢幕問題 | 系統匣選 `Reset position`。我只在單一螢幕測過，多螢幕行為未驗證 |
| 顯存不足、變慢 | 同時載入太多模型。`ollama ps` 查看，`ollama stop <模型>` 卸載；玩遊戲前先停止翻譯 |
| 翻譯結果出現簡體字、英文或亂碼 | 先確認用的是 `translategemma:4b`；`qwen2.5:7b` 在測試中會混入英文與日文假名，不建議替代 |
| 直播網址失效 | 串流位址會過期，目前**沒有自動更新**，重新執行 `start.sh` |
| 終端機沒有字幕但 GPU 很忙 | 可能正在辨識遊戲音樂或環境音；檢查 `drop[...]` 訊息是否被過濾器丟棄 |

> 開發時遇過的陷阱（供後續維護者參考）：用 `pkill -f <字串>` 會比對到呼叫它的 shell 自己而把自己殺掉，
> 請改用 PID 或精確的程序名。

---

## 8. 已知限制

1. **穩定性未驗證**：只跑過數分鐘。HLS 位址過期、斷線、ffmpeg 異常結束後都不會自動恢復。
2. **混入遊戲角色台詞**：音訊是整個直播的混音，遊戲內角色語音與主播聲音無法區分，字幕會一起翻譯。
3. **STT 誤聽會直接傳到翻譯**：專有名詞、罕見詞、關西腔、音樂背景下容易聽錯；翻譯模型不知道原文錯了。
4. **翻譯偶爾偏離原意或過度擴寫**：例如口語助詞被省略、情緒詞被誤譯。已加入短句限制、重複偵測，但沒有消除。
5. **語氣偏口語化可能過頭**：提示詞要求「口語」，部分正式場合（新聞、訪談）可能不合適。
6. **只支援日文 → 繁體中文**：語言目前寫在 `config.toml` 與提示詞中。
7. **沒有說話者區分**、**沒有歌聲處理**（歌回的歌詞辨識與翻譯品質未測）。
8. **只在一台機器、一個直播上測試**，多螢幕、其他 GPU、其他 Windows 版本未驗證。
9. **授權**：模型各有授權（Whisper、Gemma 等），使用前請自行確認條款。

---

## 9. 後續優化目標（Roadmap）

依建議優先順序：

### P0：先確認「能長時間用」
- [ ] 30 分鐘以上穩定性測試；記錄每句 `lag` 是否逐漸增大（判斷是否追不上直播）
- [ ] ffmpeg／串流中斷自動重連；HLS 位址過期時重新向 yt-dlp 取得
- [ ] 啟動前檢查並給出明確錯誤：Ollama 沒開、模型未下載、網址不是直播、顯存不足
- [ ] 處理「STT 跟不上」：積壓過多時丟棄最舊的片段，而不是越拖越慢

### P1：提升品質
- [ ] 建立固定的評估集（多位主播、遊戲／雜談／歌回／多人），人工標註，之後每次改動都能比較
- [ ] 針對頻道的術語表（角色名、遊戲用語、主播口頭禪），支援依頻道自動載入
- [ ] 比較 VAD 參數、`large-v3` 與日文蒸餾版 Whisper（如 `kotoba-whisper`）的準確度與延遲
- [ ] 比較翻譯模型：`translategemma:12b`、`plamo-2-translate` 等（需注意顯存）
- [ ] 重新評估「帶前文上下文」：初版會造成前句譯文洩漏、虛構補句，已預設關閉；可嘗試更安全的作法
- [ ] STT 後處理：用術語表做發音相近詞的校正
- [ ] 過濾遊戲內台詞／BGM（若能取得獨立音軌或做聲紋區分）

### P2：使用體驗
- [ ] Windows 系統音訊擷取（WASAPI loopback），不限 YouTube，可用於任意影片或會議
- [ ] 與影片時間對齊（手動延遲偏移，讓字幕與畫面同步）
- [ ] 字幕樣式設定（顏色、描邊、雙語排版）、快速鍵
- [ ] 輸出雙語 SRT 記錄，方便事後回看
- [ ] 把懸浮字幕與管線包成單一入口／安裝程式（目前需開 WSL 終端機）

### P3：架構與安全
- [ ] 全部原始碼與 `uv.lock` 納入版本控制（目前尚未使用 git）
- [ ] 可選：整個管線改在 Windows 原生執行，不依賴 WSL
- [ ] 支援其他語言組合（英→中、韓→中）
- [ ] 與 Open WebUI／個人 Agent 整合（例如事後摘要直播內容）

---

## 10. 清理與移除

| 想移除 | 做法 |
|---|---|
| 專案 | 刪除專案資料夾（其 `.venv` 一起消失） |
| 懸浮字幕 | 刪除 `%LOCALAPPDATA%\LiveSubtitle\` |
| Whisper 模型（約 3GB） | 刪除 `~/.cache/huggingface/hub/models--Systran--faster-whisper-large-v3` |
| uv 與其快取 | 刪除 `~/.local/bin/uv*` 與 `~/.cache/uv/` |
| 翻譯模型 | `ollama rm translategemma:4b` |
