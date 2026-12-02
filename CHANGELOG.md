# 更新紀錄

## 1.25.0 — 2026-12-02（P4：沒有卡片的角色也能選圖）

- **探索用的格可以選圖、進頁面**（決策 D30，取代 D2 的「不進 picks」）：出圖分頁不再停用縮圖，改成標「探索用：還沒有 ○○ 的卡片」並說明「外觀是猜的，補上卡片後會列成過期」；頁面分頁每頁標「探索用：第 N 格 ○○ 還沒有卡片」（`GET /api/chapter/pages` 每頁多 `explore`）。
- **選圖紀錄記下當時沒有卡片**：`picks/chNNN.json` 每格多選填的 `explore`（角色 id 清單；沒有缺卡就不寫，舊的 picks 不用改）。換圖時記「現在還是探索用的」＋「這一格出圖時指紋檔記的探索用角色」；只調裁切保留；重畫蓋掉選中的那張時更新成這次的狀態（`workspace.pick_explore`、`refresh_pick_explore`）。`tools/pages.py --pick` 同一套。
- **補上卡片後自動過期**：`stale.chapter` 把指紋檔與選圖紀錄的 `explore` 合起來，現在補上卡片、標成臨時角色、對應到卡片或從這一格拿掉，就列成過期，理由「角色「○○」補上卡片了（當初是探索用，外觀是猜的）」；不再重複列「新增到這一格」「分鏡或台詞改了」。探索用的格也照樣比對其他指紋（以前整格跳過）；出圖時有卡、後來卡片不見，理由寫「卡片不見了」。`compile` 的 job 多 `cast`（分鏡 id → 指紋的鍵）。補記指紋（`stale.backfill`）也補探索用的格。`GET /api/chapter/panels` 每格多 `stale_reasons`，出圖分頁列在「過期」標示下面。
- **輸出時提醒、不阻擋**：輸出頁面的任務、`tools/pages.py`、下載 PDF／CBZ（`export.chapter_pages` 的警告）都提醒「有 N 格用的是沒有卡片的角色（○○；第 1 頁第 3 格）：外觀是猜的，補上卡片後這幾格會列成過期」（`stale.explore_panels`、`explore_warning`、`export.explore_note`）。
- **順手修**：`tests/test_panel_prompt.py::test_api_reads_and_saves_panel_prompts` 沒固定設定，`config.json` 的預設 profile 是 anima 時會失敗（P3 之後 API 回 Anima 格式）；改成 monkeypatch 成 MOSS 的設定。
- **測試**：`tests/test_p4_explore_pick.py`（18 項：job 的 `cast`、picks 的 `explore` 驗證、探索用的格能選圖並記錄、只調裁切保留、選缺卡時畫的舊圖也記、沒改就不過期、補卡過期且不重複列理由、只有選圖紀錄也會過期、標臨時角色與移出、探索用的格照樣比對畫風、卡片不見、重畫蓋掉選中的那張後過期消失、補記指紋、輸出提醒與只看某幾頁、下載照樣成功、組版照樣成功、API、介面接線）。`tests/test_look.py` 的探索用測試改名與說明。`python -m pytest tests` → **823 passed、3 skipped**（雲端，用預設 anima 的 `config.json`）。瀏覽器（Playwright＋Chrome，真的 `run.py`）：缺卡的格選圖 → 輸出頁面（標示＋提醒）→ 補卡 → 列成過期，沒有 JS 錯誤（`docs/qa/P4.md`）。
- **要同步 t2vn**：`t2c/compile.py`、`compose.py`、`stale.py`、`workspace.py`、`render.py`、`export.py`、`check.py` 是核心，提交後跑 `tools/sync_t2c.py`。t2vn 的出圖分頁要拿掉探索用的選圖鎖（backlog 最後第二列）。

## 1.24.0 — 2026-12-02（P3：Anima 專用的提示詞格式）

- **Anima 不再收 MOSS 的 JSON**：出圖 profile 是 Anima 時，送出的正向提示詞改成「標籤＋自然語言」（`t2c/promptfmt.py`，核心，只用標準函式庫）：
  1. 前綴標籤＋人數標籤：`masterpiece, best quality, score_7, safe, monochrome, greyscale, manga, screentone, 1girl, 1boy.`（沒有人＝`no humans`）
  2. 整格描述（和 MOSS 的 `summary.caption` 同一段）
  3. 每個角色一行：`Left side of the image: 1girl, <外觀>, <服裝>. <姿勢>. Facial expression: <表情>.`——位置由比例框中心換算成左／中／右、上／下；外觀與服裝**逐字**取自視覺聖經（和 MOSS 同一套按鏡頭選段，規則 3）
  4. 物件與（`sfx_mode: moss` 時的）狀聲詞各一行
  `compile_panel` 產生 MOSS doc 時多記 `subjects`（比例框＋外觀段原文）與 `caption`；`compile.apply_format(job, profile)` 依 profile 換格式（可以來回換）。出圖（`render.render_jobs`、定裝圖 `bible`、`tools/panels.py`）、出圖分頁、過期清單、補記指紋都走它。
- **profile 新欄位**（`config.json` 的 `comfy.profiles.<名稱>`）：`prompt_format`（`auto`／`moss`／`anima`，預設 `auto`＝跟著 `kind`）、`anima_tags`（Anima 的前綴標籤，留空＝上面那串）。格式是 anima 而 `negative` 留空時，用 Anima 的預設負向 `worst quality, low quality, score_1, score_2, score_3, artist name`（專案的 `negative` 仍然優先）。設定檢查擋不認得的 `prompt_format`、非字串的 `anima_tags`。
- **設定頁**（ComfyUI 出圖 → 每組 profile 卡）：「提示詞格式」下拉與一行說明；格式是 anima 時多「Anima 前綴標籤」（有標籤補全，畫師寫 `@名字`），negative 的 placeholder 顯示 Anima 的預設負向。預設值由 `GET /api/settings` 的 `prompt_formats` 給。
- **出圖分頁的提示詞區塊**：顯示轉換後、真的會送出的內容，上面一行多「格式：MOSS 的 JSON／Anima 的標籤＋句子」；「追加：正向」在 Anima 是另起一行接在最後；整段取代照原文送出（只有 MOSS 在不是 JSON 時提醒）。拿掉 1.23.0 的「Anima 收到 JSON」提醒。`GET／POST /api/chapter/panel_prompt` 多回 `format`。
- **過期**：出圖指紋多 `format`（MOSS 是空字串，舊指紋沒有這個鍵也一樣 → **MOSS 畫的圖不受影響**；Anima 是 `anima|<前綴標籤指紋>` → **1.23.0 以前用 Anima 畫的圖會列成過期**，理由「提示詞格式換了（MOSS 的 JSON → Anima 的標籤＋句子）」；改前綴標籤也會過期）。過期清單（出圖分頁、聖經頁的過期清單、只重畫過期格）用這部作品的 profile 比對；`stale.chapter`／`project_chapters`／`backfill` 多 `profile` 參數，`tools/fingerprints.py` 多 `--profile`、`--config`。
- **順手修**：`tools/panels.py` 出圖時的負向改用 `final_negative()`（1.23.0 漏了，命令列出圖不會套格子的 `negative_add`／`negative_replace`）。
- **決策 D29**；計畫加 P3。
- **測試**：`tests/test_prompt_format.py`（35 項：格式選擇、profile 預設負向與欄位檢查、Anima 內容的形狀、外觀逐字、沒有人、位置換算、人數標籤、自訂前綴與 @畫師、追加與取代、換回 MOSS 一字不差、MOSS 預設不變、工作檔不存提示詞全文、Anima 舊圖過期而 MOSS 不過期、前綴標籤改了會過期、補記指紋記格式、出圖真的送出 Anima 文字與預設負向、API 顯示轉換後的內容、出圖分頁與過期清單照專案的 profile、設定頁預設值、介面接線、核心只用標準函式庫）。`python -m pytest tests` → **806 passed、2 skipped**（雲端；範例的 Anima 圖這次有帶上，所以少一個 skip）。瀏覽器（Playwright，真的 `app.py`）：Anima profile 的提示詞區塊顯示標籤＋句子、MOSS 顯示 JSON、Anima 舊圖標「過期」、設定頁改前綴標籤與格式再存檔，沒有 JS 錯誤。
- **要同步 t2vn**：`t2c/promptfmt.py`（新檔）、`compile.py`、`comfy.py`、`render.py`、`stale.py`、`settings.py`、`bible.py` 是核心，提交後跑 `tools/sync_t2c.py`。t2vn 自己的出圖呼叫若不經過 `render.render_jobs`，要在它的對話補 `compile.apply_format`。

## 1.23.0 — 2026-12-02（出圖分頁：看得到、改得了每一格的提示詞；按鈕簡化成「畫到 N 張／再加 N 張」）

- **每一格的提示詞**（`web/static/panels.js`）：出圖分頁每格卡片底下多一個「提示詞」區塊——**用目前選的 profile 實際會送給 ComfyUI 的**正向（MOSS 的 JSON 排版顯示）與負向提示詞（唯讀）；「追加：正向」「追加：負向」接在自動產生的後面；「整段取代（進階）」可以整段改寫（「複製自動產生的」當起點）。「存這一格的提示詞」寫進分鏡那一格的新欄位 `prompt`（`add`、`negative_add`、`replace`、`negative_replace`），之後「畫到」「再加」都用新的；「還原成自動產生的」清掉。有修改的格標「已手動修改」。
- **改了提示詞會列成過期**：出圖指紋多 `prompt_edit`、`negative` 兩個鍵（沒改是空字串，舊的指紋沒有這兩個鍵也當空字串，**舊圖不會因為升級變過期**）；過期原因寫「這一格的提示詞手動改了」「這一格的負向提示詞手動改了」。
- **核心**（`t2c/compile.py`）：`prompt_edit()` 檢查欄位（只收四個鍵、值要是文字，錯了是編譯錯誤）；`add` 接在 `summary.caption` 後面，JSON 結構與角色框不變；`replace` 原樣送出、優先於 `add`；job 多 `auto_prompt`（自動產生的那份）與 `prompt_edit`。`final_negative()`：專案的 `negative`（沒有就用 profile 的）再套 `negative_add`／`negative_replace`，出圖（`t2c/render.py`）和介面顯示用同一個函式。改編流程的 LLM 不能寫 `prompt`（`adapt.PANEL_FIELDS` 沒有它）。
- **API**：`GET／POST /api/chapter/panel_prompt`（實際送出的、自動產生的、手動修改、尺寸、seed、提醒；整段取代不是 JSON 而 profile 是 MOSS 時提醒）；`/api/chapter/panels` 每格多 `prompt_edit`。
- **出圖按鈕只剩兩種**：「**畫到 N 張**」（固定的前 N 個 seed，已經有的跳過；以前叫「補這一格／補第 N 頁」）與「**再加 N 張**」（一定多畫新的；以前叫「加畫一張／各加畫 N 張」）。整章按鈕改名「整章出圖（每格畫到候選張數）」；格子卡片拿掉重複的「補這一頁」。行為沒變，只是名字對上實際做的事。
- **發現**：Anima profile 收到的是和 MOSS 一樣的 JSON 原文（`comfy.prepare` 直接塞進文字框），提示詞區塊會提醒；要不要改成 Anima 的寫法，看過實際送出的內容再決定。
- **計畫**：V2 參考圖探勘、V5 參考圖落地取消（使用者 12-02：意義不大，決策 D28）。
- **測試**：`tests/test_panel_prompt.py`（14 項：追加、取代、負向基底退回 profile、錯誤欄位、空白忽略、改了變過期、舊指紋不變過期、出圖真的送出改過的、LLM 不能寫、API 讀寫清空與錯誤、介面接線）；`tests/test_ui.py` 的出圖分頁測試改成新按鈕名稱並確認舊名稱拿掉了。`python -m pytest tests` → **770 passed、3 skipped**（雲端）。瀏覽器實際走過：展開提示詞 → 追加正負向 → 存 → 標「已手動修改」與「過期」、送出的內容對 → 還原，沒有 JS 錯誤。

## 1.22.1 — 2026-12-02（R2：提示詞與介面文件；順手修正翻頁的奇偶）

- **修：改編規劃把翻頁的奇偶寫反了**（`t2c/prompts.py` 規則 3）。右翻（右綴じ）的書第 1 頁是左頁，之後右頁是偶數頁、左頁是奇數頁，所以**翻頁前是奇數頁（左頁）**、翻頁後是偶數頁（右頁）。1.17.0–1.22.0 的提示詞寫成「偶數頁是左頁（翻頁前）」，和頁面分頁的雙頁攤開預覽相反（預覽一直是對的）。一併改正 `t2c/data/pages.json` 的 `turn` 說明、版型庫的翻頁標籤（`web/static/layouts.js`：翻頁前＝奇數頁・左頁）與 `docs/02_資料格式.md`。新測試 `tests/test_page_parity.py` 檢查這四處一致（舊文字會失敗）。模板的 `turn` 值本身沒變（`2hb` 仍是 before，`1`、`3c`、`4b` 仍是 after），只是提示詞告訴模型的頁碼對了。
- **`docs/04_提示詞設計.md`**：補 1.17.0 的分鏡文法（第 9 節：めくり與 `hook`、格數與大小格對比、動作斜格額度、景別變化與右→左流向、格子形狀配構圖；`bg`／`border`／`effect` 不讓模型產生）、模板清單的 `mood`／`turn` 標籤（第 4 節）、節奏健檢 `check_pacing()` 的四種提醒（第 3 節）。
- **`docs/05_介面設計.md` 重寫**：照 1.16–1.22 的介面——左欄四段與漫畫六項（D24）、專案頁三個子分頁（總覽／畫風與出圖／嵌字與字型，含組版後處理、專案 LoRA）、章節頁的分頁順序、分鏡換頁與回憶黑底／效果線／無框出血、出圖分頁（出圖設定卡、候選張數、看圖校對）、嵌字分頁（臉框自動偵測）、頁面與輸出（雙頁攤開、ZIP）、分鏡版型庫、設定頁四個分頁（含「模型」）；API 表補齊（65 個路徑全部列出，依用途分組）。舊版原樣保存在 `docs/archive/2026-12-02_1.22.0/`。
- **要同步 t2vn**：`t2c/prompts.py`、`t2c/data/pages.json` 是核心，提交後跑 `tools/sync_t2c.py`。
- `python -m pytest tests` → **756 passed、3 skipped**（雲端）。

## 1.22.0 — 2026-12-01（F7：模型設定與下載，照 Novel Studio 的 llama_hub）

- **設定頁多一個「模型」分頁**（`web/static/settings.js`）：
  - **推薦模型**：名稱、用途、顯示卡等級與記憶體、大小、狀態（未下載／下載一半 N MB／已下載／臉框偵測使用中）；「下載」「續傳」「停止」「刪除」「設為臉框模型」。下載中那一列有進度條與「x／y MB」。先放兩個臉框偵測模型：deepghs/anime_face_detection 的 **v1.4 s**（44.6 MB，F1 0.95，推薦）與 **v1.4 n**（12.1 MB，F1 0.94），都是 CPU 執行、不佔顯示記憶體。
  - **臉框偵測（嵌字避開臉）**：現在用哪個檔、onnxruntime 有沒有裝、門檻。
  - **模型資料夾**：下載到哪（`models.dir`，留空＝工具資料夾的 `models/`）、另外掃描哪些資料夾（`models.extra_dirs`，只列出、不下載）；說明怎麼和 Novel Studio、t2vn 共用。
  - **自訂模型（掃描到的）**：模型資料夾與掃描資料夾裡不在推薦清單的 `.onnx`／`.gguf`／`.safetensors`（往下三層，最多 500 個；`.part` 標「下載一半」）；`.onnx` 可以「設為臉框模型」。
- **下載**（`t2c/modelhub.py`，核心，只用標準函式庫）：先寫「檔名.part」，停止或斷線後再按一次用 HTTP `Range` 從斷點接著抓；伺服器不支援續傳（回 200）就從頭來；`.part` 其實已經完整（回 416）就直接換名；抓完檢查大小（不完整保留 `.part`、小於 `min_bytes` 刪掉重來），對了才換成正式檔名。刪除連 `.part` 一起刪，空掉的子資料夾一起清。
- **下載有自己的任務佇列**（`server/common.model_runner`，端點 `/api/model_jobs/…`）：下載幾 GB 的模型時不會擋住出圖與 LLM；同一個模型不會重複下載（409），下載中不能刪（409）。API：`GET /api/models`、`POST /api/models/download`、`/api/models/delete`、`/api/models/use`（`model_id` 或自訂 `.onnx` 的 `path`，寫進 `config.json` 的 `qa`）。
- **臉框偵測改用模型資料夾**（`t2c_extra/face_detect.settings_of`）：`qa.face_model` **留空**＝模型資料夾裡 `qa.face_variant` 的位置（v1.4 s 沿用 `anime_face/model.onnx`，其他是 `anime_face/<variant>/model.onnx`）；有填照舊（相對路徑以工具資料夾為準）。門檻沒填時用那個 variant 的模型卡值。舊設定與已經下載的模型不用改。`face_detect.py` 仍然不 import `t2c`（t2vn 的 `sync_t2c` 單獨複製它），規則另寫一份，測試檢查兩邊一致。找不到模型時的提示改成「到設定 → 模型下載」。
- **設定**：`config.json` 多 `models` 區塊（`dir`、`extra_dirs`，介面可寫）；`config.example.json` 的 `qa.face_model` 改成空字串。`tools/qa_faces.py --download` 也改走 `modelhub`（會續傳、印進度）。
- **和 Novel Studio、t2vn 共用模型資料夾**：評估與建議見決策 D27（Novel Studio 的資料夾固定在 `E:\novel-studio\models`，所以要共用就把這裡的 `models.dir` 指過去）。這一版不動另外兩個專案。
- **測試**：`tests/test_modelhub.py`（16 項，用本機的 `http.server` 當假下載站：斷線後續傳且真的送了 `Range`、伺服器不支援續傳、416 完整檔、大小不對、HTTP 錯誤、停止後續傳、推薦清單狀態與刪除、掃描、`face_detect` 規則和推薦清單一致、`models` 設定檢查；API 的下載→設為臉框模型→刪除、停止→續傳、409、錯誤回報、介面接線）。`python -m pytest tests` → **753 passed、3 skipped**（雲端）。另在雲端開伺服器用瀏覽器實際走過：下載 → 停止（顯示「下載一半」）→ 續傳 → 設為臉框模型 → 刪除，沒有 JS 錯誤。

## 1.21.0 — 2026-12-01（V6b：看圖校對＋候選排序）

- **看圖校對**（`t2c/vision.py`，核心，只用標準函式庫與 Pillow）：每張候選圖量**彩色殘留**（Pillow，RGB 最大減最小 > 32 的像素比例，不需要模型）；有指定看圖模型時再問**人數、多出的字、同一人畫兩次**（走 `t2c/llm.py` 的 OpenAI 相容路徑，文字＋`image_url` 的多段內容；圖縮到長邊 768 px 的 JPEG；`temperature 0`、JSON 模式、Qwen3 關思考）。看圖模型某一張失敗時記下來、繼續下一張，下次重試。
- **看圖模型用 `stage_providers.qa` 指定**，不退回 `default_provider`（DeepSeek 看不了圖）；沒指定時只做彩色檢查。設定頁的階段下拉多一個 `qa`（「看圖校對」），環境卡的「用在」會列出來。本機看圖模型：校對開始時請 ComfyUI 卸下模型（出圖時照舊會問 llama-server 還開著）。
- **Gemini 也能看圖**：`llm.py` 把 OpenAI 的多段內容轉成 Gemini 的 `inline_data`；token 估算不再把 base64 當文字算（一張圖估 1024）。
- **結果寫在 `build/qa/chNNN.json` 每張圖的 `review`**（自己帶圖檔指紋，和 V6a 的 `faces` 分開）。只記「看到什麼」；分數在讀取時由分鏡與專案設定算（`qa.review_score`）：人數差 1 扣 35、差 2 以上扣 50、多出文字 30、同一人兩次 15、彩色殘留 25；組版會再轉黑白（`gray`、`finish`）時彩色只提醒。`qa.rank`／`qa.best` 排序。決策 D25。
- **出圖頁**：上方多一列「看圖校對」（用哪個模型、已校對幾張、「校對選定的圖」「校對全部候選」「只做彩色檢查」）；縮圖下面標分數（綠／黃／紅）與問題；「依校對分數排序」（預設開）；篩選「只看有問題」（選定或暫用的那張有問題）；「未選圖先選最高分」（沒校對過的照舊選第 1 張）。API：`POST /api/task/qa_review`（`picks_only`、`force`、`color_only`）、`GET /api/qa/status` 多 `review`、`GET /api/chapter/panels` 的每個候選多 `qa`（`vision.attach_scores`，t2vn 也能用）。
- **命令列 `tools/qa_panels.py`**：`<專案> <章> [--picks] [--force] [--color-only]`；`--template labels.json` 產生人工標記檔、`--eval labels.json` 算抓到率與誤報率（列出漏掉與誤報的檔名）。
- **設定**：`config.example.json` 的 `stage_providers.qa`、`qa.color_threshold`（0.01）、`qa.vision_max_side`（768）。
- **測試**：`tests/test_qa_review.py`（19 項，含假的 OpenAI 相容看圖伺服器：收到的是 JPEG data URL、縮到指定大小、串流回答；失敗重試；只做彩色再補看圖；API 與出圖頁接線）。`python -m pytest tests` → **738 passed、2 skipped**（雲端）。**真的 Qwen3-VL 準不準還沒驗**：要你在實機跑一章、用 `--template`／`--eval` 量。

## 1.20.0 — 2026-12-01（V6a：臉框自動偵測，嵌字優先避開真正的臉）

- **選用的動漫臉框偵測**（`t2c_extra/face_detect.py`，需要 `pip install onnxruntime numpy`）：deepghs/anime_face_detection 的 YOLOv8 ONNX 模型（MIT），CPU 執行；等比縮放補灰、解碼 `(1, 5, N)`／`(1, N, 5)` 兩種輸出、NMS、換回原圖比例。`tools/qa_faces.py`：`--download` 下載模型、`<專案> <章> [--picks] [--force]` 偵測。選用依賴不進 `t2c/`。
- **結果檔 `build/qa/chNNN.json`**（`t2c/qa.py`，標準函式庫）：每張圖的臉框（比例，相對於生成的圖）＋圖檔指紋；圖重畫後舊結果自動失效。`qa.detect_chapter()` 整章偵測，偵測過、圖沒換的略過。
- **嵌字的臉框優先順序**：手動標的 ＞ 偵測到的 ＞ 從角色框推估。`plan` 每格多 `faces_source`。偵測過但角色框裡沒有臉（背影）時，說話者的尾巴照推估的位置指，但不避開推估的臉。
- **介面**：嵌字分頁上方「臉框自動偵測」列（已偵測幾張、「偵測選定的圖」「偵測全部候選」）；偵測到的臉框畫藍色實線。沒裝套件或沒模型時只顯示原因。API：`GET /api/qa/status`、`POST /api/task/qa_faces`。
- **設定**：`config.json` 多 `qa` 區塊（`face_model`、`face_variant`、`face_threshold`、`face_iou`），`config.example.json` 有範例；`models/` 加進 `.gitignore`。
- **測試**：`tests/test_qa_faces.py`（15 項，含用 `onnx` 做一個小模型走真的 `InferenceSession`；沒裝 `numpy`／`onnxruntime`／`onnx` 的會略過）。`python -m pytest tests` → **719 passed、2 skipped**（雲端）。**真模型的準確度還沒驗**：要在你的電腦下載模型、跑一章，看臉框準不準。

## 1.19.1 — 2026-12-01（R1：補回回歸測試，順手修掉測試抓到的三個退步）

- **補回 5 個測試檔**（原本只在 `E:\dev\text2comics`）：`test_v1f.py`、`test_v1g.py`、`test_v3_slant.py`、`test_fingerprints.py`、`test_render_candidates.py`（`test_static_cache.py` 在 1.19.0 已補）。依 1.17 之後的版型調整：斜格多了 `3s`、`4d` 改名改形狀、每個模板都有 `mood`、間距分 `gutter_x_px`／`gutter_y_px`、候選張數改成 1–12 嚴格檢查。
- **修：斜格白邊比段間距還寬**（`t2c/layout.panel_poly_px`）：1.17 把間距分成 x／y 後，斜邊用 cos／sin 線性加權，`2d` 的斜白邊算出 37px，比段間距 34px 還寬。改成 cos²／sin² 加權，一定落在格間距與段間距之間（`2d` 變 33px）。**直角頁完全不受影響**：新測試保證直角頁不走多邊形路徑，且 `5a` 組版結果和 1.19.0 逐位元相同。
- **修：分鏡框編輯器的斜格灰罩不見了**（`web/static/storyboard.js`、`app.css`）：1.17 改分鏡頁時漏掉 `cutArea()`；斜格那一格的框編輯器又會把組版時裁掉的部分蓋上灰色，擺角色時看得到哪裡會被切掉。
- **補回：`tools/fingerprints.py`**（補記出圖指紋；舊專案要「過期格」清單有效時跑一次）。
- **分鏡 `vocab.templates` 每個模板都帶 `shapes`（直角是 `null`）、`mood`、`turn`**，前端不用再猜欄位在不在。
- **出圖頁**：`GET /api/chapter/panels` 多回 `candidates`（`project.yaml` 的值，夾到 1–12），候選張數欄位的提示改成「專案設定（3）」。
- **確認**：改編規劃的模板清單用 `project.pages()`，自訂版型（含 `mood`／`turn`、斜格）會送給 LLM（新測試）。
- `python -m pytest tests` → **704 passed、2 skipped**（雲端）。

## 1.19.0 — 2026-12-01（分鏡版型庫：看現有版型的格子長相，貼上或匯入 JSON 做自訂版型）

- **左欄「共用資源」多一項「分鏡版型」**（`#/layouts`，`web/static/layouts.js`）。兩個分頁：
  - **現有版型**：內建 31 種＋這個專案自訂的，每張卡片畫出格子長相（斜格畫多邊形，格子上的數字是右翻閱讀順序），列出代號、名稱、格數、用途（mood）、翻頁位置（turn）、用在哪幾頁；可依格數、來源、用途、關鍵字篩選。「看 JSON」「複製成新版型」（帶到第二個分頁改）、專案自訂的可以刪（還有分鏡在用的不能刪）。
  - **自訂版型（JSON）**：貼上 JSON 或「匯入 JSON 檔…」，「檢查並預覽」先畫出格子並列提醒（格子沒鋪滿、重疊、沒有 name、已經有分鏡在用、和內建同名），再「存進這個專案」。草稿隨打隨存在瀏覽器。
- **存在哪裡**：專案資料夾的 `layouts/custom.json`（格式同 `t2c/data/pages.json`），第一次存檔時在 `project.yaml` 加 `layout: {file: layouts/custom.json, mode: merge}`——疊在內建模板上，分鏡頁的模板下拉就會出現（標「專案」）。專案原本就指定了 `layout` 檔的，寫進那個檔（要在專案資料夾裡）。和內建同名要勾「蓋掉同名的內建模板」才存；刪到一個不剩時連檔案和 `project.yaml` 的 `layout` 一起拿掉。
- **核心**（`t2c/layout.py`）：`parse_templates_text()` 接受三種寫法（`{"templates": {...}}`、`{代號: 模板}`、單一模板加 `key`），錯誤寫出第幾行第幾欄或哪個模板第幾格；`coverage_issues()`／`template_warnings()` 用取樣檢查格子有沒有鋪滿、有沒有重疊（內建 31 種全部 0 誤報）。`t2c/workspace.py`：`layout_library()`、`check_custom_templates()`、`save_custom_templates()`、`delete_custom_templates()`、`template_usage()`。
- **API**：`GET /api/layouts`、`POST /api/layouts/check`、`/api/layouts/save`、`/api/layouts/delete`。分鏡的 `vocab.templates` 多帶 `shapes`、`mood`，分鏡頁的模板縮圖也畫斜格。
- **測試**：`tests/test_layouts.py`（15 項：三種 JSON 寫法、錯誤訊息、鋪滿檢查、存檔後分鏡下拉找得到、同名內建要明確蓋掉、正在用的不能刪、刪光後清乾淨、介面接線）。`python -m pytest tests` → **627 passed、2 skipped**（雲端）；瀏覽器實際走過「填入範例 → 檢查 → 存檔 → 分鏡下拉選到自訂斜格」。
- 一併算進來：下面「1.18.0 之後」的靜態檔 no-cache 修正。

### 1.18.0 之後（併入 1.19.0）

- **靜態檔補回 `Cache-Control: no-cache`**（`app.py` 的 `NoCacheStaticFiles`、`tests/test_static_cache.py`）：舊開發線在微7-7 做過，1.16 回饋時漏掉，所以 1.18.0 改了 JS 之後，瀏覽器混用新舊快取（「`T2C.comicTabs is not a function`」），要 Ctrl+F5 才正常。現在每次載入都會跟伺服器確認，檔案沒變就回 304。`pytest` → 612 passed、2 skipped（雲端）。

## 1.18.0 — 2026-12-01（介面照 t2vn：左欄與分頁順序、分鏡換頁、出圖分頁；出圖與補圖都能選候選張數）

這一版把 1.17.0 之後的 5 個 commit（下面「1.17.0 之後」那幾條）一起算進來。

- **左欄照 t2vn 的分組與名稱**（`web/static/app.js`、`common.js`）：專案（新建、開啟）→「<專案> · 共用資源」（視覺聖經）→「漫畫（Comic）」六項：專案與設定、章節與劇本、分鏡、出圖、嵌字、頁面與輸出 → 系統（設定）。六項的名稱與連結來自同一份 `T2C.COMIC_TABS`，按了直接到那個分頁（章節類停在目前看的章）。決策 D24。
- **頁內分頁照 t2vn 的順序**（`chapter.js`、`project.js`）：專案頁與章節頁頂端都是同一條「專案｜章節｜分鏡｜出圖｜嵌字｜頁面與輸出」；「章節」底下再分原著／切對話／規劃／劇本（「從指定階段往下重跑」跟著放在這裡）。原本的「頁面」分頁改名「頁面與輸出」。
- **嵌字變成章節頁的分頁**（`letter.js`）：`#/chapter/<n>?tab=letter&page=<頁>`。編輯器和原本的 `#/letter` 是同一份程式（舊連結與書籤照樣能開）；還沒有分鏡或選圖時，分頁裡給一句說明與「← 到出圖」，不整頁報錯。頁面分頁的「嵌字微調」與出圖分頁的「下一步」都改指這個分頁。
- **分鏡換頁**（`storyboard.js`）：「← 上一頁」「下一頁 →」放同一列，頁碼選單在下一行。
- **出圖分頁照 t2vn 的版面**（`panels.js`）：上面一張卡是「出圖設定」——出圖 profile、出圖預設、**候選張數**（留空＝專案設定）三個並排，整章出圖、補這一頁、補這一格都用這一組；下面一張卡是頁碼按鈕（`第 N 頁 已選/格數 ✓`）、篩選按鈕（全部／未選圖／缺圖／過期／探索用／已選，有數量才出現）、這一頁的「補第 N 頁」「全頁多出 N 張」「第 N 頁各加畫 N 張」，以及每一格的「補這一格」「加畫一張」「補這一頁」。裁切、同 seed 重畫、刪候選照舊。頁碼預設停在第一個還沒選滿的頁。
- **API**（`server/tasks.py`）：`POST /api/task/render` 多一個選填的 `candidates`（1–12，和 t2vn 相同上限）：每格補到幾張，蓋過 `project.yaml` 的 `candidates`；加畫（`more`）與指定 seed 時不看它。不是 1–12 的整數回 400。
- **`.gitignore`**：內部工作文件（`docs/HANDOFF.md`、`00_階段計畫.md`、`06_決策記錄.md`、`07_微調簡報.md`、`backlog.md`、`qa/`、`reports/`、`cases/`、`archive/`、`tasks/`）只留在本機，不進公開版（決策 D21）。
- **測試**：`tests/test_ui.py` 新增候選張數的 API 測試（出圖、補格、加畫、錯誤值、空值）與四條靜態檢查（分頁名稱與順序、嵌字分頁、分鏡換頁列、出圖分頁版面）；舊的導覽測試改成新結構。`python -m pytest tests` → **601 passed、2 skipped**（雲端，2026-12-01）。另在雲端開伺服器用瀏覽器實際操作：四種出圖按鈕送出的欄位都對（候選張數只有加畫不帶）。

### 1.17.0 之後（併入 1.18.0）

- **模板擴到 31 個**（`d37fb73`、`533e072`，`t2c/data/pages.json`、`t2c/layout.py`、`t2c/check.py`）：直角模板改用 47:53／53:47 不對稱分割；新增 `2v`、`2hb`、`3c`、`3e`、`3t`、`3v`、`4c`、`4e`、`4f`、`4g`、`4h`、`4sl`、`4sr`、`5c`、`6b`、`3s` 等；`4a`／`6a` 改成成對的錯位版本（`4ab`、`6ab`），沒有十字切線；`4d` 拿掉十字。模板的 `mood` 擴成七種（`quiet`、`reveal`、`suspense`、`climax`、`action`、`montage`、`any`），新增 `turn`（`before`／`after`，其他值報錯）。檢查：整章 4 頁以上、十字切線模板超過 20% 時提醒。
- **設定頁存檔清掉失效的 `render.profile`**（`2ef6efd`）：profile 被刪或改名後，出圖自動退回預設 profile，不再報錯。
- **移植 t2vn 漫畫介面**（`88ef339`）：專案頁分三個子分頁；色表色塊按鈕；`project.yaml` 的 `loras`／`lora_mode`（`POST /api/project/loras`）與 `lettering`（`POST /api/project/lettering`）；出圖頁篩選與刪除候選（`POST /api/chapter/renders/delete`）；章節「從某階段重跑」（連下游一起）。
- **分鏡存檔保留頁面的 `bg`**（`34fe14f`）：之前 `normalize_storyboard` 會把回憶頁的 `bg: "black"` 丟掉。
- **文件**（2026-12-01，只動文件）：`docs/02_資料格式.md` 補上 1.14.0–1.17.0 的欄位（`shapes`、`version.txt`、`finish`、`effect`、`border`、`bg`、`turn`、`gutter_x_px`／`gutter_y_px`、專案 LoRA 與嵌字、ZIP，以及節奏檢查）。

## 1.17.0 — 2026-12-01（漫畫分鏡文法與商業版型升級：段間距＞格間距、一大配多小模板、無框出血格、回憶黑底頁、節奏健檢、雙頁攤開預覽）

借鏡《マンガの原理》、《空想圏域の作り方 #10 コマ割り編》與樹狀版型研究，強化 `text2comics` 的日漫分格與閱讀節奏：

- **段間距 ＞ 格間距（`t2c/layout.py`、`t2c/data/pages.json`）**：新增 `gutter_x_px`（預設 `18`）與 `gutter_y_px`（預設 `34`），讓橫向段間距大於同排左右格間距，自然引導日漫「右→左、上→下」視線；同時修復 `t2c/compose.py` `crop_box()` 浮點誤差導致負數偏移的潛在當機。
- **「一大配多小」非均分商業模板**：`pages.json` 新增 `3b`（上二下寬大格・翻頁懸念）、`4b`（右長大格配左三格・登場特寫）、`5b`（右一大格配左四小格・無十字切線）。
- **無框出血格（`border: false`）與回憶黑底頁（`bg: "black"`）**：`t2c/compose.py` 支援單格拿掉黑框並將貼邊外緣延伸出血至紙邊，以及整頁黑底白框的回憶篇風格；分鏡頁 [storyboard.js](file:///e:/text2comics/web/static/storyboard.js) 同步補上勾選開關。
- **分鏡文法提示詞＋節奏健檢**：`t2c/prompts.py` 補上偶數頁翻頁懸念（めくり）、禁止連續高密度均分頁、避免連 3 格同景別與右→左動作流向規則；`t2c/check.py` 新增 `check_pacing()`（`warn` 級別自動提醒單調景別、高密度連頁與缺乏大格／特寫）。
- **右翻雙頁攤開（見開き）預覽**：頁面分頁 [pages.js](file:///e:/text2comics/web/static/pages.js) 新增「雙頁攤開（右翻見開き）」切換，依「第 1 頁單頁起手 →（右偶數頁、左奇數頁）」真實翻頁配置檢視跨頁節奏。

## 1.16.0 — 2026-11-27（由 t2vn 回饋：核心同步 1.15.1＋非人形檢查、組版後處理網點與限定色表、PNG ZIP 輸出、ComfyUI UI 檔、按頁切換）

把 `text_2_visual_novel` 漫畫線的新增功能與修正回饋回 `text2comics`：

- **核心同步（`t2c/` 1.12.2 → 1.15.1＋非人形檢查）**：補齊斜格分鏡（`data/pages.json`、`layout.py`、`compose.py`）、直排標點正規化（`letter.py`）、服裝顏色提醒、斜格巢狀括號標題與逐頁斷點續跑（`adapt.py`、`script.py`），以及 `bible_check.py` 放行非人形角色（`1other`／`dragon`／`robot` 等不強求人類性別、年齡、頭髮與服裝）。
- **組版後處理（程序化網點 Screentone ＋ 嚴格限定色碼表 Palette）**：新增 `t2c/finish.py`（純標準函式庫＋Pillow 實作，零額外依賴）與獨立色表預設檔 `t2c/data/comic_palettes.json`（11 種預設：日式黑白網點、米紙網點、鋼筆排線、四階灰漫、黑紅／藍墨雙色、美漫復古／黑色電影、歐漫清線、浮世繪、孔版印刷）。接入 `t2c/compose.py`、`app.py` 即時預覽快取、`GET /api/finish/palettes`、`POST /api/project/finish` 與專案總覽頁的設定卡片。
- **單頁 PNG（ZIP）下載**：`t2c/export.py` 新增 `build_zip()` 與 `format=zip`（純 `pNNN.png`，不含 `ComicInfo.xml`），同步接入 `/api/chapter/export`、`tools/export.py` 與頁面分頁「整章 PNG（ZIP）」按鈕。
- **ComfyUI UI 可開檔版本**：`t2c/data/` 補上 `anima.ui.json` 與 `moss_layout.ui.json`，可直接拖入 ComfyUI 網頁版檢視與編輯。
- **介面體驗**：Profile 下拉統一標註模型種類（`Anima`／`MOSS-Image`）；分鏡頁與出圖頁改支援按頁切換（含全部頁模式），出圖頁每頁新增「全頁加畫 N 張」。
- **TagComplete 標籤補全與中文反查**：新增 `t2c/tagcomplete.py`、`GET /api/tags/suggest`、`web/static/tagcomplete.js` 與設定頁 `TagComplete` 卡片（`tag_csv`／`tag_zh_csv`／`forge_dir`），接入視覺聖經分段與 ComfyUI 負向提示詞欄位。
- **和田三造配色模板事典**：移植 `web/static/themes.js` 並於頂列新增配色按鈕，支援多款和田三造《配色總鑑》淺／深色主題、自訂配色與 JSON 匯入匯出。
- **Google Gemini API 支援**：`t2c/llm.py` 新增原生 Gemini 串流（`streamGenerateContent?alt=sse`、`x-goog-api-key`、`safety_relax`、`gemini_thinking`、`responseMimeType` 與 0.2 秒內取消）與 `list_models`；`config.example.json` 與設定頁新增 Gemini provider 選項。
- **測試**：新增 `tests/test_finish_and_feedback.py` 驗證網點、色碼表、專案設定 API、PNG ZIP、非人形角色檢查、TagComplete 與 Gemini 串流。

## 1.12.2 — 2026-11-10（組版預設保留原色；灰階改成明寫才做）

**1.12.1 的規則錯了**：它讓「畫風預設集」決定灰階，而沒寫 `style_preset` 的舊專案會退回預設集 `mono`。結果是「出圖彩色、頁面卻變黑白」——使用者實際踩到（`examples/sample_comic` 就是這種專案：沒有 `style_preset`、renders 是 RGB、頁面卻是 L）。

- **`compose.auto_gray()`**：預設**保留原色**；只有 `project.yaml` 的 `output.gray: true` 才轉灰階。不再依畫風預設集自動判斷（`styles.json` 的 `gray` 只是那個畫風的建議值，程式不套用）。
- **`tools/pages.py`**：`--gray` 轉灰階、`--color` 保留原色，都不給＝保留原色。
- **代價**：黑白專案的 PDF／CBZ 由 DeviceGray 變 DeviceRGB，檔案較大；想小一點就寫 `output.gray: true`。
- **測試**：`tests/test_gray.py` 6 項改成新語意；`test_compose`／`test_letter` 的像素斷言改成 RGB 相容（頁面預設不是 L 了）。全專案 **581 passed, 1 skipped**。
- **實測**：`python tools/pages.py examples/sample_comic 1 --out .tmp/pages_check` → `p001.png` 是 **RGB**（1.12.1 會是 L）。
## 1.12.1 — 2026-11-10（組版要不要轉灰階，跟著畫風預設集）

**症狀**：出圖是彩色，按「輸出頁面」與即時預覽卻都是黑白。原因是 `t2c/compose.py` 的 `gray` 預設 `True`，而介面的三個呼叫端（`app.py:95` 即時預覽、`app.py:129` 嵌字預覽、`server/tasks.py:426` 輸出頁面）都沒有傳——只有命令列 `tools/pages.py --color` 有開關。N5 的畫風預設集只改到提示詞，組版這一層沒跟上。

- **`t2c/data/styles.json`**：每組加 `gray`（`mono`=true、`color`／`american`=false）；`t2c/styles.py` 驗證它必須是布林，`resolve()` 多回一個 `gray`。
- **`t2c/compose.py`**：`gray` 預設改成 `None`＝自動；新增 `auto_gray(project)` 讀 `styles.resolve(project.config)`，顯式傳值仍可覆寫。
- **`project.yaml` 的 `output.gray`**：逐專案覆寫（沿用「明寫蓋掉預設集」的慣例）。
- **`tools/pages.py`**：`--color` 改成強制保留原色，新增 `--gray`；都不給＝跟著畫風預設集。
- **測試**：`tests/test_gray.py` 6 項；全專案 **581 passed, 1 skipped**。
- **沒有改的**：介面沒有新增開關（真相在專案檔）；頁面分頁還不會提示「這部作品是黑白頁漫」。`gray: true` 只是拿掉顏色，不是二值化＋網點——兩點都記進 `docs/backlog.md`。
## 1.12.0 — 2026-11-10（微5：角色解析——一個解析層、三種角色、三個一鍵動作）

分鏡寫 `hynesen`、卡片是 `ale_heinessen`（或 `lin`）時，明明有卡卻被當成「探索用」，整格不能選圖；龍套本來就沒有卡，也被同一種方式鎖住。這一版把三種情況分開（決策 D9–D12）。

- **`t2c/cast.py`（新增，D12）**：全專案唯一的角色解析層。`resolve()` 依序比對精確 id → 卡片姓名 → 別名 → 正規化（NFKC、大小寫、空白、連字號與底線）；`grade()` 回三級（`card`／`extra`／`missing`）；`suggest()` 用 `difflib` 給建議。`bible.find_card()` 與 `script.resolve_speaker()` 改成它的薄包裝（原本是兩份一樣的比對）。
- **`extra` 旗標（D9）**：分鏡的 `characters[]` 可以寫 `"extra": true`，代表臨時角色。`t2c/compile.py` 給它通用外觀（`An unnamed minor character with a plain generic appearance`）＋左右的說明，**不猜**性別髮型；指紋記成 `extra:<id>` 的常數，所以不會永遠算過期。解析失敗又沒有旗標的才維持探索用，並在 `job["unresolved"]` 帶出建議。
- **`t2c/check.py`**：`CHAR_KEYS` 加 `extra`；缺卡的提醒改成「龍套請標 `extra`；名字寫錯就改 id 或補別名」，並附「你是不是要對應到 X？」；有卡卻標 `extra` 會提醒它沒有作用。
- **三個一鍵動作（D10、D11）**：`workspace.remap_character()`（改這一章的 id 與對話框 speaker，可順便記成別名）、`workspace.mark_extra()`、`workspace.drop_character()`（拿掉角色，他說的對話框改成旁白）；端點 `POST /api/chapter/character/remap｜extra｜drop`。`GET /api/chapter/panels` 每格多 `unresolved`。
- **介面**：分鏡頁的每個角色列下方多「探索用：還沒有『X』的卡片」與三顆動作（對應到既有卡片…／順便記成別名／標為臨時角色／從這一章移除）；出圖頁的鎖住格改列「你是不是要對應到 X」與「到分鏡頁修角色 →」。
- **測試**：`tests/test_cast.py`（6）、`tests/test_character_api.py`（8）、`test_ui` 靜態斷言（1）；全專案 **575 passed, 1 skipped**。
- **實機**：1280×800、淺色、同一個範例影本（把 `lin` 改成對不上的 `hynesen`）。改前分鏡頁的角色下拉顯示成「周子浩（hao）」——錯的人、沒有任何修法；改後顯示「hynesen（還沒有卡片）」與三顆動作。出圖頁改前列「先把卡片做出來」（誤導：卡其實存在，只是名字對不上），改後列原因與「到分鏡頁修角色 →」。按一次「標為臨時角色」後，分鏡檢查從「6 個錯誤、4 則提醒」變「1 則提醒」，`panels` 的 `explore`／`unresolved` 都清空。截圖在 `work/n9_ui/shots/`（不進版控），逐條驗收在 `docs/qa/L4.md`。
## 1.11.3 — 2026-11-10（推送只更新 main；建 commit 不再抓到上層 repo）

- **預設只推 `main`**：`push_github.bat` 現在只更新 `main`（GitHub 的預設分支）與 `gh-pages`（說明頁），`v1_baseline` 不動。要一起更新就 `push_github.bat --branches main,v1_baseline`；不要說明頁就 `--no-pages`。每個分支各自以 `origin/<分支>` 的 tip 當 parent，所以推送都是 fast-forward（`gh-pages` 是新的 root，用 `--force-with-lease`）。
- **`tools/push_github.py` 建 commit 的方式修好**：原本在暫存目錄跑 `git add`，git 會往上找到別的 repo（家目錄剛好也是 repo），把路徑加進錯的 index，`git write-tree` 就爆 `invalid object`。現在明確指定 `GIT_DIR`／`GIT_WORK_TREE`／`GIT_INDEX_FILE`，不依賴 cwd 探索。
- **--no-push 實測**：`main → 1b31ef1`（160 個檔案、6.4 MB，沒有開發資料、沒有殘留絕對路徑）、`gh-pages → bd9d9ab`（只有 `index.html` 與 `flow.svg`）。
- 全專案 pytest 561 passed／1 skipped。

## 1.11.0 — 2026-11-10（公開版：流程圖、單檔說明頁、一鍵推送、附範例出圖）

準備把 `dev` 推上 GitHub 的公開分支（`v1_baseline` 與 `main`）。

- **流程圖（`docs/images/flow.svg`）**：一句話的流程圖，畫出九個階段與「誰做的」——你決定（棕）、AI 寫（藍）、ComfyUI 出圖（綠）、程式（灰）；視覺聖經在下面餵給出圖，並註明「改了卡片 → 過期格清單 → 只重畫受影響的格」。README 與單檔說明頁都用同一張。
- **`README.html`**：README 的單檔網頁版（自帶樣式、不連 CDN、內含流程圖）；`README.md` 開頭有連結。GitHub 的 repo 首頁仍然只會顯示 `README.md`，要「先看到網頁版」得開 GitHub Pages（見下）。
- **`push_github.bat` ＋ `tools/push_github.py`（新增，一鍵推送）**：跑測試 → `git archive HEAD` 取出已 commit 的內容 → 移除開發資料（`work/`、`docs/00`、`06`、`07`、`HANDOFF`、`backlog`、`qa/`、`reports/`、`cases/`、`config.json`…）→ 產生 `README.html` → 把範例出圖縮小放進 `examples/sample_comic/renders/`（15 張、長邊 768、調色盤 64 色，約 4 MB）→ 本機絕對路徑換成 `<專案根目錄>` 等佔位字 → 用暫存 index 建 commit → 更新 `v1_baseline`、把 `main` 快轉到同一個 commit、另建 `gh-pages`（只有 `index.html` 與 `flow.svg`）→ `git push`。`--dry-run` 只建快照與印摘要。
- **`.bat` 全部 ASCII**：中文訊息一律由 Python 印（cmd.exe 會把 .bat 裡的非 ASCII 位元組當指令），沿用 `start.bat` 的做法。
- **公開版附範例出圖**：下載下來打開 `examples/sample_comic` 就能走到「頁面」下載 PDF／CBZ，不需要 GPU 或金鑰（範例原本的 57 張 123 MB 只取 `ch001` 的 15 張縮圖）。
- **文件**：README 的「想更了解」只連公開版帶得走的檔案；`docs/技術說明.md` 的文件表把開發文件標成「只在開發分支」。
- **測試**：沒有動程式邏輯（新增的 `tools/push_github.py` 是發佈工具），pytest 561 passed／1 skipped；`--dry-run` 的公開快照 157 個檔案、6.4 MB，沒有殘留的絕對路徑。

## 1.10.2 — 2026-11-10（README 拆成使用者版與技術說明）

原本的 `README.md` 是給開發者看的（資料夾、模組、命令列），第一次用的人看不到「從安裝到做出一頁」的順序。

- **`README.md`（改寫）**：照 Novel Studio 的寫法重寫成使用者說明——這個工具幫你做什麼、需要什麼、安裝與第一次啟動要看「設定」頁的哪裡、建立專案與匯入整本、一章的七個分頁各自做什麼與要注意什麼、視覺聖經（分段／定裝圖／過期格／探索用）、整章批次與 VRAM、專案資料夾長什麼樣、輸出與閱讀、常見狀況。
- **`docs/技術說明.md`（原 README 搬過來）**：資料夾、模組、命令列工具、fekit 同步；開頭指向使用者版 README，過時的「目前進度」改成指向 CHANGELOG 與階段計畫。
- **`README.html`**：同一份內容的單檔網頁版（自帶樣式、不連 CDN），給不想開編輯器的人看。
- **`tools/md2html.py`（新增）**：Markdown → 單檔 HTML 的小工具（只用標準函式庫；標題、段落、有／無序清單、表格、程式碼、引用、粗體、行內程式碼、連結）。README 改完重跑一次就好：`python tools/md2html.py README.md README.html --title 文字轉漫畫`。
- **測試**：沒有動程式邏輯，全專案 pytest 仍 561 passed／1 skipped。

## 1.10.1 — 2026-11-10（整章批次：切對話的標籤補上）

1.10.0 把 `annotate` 加進批次的階段之後，按「整章批次」會 500（`server/tasks.py` 的 `BATCH_LABEL` 少了 `annotate`，標題與逐階段項目都會 KeyError）。

- **`server/tasks.py`**：`BATCH_LABEL` 加「切對話」；批次的「已存在就跳過」對照表 `paths` 也補上 `annotate → scenes/chNNN.json`（原本只認 plan／script／storyboard，切過對話的章不會被正確跳過）。
- **測試**：`tests/test_stages_api.py` 加 1 項——`POST /api/task/batch` 帶 `stages: ["annotate"]` 要 200 且跑完寫出 `scenes/ch001.json`；順便把「每個 `STAGES` 都要在 `BATCH_LABEL`、每個 `LLM_STAGES` 都要在 `STAGE_LABEL`／`STAGE_KEY`」釘住，同一類漏字以後直接紅。全專案 **561 passed, 1 skipped**。

## 1.10.0 — 2026-11-10（微調步驟 3＋4：切對話與反推接上介面）

兩個「核心與命令列早就做完、介面沒有入口」的洞補起來：切對話（N3）與反推設定（N5）。核心沒有重寫，只接服務層與畫面。

- **切對話分頁（第 7 個）**：章節頁分頁變成 原著 → 切對話 → 規劃 → 劇本 → 分鏡 → 出圖 → 頁面；有原著、還沒規劃時預設落在切對話。沒切過顯示說明與「產生切對話（模型）…」；切過顯示標題、場數、「重新切一份（覆蓋）」、忠實度報告（收在 `<details>`）與每一場的逐行清單（種類 chip、說話者、文字、「原文第 N 段」），第一場預設展開。
- **服務層**：`GET /api/chapter/scenes`（`scenes/chNNN.json` ＋ `build/adapt/chNNN_scenes_fidelity.md`）；`POST /api/task/adapt` 的 `stage: "annotate"`；`server/tasks.py` 的 `STAGES`／`LLM_STAGES`／`STAGE_KEY`／`STAGE_LABEL` 都加了 annotate，批次依 `STAGES` 順序跑（切對話排在規劃前），批次的 force 說明也改成「重做已有的切對話、規劃、劇本、分鏡」。`tools/adapt.py --stage annotate`。
- **反推設定**：視覺聖經首頁多一顆「反推設定（整本掃描＋成卡）…」——到第幾章、至少出現幾章才成卡、每批 token 預算、重新掃描全部章節；按「開始」跑 `POST /api/task/reverse`，進度（計畫／每批／存檔／草稿／停止）在任務面板。首頁多一張「反推進度」（`GET /api/bible/reverse`）：已完成章數、批次、跳過幾章、草稿張數、只掃到第 N 章、上次被停止、最後更新時間；草稿 id 直接連到草稿卡。**採用就是既有的草稿卡**（確認入庫），沒有另做一套。
- **測試**：`tests/test_stages_api.py` 4 項（scenes 端點沒有→有、annotate 任務用假模型跑完真的寫出 scenes 與忠實度報告、反推任務掃描＋寫草稿且進度端點看得到章數／批次／草稿、沒帶專案回 400）；`tests/test_ui.py` 加 2 項靜態斷言（七個分頁與批次階段、反推面板與對話框欄位）。全專案 **560 passed, 1 skipped**。
- **實機截圖（1280×800、淺色、同一個專案影本）**：`work/n8e_ui/shots/` 的 `before-annotate.jpg`（六個分頁、沒有切對話）／`after-annotate.png`（七個分頁與兩場逐行清單）、`before-bible.jpg`／`after-bible.jpg`（反推按鈕與進度卡）、`after-reverse-dialog.jpg`（對話框欄位）。改前是這版之前的 commit 另開的 worktree，兩邊同一個專案。
- **文件**：`docs/05_介面設計.md`（切對話分頁、反推設定兩節）、`docs/qa/L3.md`。
## 1.9.2 — 2026-11-10（出圖設定：先 profile 再預設，各自一行）

出圖頁把「出圖預設」排在「出圖 profile」前面，但預設清單是那一組 profile 自己的——順序反了；兩個下拉又跟狀態文字、按鈕擠在同一列，寬視窗下很擠。

- **`web/static/panels.js`**：說明文字一行、**出圖 profile（哪一組模型）一行**、提示一行、**出圖預設（步數／cfg）一行**，按鈕（整章出圖／沒選的先選第一張／篩選／下一步）另起一列。
- **`web/static/bible.js`**：定裝圖對話框同樣改成 profile 先、預設後，各自一行。
- **`web/static/app.css`**：`.pn-controls` 寬度上限 32rem，兩個下拉不會拉滿整個主欄。
- **實機**：1280×800、淺色、同一個專案影本，改前／改後各兩張（`work/n8d_ui/shots/`）：出圖頁與定裝圖對話框。
- 全專案 **554 passed, 1 skipped**（介面文字與版面，沒有動到核心）。

## 1.9.1 — 2026-11-10（舊卡片一鍵拆成分段）

1.9.0 之後新開的卡片直接就是分段格式，但**之前產生的卡片只有 `look_en`**：分段編輯器的五個框是空的，只能手動把一句話拆成五段。

- **`t2c/bible.split_look()`**：用文字規則把 `look_en` 與整句服裝拆成 `sections`（head／body／upper／lower／accessory）與新式 `outfits`（top／bottom／set／notes）。切在逗號與 and／with／over，短語按字表歸段（build／shoulders／legs／glasses／hair…），分不出來的一律放 `head`。
- **`POST /api/bible/card/split`**：回拆好的草稿，**不寫檔**；地點卡不分段（回 400 說明）。
- **介面（`web/static/bible.js`）**：舊格式卡片的提示旁邊多一顆「拆成分段（草稿）」，按了把內容填進五段與服裝卡，人看過、改過再按「儲存分段」。
- **測試**：`tests/test_sections_api.py` 加 1 項（拆得對、而且沒有寫檔）。全專案 **554 passed, 1 skipped**。
- **實測**：拿使用者的 `kiryuu_saya` 卡片（`look_en` 一句＋整句服裝）按一次 → head「34-year-old East Asian woman／short black hair pulled back／narrow dark eyes」、body「compact／sturdy build」、服裝 top「navy captain's jacket／gray work shirt」、bottom「dark trousers／heavy rubber-soled boots」。

## 1.9.0 — 2026-11-10（微調步驟 2：分段卡片、過期指紋、探索用、造卡捷徑）

卡片從「一句英文包全部」變成五段，出圖改按鏡頭選段；同時記下每一格用了哪幾段，改卡片或換畫風就算得出「哪幾格要重畫」。缺卡的角色可以先出圖（探索用），只出現一章的配角也能成卡。舊專案的 `look_en` 卡片照樣能讀，不必一次全遷移。

- **分段外觀（`t2c/look.py`，新增）**：角色外觀有兩種寫法——`sections: {head, body, upper, lower, accessory}`（五段英文短語清單）與舊的 `look_en`（一整句）；服裝同樣兩種——`{id: {top, bottom, set, notes}}` 與舊的 `{id: "He wears …"}`。讀取、選段、指紋都走同一支模組，`project.py` 不再要求 `look_en` 必填。
- **按鏡頭選段（`t2c/compile.py`）**：`SHOT_SECTIONS`／`SHOT_OUTFIT` 對照表——特寫只貼 `head`、近景加 `accessory`、中景加上半身與上著、全身與遠景再多 `body`／`lower`／下著、大遠景全部含套裝名稱。同一角色的臉在任何鏡頭都來自同一段 `head` 文字。沒有 `sections` 的舊卡片照舊貼整段。
- **出圖指紋與過期（`t2c/stale.py`，新增）**：每一格的 `build/chNNN/<格 id>.prompt.json` 多存 `fingerprint`（畫風、shot、每個角色用到的每一段、地點、提示詞）與 `explore`。「過期」＝拿現在的卡片重算一次比對，`GET /api/bible/stale` 回「哪個角色的哪一段改了」（`下半身`／`上著`／`畫風`…）。`render_jobs()` 只為**真的會畫**的格更新指紋，全部略過時不會讓清單假裝已經追上。
- **只重畫過期格（`POST /api/task/render` 的 `stale: true`）**：只挑過期的格，**同一批 seed 覆蓋同一批檔名**（`picks/` 指到的檔名不變，頁面重出就是新圖），覆蓋前把舊候選複製到 `build/render/backup/<章>/`；呼叫端給 `more: N` 則照舊加畫，給 `force: false` 就全部略過。沒有過期的格回「沒有過期的格，不用重畫」。
- **探索用（D2）**：角色還沒有卡片也能出圖，那一格標成「探索用」——`check_page_panels` 從錯誤改成提醒、`panels` 多 `explore`、介面停用選圖並排除「沒選的先選第一張」、不列入過期清單；卡片補上後再正式出圖。
- **卡片編輯頁的分段編輯器（`web/static/bible.js`＋`POST /api/bible/card/sections`）**：五段與每套服裝各一組輸入框，存檔由 `t2c/bible.apply_sections()` 改寫 frontmatter、本文照舊；旁邊有「哪個鏡頭用哪幾段」對照表。舊格式的卡片顯示提示，存一次就轉成分段；五段全空會先擋（不然外觀就沒了）。
- **視覺聖經首頁的過期格（`web/static/bible.js`）**：「有 N 格過期」，每章一列（章號、格 id、原因、候選張數）＋每章一顆「只重畫這些格…」。**出圖分頁**多一組篩選（全部／只看過期／只看探索用／只看已選）與「過期：要重畫」chip。
- **造卡捷徑（D1）**：`tools/reverse.py --min-chapters`（`reverse.Reverser` 收 `min_chapters`），只出現一章的配角也能成卡；單章掃描（`tools/bible.py --chapters`）與手寫雛形卡（`POST /api/bible/new`）原本就有。
- **規則（`t2c/bible_check.py`）**：新增 `check_sections()`（每段不得有服裝／表情／動作字；性別、年齡、頭髮改成整張卡合起來要有）與 `check_outfit_parts()`（top／bottom／set 的每一項都要是英文短語）。成卡提示詞（`t2c/bible_prompts.py`）改成輸出 `sections` 與新式 `outfits`，範例卡同步改。
- **測試**：`tests/test_look.py`（7 項，測試資料 `tests/data/sections_card.md`：特寫只含頭部、改下半身只有大遠景過期、換畫風整章過期、探索用不列過期、舊卡片相容）、`tests/test_sections_api.py`（5 項：分段存檔端點、壞卡片擋下、草稿可存、全部略過不更新指紋）、`tests/test_stale_api.py`（7 項，子代理）、`tests/test_reverse.py` 加 1 項（`--min-chapters 1`）。全專案 **553 passed, 1 skipped**（基準 534／1）。
- **實機截圖（1280×800、淺色、同專案）**：改前 `before-bible.png`／`before-panels.png`（78efb9c 的 worktree），改後 `after-bible.png`（過期格 3 格與原因）、`after-card-sections.png`（分段編輯器與鏡頭對照表）、`after-panels.jpg`（篩選與過期 chip），都在 `work/n8b_ui/shots/`（不進版控）。複核時修掉一個版面缺陷：鏡頭對照表的 `extreme_close` 被切成兩行（`app.css` 加 `white-space: nowrap`）。
- **文件**：`docs/02_資料格式.md` 第 3 節（sections／outfits／按鏡頭選段／指紋與過期）、`docs/05_介面設計.md`（分段編輯器、過期格、探索用篩選）、`docs/qa/L2.md`。
## 1.8.0 — 2026-11-10（介面微調：LAYOUT A，步驟 0–1）

照 `docs/07_微調簡報.md` 的步驟 0（先清 backlog）與步驟 1（介面重排）做：七個路由一個入口一件事、導覽分三段、首頁的環境卡搬到設定頁。這一輪只動 `web/static/`、`docs/backlog.md` 與 `t2c/__init__.py` 的版本號，核心邏輯（`t2c/` 其他檔）與 `server/`、`vendor/fekit/` 都沒有改動。

- **步驟 0（`docs/backlog.md`）**：清掉 4 條已經做完的項目（介面的「匯入」頁、畫風預設集下拉、介面裡設定金鑰、出圖 profile 的 LoRA 列舉），並修掉第 56 行把表格切成兩段的空行。S4 那條「在本工具的介面裡設定／儲存金鑰」改寫成只剩檔案型金鑰來源：讀 Novel Studio 的 `secrets.json`（介面存金鑰已在 N6 由 `POST /api/llm/key` 接系統金鑰庫）。
- **七個路由（`web/static/app.js`、`web/static/project.js`）**：`#/new`（新建專案）、`#/projects`（開啟專案）、`#/project`（總覽）、`#/chapter/:n`（第 N 章）、`#/bible`（視覺聖經）、`#/letter`（嵌字）、`#/settings`（設定），一個入口一件事。`project.js` 拆成 `PAGES.home`／`PAGES.new`／`PAGES.projects`／`PAGES.project` 四頁；舊的 `#/` 只轉址——有專案到 `#/project`，沒有專案到 `#/projects`。`common.js` 的「還沒開啟漫畫專案」提示與 `chapter.js` 的麵包屑也從 `#/` 改成 `#/projects`／`#/project`。
- **導覽三段（`web/static/app.js`）**：專案（新建專案、開啟專案）／目前的專案：資料夾名（總覽、第 N 章、視覺聖經、嵌字）／系統（設定）。**沒有專案時工作入口不出現**（`const has = !!T2C.project()`），專案區只留一個「（尚未開啟專案）」分組。子項縮排只用 `app.css` 的屬性選擇器（`a.nav-item[href="#/project"]`、`[href^="#/chapter/"]`、`[href="#/bible"]`、`[href="#/letter"]` 共用一條 `padding-left`），**沒有改 `vendor/fekit/`**。
- **設定頁接手環境卡（`web/static/settings.js`、`web/static/app.js`、`web/static/app.css`）**：總覽頁的「環境」卡搬到設定頁的**第一張卡**（`envCard()`：ComfyUI 連不連得上、每個 provider 有沒有金鑰與用在哪個階段、設定檔路徑與出圖預設，右上角「重新檢查」；階段中文名由 `STAGE_TEXT` 對），總覽頁不再自己打 `/api/env`。左側底部（`slots.nav_foot`）新增一行 ComfyUI／金鑰狀態（`.shell-env`，含重新檢查的 ↻），換專案時一起重抓。
- **測試**：`tests/test_ui.py` 追加 5 項（`test_static_nav_has_seven_routes`、`test_static_nav_hides_work_entries_without_project`、`test_static_settings_page_has_env_card`、`test_static_css_indents_nav_children_by_href`、`test_static_pages_build_nodes_with_fekit_h`），既有測試沒有改弱；全專案 **534 passed, 1 skipped**（基準 529／1）。另外用 11 個「改回舊結構」的假字串反向驗過，每一條都會紅（導覽改回單頁 `#/`、環境卡搬回總覽頁、縮排改回 fekit 的 class 選擇器、檔案出現 `innerHTML`…）。
- **實機截圖（1280×800、淺色、同場景）**：改前 2 張（`before-project.png`、`before-no-project.png`：舊的單頁 `#/` 與扁平導覽）、改後 5 張（`after-new.png`、`after-projects.png`、`after-project.png`、`after-chapter.png`、`after-settings.png`：三段導覽與設定頁的環境卡），都在 `work/n8_ui/shots/`（`work/` 不進版控）。

## 1.7.1 — 2026-11-10（第一次啟動自動建環境）

新 clone 沒有 `.venv/` 與 `config.json`（都不進版控），以前雙擊 `start.bat` 會直接噴 `ModuleNotFoundError: No module named 'uvicorn'`。

- **`start.bat`**：找不到 `.venv` 時自動用 `py -3`（或 `python`）建立虛擬環境、安裝 `requirements.txt`，再啟動；找得到就直接啟動。**整個 .bat 只用 ASCII**（cmd.exe 會把 .bat 裡的非 ASCII 位元組當指令解析，中文訊息一律交給 Python 印），並設 `PYTHONUTF8=1` 讓中文在 UTF-8 主控台正常顯示。
- **`tools/bootstrap.py`（新增）**：建立 `.venv`、升級 pip、安裝 `requirements.txt`、提醒複製 `config.json`，最後用 `.venv` 的 Python 執行 `run.py`（參數原樣轉傳，例如 `--port 9000 --no-open`）。找得到／找不到 Python、安裝失敗都有繁體中文的下一步指示。
- **文件**：`docs/03_建置與環境.md` 第 3.1 節說明第一次啟動的流程與手動指令。
- **實測**（Windows，乾淨資料夾）：刪掉 `.venv` 後執行 `start.bat` → 建環境、裝完 25 個套件、提醒沒有 `config.json`、啟動 `run.py` 並原樣收到 `--no-open`；`.venv` 已存在時直接啟動、不重裝。

## 1.7.0 — 2026-11-09（介面入口：畫風預設集＋整本匯入切章，N7）

兩個「後端早就做好、介面沒有入口」的洞補起來：畫風預設集（N5 的待決問題 25）與整本匯入切章（N2 延後項）。核心與 CLI 都沒有重寫，只是把既有的 `t2c/styles.py`、`t2c/importer.py` 接上介面。

- **畫風（`t2c/workspace.py` 的 `set_style_preset()`，新增）**：換一部作品的畫風＝改 `project.yaml` 的 `style_preset`，並**拿掉明寫的 `style`／`meta`／`look`／`sfx`**（那幾欄會蓋掉預設集，不清掉就會「選了彩色卻沒變」）；`#` 開頭的註解行不動，回傳 `dropped` 說拿掉了哪些。名稱不認得丟 `WorkspaceError` 並列出 `american／color／mono`，失敗不寫檔。
- **API（`server/project_api.py`）**：`GET /api/styles`（三組預設集與中文標籤）、`POST /api/project/style`（換畫風並回最新 `overview`）、`/api/project/create` 收 `style_preset`；`POST /api/import/plan`（切章預覽，**不寫檔**）與 `POST /api/import/commit`（寫 `source/chNNN.txt`，`conflict` 支援 skip／overwrite，覆蓋前備份）。`styles.StylesError` 與 `importer.ImporterError` 都接進共用的 400 轉換。
- **介面（`web/static/project.js`）**：新建專案的「畫風」改成預設集下拉（`GET /api/styles`，預設選 `default`），下面留一個 `<details>` 的「自訂畫風（進階）」文字框（有填才送 `style`）；專案頁多一張「畫風」卡（顯示目前預設集名稱＋下拉，換了就寫回 `project.yaml`，並說明「畫風要在分鏡／編劇本之前改，已畫好的圖不會重畫」、若有 `dropped` 會寫出拿掉了哪些欄位）；專案頁多一顆「**匯入整本切章…**」（選檔 → 切章方式／章號編號／重複匯入／簡轉繁／把開頭當一章 → **預覽表格**（章號、章名、字數、旗標、開頭摘錄、提醒）→ 匯入 → 寫入／跳過／覆蓋摘要），任何選項一改預覽就作廢、匯入鈕回到停用（避免拿過期預覽去寫檔）。
- **測試**：`tests/test_styles_import.py`（10 項：換畫風與拿掉明寫欄位、註解行保留、亂寫名稱會擋且不寫檔、非專案資料夾、`/api/styles`、`/api/project/style` 成功與 400、`/api/import/plan` 六章且**用資料夾樹快照證明沒寫檔**、`/api/import/commit` 的 skip／overwrite＋備份）；`tests/test_ui.py` 追加 2 項。全專案 **529 passed, 1 skipped**（基準 517／1）。版本 1.7.0。
- **實機驗證（1280×800 瀏覽器，本機伺服器）**：專案頁換畫風 mono→color → `project.yaml` 變成 `style_preset: color`、明寫的 `style`／`meta` 被拿掉、畫面顯示「已拿掉 project.yaml 裡明寫的 style／meta，不然會蓋掉預設集」；「匯入整本切章」用 `tests/data/n2_sample_six_chapters.txt` → 預覽「共 6 章、合計 534 字」＋章名表 → 匯入「寫入 5 章（398 字）、跳過 1 章、覆蓋 0 章」（第 1 章專案裡已有，正確跳過），`source/ch002.txt` 第一行是 `# 第2章 失約`。截圖與紀錄在 `docs/qa/N7.md`。
- **文件**：`docs/05_介面設計.md` 第 5 節的 API 表補四列；`docs/03_建置與環境.md` 第 4.7 節（profile）之外另記畫風與匯入的入口。

## 1.6.0 — 2026-11-09（出圖設定與 LLM 設定改善，N6）

設定頁從「一堆 JSON 文字框」變成「一組出圖 profile 一張卡」，並且可以測 LLM 連線、把金鑰存進系統金鑰庫；出圖頁與視覺聖經的 profile 下拉會說清楚「這是哪一組模型」。核心沒有新依賴（ComfyUI 的模型清單只用標準函式庫問 `/object_info`）。

- **出圖 profile 清單與猜模型（`t2c/comfy.py`）**：移植 Novel Studio `studio/comfy.py` 的 `object_info`／`model_lists`／`guess_models`（只用標準函式庫，沒有 import 那支 repo），並補上取樣器與排程器清單：`available_models(base)` 回 `{unet, clip, vae, lora, sampler, scheduler}`，`guess_models(kind, lists)` 依檔名猜 moss／anima 該用哪三個模型（關鍵字表在 `GUESS`）。
- **`GET /api/comfy/models`**：設定頁的模型下拉。ComfyUI 沒開回 `ok: false`＋一句話（HTTP 200），介面直接顯示那句話；帶 `?kind=anima` 多回 `guessed`（「依 kind 自動挑」用的三個檔名）。
- **`POST /api/llm/probe`**：單一 provider 的連線探測（內部就是 `llm.list_models()`），回 `{ok, models, ms, message}`；失敗也是 200，訊息給介面顯示。沒有塞進 `/api/env`（那裡每次開頁面都會打，探測是使用者按了才打）。
- **`POST /api/llm/key`**：把貼進來的金鑰交給 `keyring.set_password("novel-studio", provider id, key)`，**不寫任何檔案**；存完下一次呼叫就生效（`api_key()` 的順序仍是環境變數優先，`t2c/llm.py:89` 沒變）。沒裝 keyring 回 `ok: false`＋安裝提示，介面維持唯讀。`t2c/llm.py` 新增 `keyring_available()`／`keyring_get()`／`keyring_set()`。
- **`/api/settings` 補資料**：多回 `stages`（可用階段：adapt、script、storyboard、bible、annotate、plan，來源是新的 `t2c/settings.STAGES`）、`keyring`（裝了沒有、服務名稱、提示）與 `keys[].keyring`（金鑰庫有沒有這一筆，只說有沒有、不說值）。
- **`GET /api/env` 依「這一章的 profile」**：帶 `project` 時 `comfy.profile`／`kind`／`unet`／`presets`／`default_preset` 都是 `project.yaml` 的 `comfy_profile` → `comfy.default_profile` 那一組；`comfy.profiles` 改成清單 `[{name, kind, unet}]`（沒有 `comfy.profiles` 的舊設定也回一組 moss）。專案路徑壞掉時當成沒開專案，設定頁不會因此打不開。`GET /api/chapter/panels` 另外回 `profile_info`（`profiles` 仍是名稱字串陣列，舊呼叫端不受影響）。
- **設定頁（`web/static/settings.js`，整頁重寫）**：一組 profile 一張卡（名稱、kind 下拉、workflow、unet／clip／vae 可自打＋datalist「從 ComfyUI 抓模型清單」、**依 kind 自動挑**、**複製這組**／**刪除這組**、negative、default_preset、presets 逐列編輯含 lora／lora_strength）；JSON 框收進 `<details>`「**進階：直接編輯 JSON**」預設收起。貼進 ComfyUI 的 workflow JSON（頂層鍵 1、2、3…含 `class_type`）當場顯示「**這是 workflow 不是 profiles；workflow 請填 profile.workflow 路徑或留空用內建**」，而且**不套用**（不會畫出 1～10 的假 profile）。**沒有 `comfy.profiles` 的舊 config 顯示成 moss 一張卡，按儲存升級成新格式**。provider 表每列多「**測試連線**」＋狀態 chip、「**存進金鑰庫**」（沒裝 keyring 時停用並顯示安裝提示）；階段下拉由 `stages` 產生（不再漏 annotate／plan）；存檔成功後重新 `GET /api/settings`＋`GET /api/env` 重整畫面，頁面明寫「**provider／模型／網址改完即生效，只有行程環境變數要重啟**」。
- **設定頁補「新增一組」**：原本只能「複製這組」（使用者回報：只有一組 moss 時不知道怎麼加 anima）。現在「預設 profile」旁邊有「新增一組」（新卡預設 kind=anima），只有一組時多一行步驟說明；**換 kind 會自動清掉另一種家族的 workflow 並重跑「依 kind 自動挑」**；workflow 欄旁邊直接寫出「這一組實際會用的檔案」（留空＝內建 `t2c/data/anima.api.json`／`moss_layout.api.json`，隨套件附）。流程寫進 `docs/03_建置與環境.md` 第 4.7 節。
- **出圖頁與定裝圖**：`web/static/panels.js` 與 `web/static/bible.js` 的 profile 下拉改成顯示「**anima · UnstableAnima-Art-V4.safetensors**」（值仍是 profile 名稱），換 profile 時提示「同一臺 ComfyUI 一次只掛一組模型：換 profile 請先在 ComfyUI 換模型」。定裝圖對話框多一個「出圖 profile」下拉，送進 `/api/task/bible_sheet`（`server/tasks.py:489` 早就收了）。
- **測試**：新增 `tests/test_comfy_models.py`（6 項）、`tests/test_llm_probe.py`（8 項），`tests/test_ui.py` 追加 6 項（env 的 profiles／這一章的 profile、panels 的 `profile_info`、舊設定的 `profile_info`、settings 的 stages／keyring、三個靜態檔的字串斷言）。全專案 **516 passed, 1 skipped**（基準 496／1）。版本 1.6.0。
- **實機驗證**（Windows，ComfyUI 開著、金鑰在系統金鑰庫）：`/api/comfy/models` 回 22 unet／9 clip／26 vae／406 lora／47 sampler／10 scheduler，`?kind=anima` 猜到 `UnstableAnima-Art-V4`／`qwen_3_06b_base`／`qwen_image_vae`；`probe` deepseek 拿到 `deepseek-flash`、`deepseek-v4-pro`（207 ms）；貼金鑰存進金鑰庫後不重啟就真的跑完一次 chat，`config.json` 前後 hash 相同；舊格式 `config.json` 在設定頁按儲存後長出 `comfy.profiles.moss`＋`default_profile`，並備份 `.bak`；「複製這組」→ 儲存後檔案多了 `moss_copy`。Before／After 截圖在 `work/n6_ui/shots/`（不進版控），紀錄在 `docs/qa/N6.md`。

## 1.5.0 — 2026-11-09（反推設定＋畫風，N5）

兩件事：① 從原著**反推視覺聖經草稿**（搬 novel-studio `studio/reverse.py` 的排程層，抽取與卡片仍走既有的 `t2c/bible.py`）；② **畫風變成預設集**（黑白／彩色／美式），`style`、`meta` 與文字端提示詞的畫風描述只有一個來源，順便把 `t2c/prompts.py` 寫死的「日式黑白頁漫」拿掉。舊的 `project.yaml`（明寫 `style`／`meta`）照舊可用且行為不變。

- **畫風預設集（`t2c/styles.py`、`t2c/data/styles.json`，新增）**：`mono`（日式黑白頁漫）／`color`（彩色日式頁漫）／`american`（美式彩色漫畫），每組有 `style`、`meta`、`look`（提示詞用的中文畫風描述）、`sfx`（狀聲詞交給 MOSS 畫時的英文）。`project.yaml` 用 `style_preset` 選一組，明寫的 `style`／`meta`／`look`／`sfx` **只蓋掉那一欄**。名稱不認得時錯誤訊息列出可用的 key。
- **提示詞去硬編碼（`t2c/prompts.py`）**：`SYSTEM` 改成含 `{look}` 的模板、新增 `system(look)`；`PLAN_RULES` 改成 `plan_rules(look)`；四個產生 messages 的函式（切對話、規劃、劇本、分鏡）都改吃 `styles.resolve(project.config)["look"]`。黑白專案的提示詞與改動前**逐字相同**（測試釘死舊字串）；彩色／美式專案的提示詞不含任何黑白字樣。
- **編譯（`t2c/compile.py`）**：`style`／`meta` 由預設集來（原本 `meta` 寫死 `["manga panel","black and white"]`），狀聲詞的文字描述也不再寫死 `in black ink`。
- **新建專案（`t2c/workspace.py`）**：`project.yaml` 改成寫 `style_preset: mono`，不再寫死 `style`／`meta` 兩行；`create_project(..., preset=)` 可以建彩色／美式專案，preset 不認得會在建立前就報錯。
- **反推排程（`t2c/reverse.py`、`tools/reverse.py`，新增）**：章節分批（一批最多 3 章）、用 `llm.estimate_tokens` 抓上下文預算（預設 32768 − 輸出預留 8192）、斷點續跑（`build/reverse/state.json`、`accumulated.json`、`batches/第NNN-NNN章.json`）、`--force` 全部重做。續跑以**單章**為單位：中間某一章的掃描快取失效，下一次只重掃那一章（不會靜默漏章，也不把後面的章一起重跑）。抽取與卡片提示詞不重寫，一律 `bible.Builder.scan()`／`draft()`；草稿只寫 `bible/drafts/`，要人按「採用」才進 `bible/characters|locations/`。
- **單章專案也會成卡**：`draft()` 的「出現 2 章以上才建卡」門檻改成 `min(2, 這次可用的章數)`——只有一章的專案所有角色都成卡，兩章以上維持既有規則；被跳過的名字用 `rare` 回報，CLI 會印出來。`t2c/bible.py` 的規則本身沒改。
- **測試**：新增 `tests/test_styles.py`（15 項）、`tests/test_prompts_look.py`（7 項）、`tests/test_reverse.py`（17 項）；全專案 `pytest`：**496 passed, 1 skipped**（基準 457／1）。版本 `t2c/__init__.py` 1.5.0。
- **真跑（deepseek-flash）**：範例小說《屋頂的便當》第 1 章（1 KB）→ 3 張草稿（2 角色＋1 地點）→ 規則檢查 0 問題 → 採用 → 編譯單格 832×1200、`look_en` 逐字貼進角色 caption；同一頁改 `style_preset: color` 重編譯，提示詞不含 `black and white`／`black ink`／「黑白」。《第一次火星獨立戰爭》第 1 章（4.7 KB，新專案）→ 6 張草稿（3 角色＋3 地點）、43 秒／7 次呼叫。紀錄在 `docs/qa/N5.md`。
- **文件**：`docs/02_資料格式.md` 第 2 節（`project.yaml` 欄位）、第 18 節（畫風預設集）、第 19 節（`build/reverse/`）；`docs/backlog.md` 記延後項（介面的畫風下拉、`--min-chapters`、美式左翻）。

## 1.4.0 — 2026-11-09（Anima 出圖＋版型外掛，N4）

出圖從「一組 MOSS workflow」變成「多組 profile」：同一臺 ComfyUI 可以換著用 MOSS-Image 與 Anima；版型（`pages.json`）可以由專案疊加或整份覆寫。舊的 `config.json` 照舊可用。

- **出圖 profile（`t2c/comfy.py`）**：`config.json` 的 `comfy.profiles.<名稱>` 每組帶 `kind`（`moss`／`anima`）、`workflow`（留空＝內建）、`models`（unet／clip／vae）、`presets`、`default_preset`、`negative`、`loras`；`comfy.default_profile` 是預設，`project.yaml` 的 `comfy_profile` 指定這一部作品用哪一組，`tools/panels.py --profile` 與介面／API 的 `profile` 可以臨時換。命名過的 profile 是自足的：不繼承頂層 `comfy.models`／`comfy.presets`（免得拿 MOSS 的模型或 4-step LoRA 去跑 Anima）。
- **內建 Anima workflow（`t2c/data/anima.api.json`，新增）**：照 Novel Studio 的 `examples/comfy/anima.api.json` 整理（`ModelSamplingAuraFlow` shift 5、CLIPLoader `lumina2`、`EmptySD3LatentImage`、12 步／cfg 1.8／`beta`），節點標題改成中文；MOSS workflow 仍叫 `moss_layout.api.json`，`kind: moss` 指到它。
- **檔名共存**：`<格 id>_s<seed>[_<預設>][__<profile>].png`，不是 `default_profile` 的才加 `__<profile>`，所以同一格同一 seed 用兩個 profile 各出一張不會互相蓋掉；`candidate_info()`、`existing_seeds()`、定裝圖的 `RENDER_RE` 都認這個後綴，既有 `renders/` 不必搬。
- **專案版型（`t2c/layout.py`、`t2c/project.py`）**：`project.yaml` 的 `layout: {file, mode}`（`merge` 預設＝疊加、同名換掉；`replace`＝只用專案檔的模板；`page` 只蓋有給的欄位）。`Project.pages()` 是唯一入口，編譯、組版、檢查、規劃檢查、介面都改用它；錯誤訊息寫出哪個檔案、哪個模板、第幾格、JSON 第幾行第幾欄。
- **介面**：出圖頁多「出圖 profile」下拉（換了會重新抓那一組的 presets，候選圖顯示 profile chip，重畫帶那一張自己的 profile）；分鏡編輯器的模板下拉標「專案」來源、顯示版型檔與模式，版型檔壞掉時把後端訊息原樣顯示（含檔名與第幾格）；設定頁的 ComfyUI 區多「預設 profile」與 profiles（JSON）。順手修掉分鏡頁 `replaceChildren(null)` 留在畫面上的 `null` 字串。
- **API**：`GET /api/chapter/panels` 回 `profiles`／`default_profile`／`project_profile`／`profile`／`kind`，並接受 `?profile=`（回那一組的 presets）；`GET /api/chapter/storyboard` 的 `vocab.templates[*].source` 與 `vocab.layout`；`POST /api/task/render`／`batch`／`bible_sheet` 接受 `profile`；`GET /api/chapter/pages` 用專案的 page 尺寸。
- **設定檢查**：`t2c/settings._validate_comfy()` 擋 `kind` 不是 `moss`／`anima`、`profiles` 形狀不對、`default_profile` 不在 `profiles` 裡。
- **測試**：`tests/test_profiles.py`（16 項）、`tests/test_pages_override.py`（24 項）、`tests/test_ui.py`（新增 6 項）；全專案 `pytest`：**457 passed, 1 skipped**（基準 411／1）。版本 `t2c/__init__.py` 1.4.0。
- **文件**：`docs/02_資料格式.md` 第 2、6、17 節；`docs/qa/N4.md`；`docs/backlog.md` 記延後項（模板包上傳介面、版型預覽、LoRA 由 ComfyUI 列舉、靜態檔快取）。

**待使用者驗（需要 GPU）**：同一頁用 moss 與 anima 各出一張、看畫風差異；步驟在 `docs/qa/N4.md` 第 4 節。

## 1.3.0 — 2026-11-09（切對話，N3）

新增「切對話」：小說的一章先切成一場一場，每一場照原著順序寫旁白、對話與演出，每一行都帶 `source_para` 回指原著段落。輸出 `scenes/chNNN.json`（格式見 `docs/02_資料格式.md` 第 16 節）；這一版先做核心與命令列（`tools/annotate.py`），介面與整章批次還沒接（見 `docs/backlog.md`）。

- `t2c/annotate.py`（只用標準函式庫）：`split_paragraphs()` 把原著切成段（Markdown 標題行與 `＊＊＊` 分隔線不算段落），模型輸出的是四種 op（`N` 整段旁白、`n` 敘述片段、`d` 對話、`x` 演出），`expand()` 展開成場與行，`SCHEMA_VERSION = 1`。形狀跟 VN 的 annotate 不同：換成漫畫的「場 → 頁 → 格」，所以一場只有 `location`、`setting_en`、`cast`、`lines`。
- 驗證：逐字（忽略標點，允許句首補一個代名詞當主詞）、段落全覆蓋、段落號不可倒退、`cast` 與 `speaker` 必須在聖經、英文欄位（`setting_en`、`expression`、`note`）、`m` 標記可用值（心聲不能標畫面外、通訊不能再加語氣）、演出至少一個；沒過就把全部錯誤回給模型修（沿用 `Adapter._generate()`）。展開後還會先試轉一次分鏡＋`check_page_panels()`，轉不過的輸出一開始就退回。
- 漏句修補與忠實度報告：`annotate.repair_omissions()` 把漏掉的敘述原文照順序補成旁白（不經過模型、不動台詞、重跑不會重複補）；`annotate.fidelity()`／`fidelity_markdown()` 寫出 `build/adapt/chNNN_scenes_fidelity.md`，有段落覆蓋率、對話逐字、原著引號台詞保留、逐字違規／漏敘述／補了幾行，前兩項與劇本的 `chNNN_fidelity.md` 同一算法，可以前後比較。
- `annotate.to_storyboard()`：場 → 分鏡（panels／bubbles）。台詞逐字複製，程式負責直排斷行與 anchor，`x` 的鏡頭、角度套用到後面的行；`compile_check=True` 時真的跑 `compile_chapter()`，通過才回傳，所以不寫劇本也能直接出分鏡。
- `prompts.annotate_messages()`／`scenes_ledger()`：劇本階段的提示詞會附「切對話帳本」（`- lin（小聲）：「……又不接。」〔p3〕`），台詞只有一個來源。
- 測試：`tests/test_annotate.py`（40 項）；全專案 `pytest`：411 passed, 1 skipped。版本 `t2c/__init__.py` 1.3.0。


## 1.2.0 — 2026-11-09（整本匯入切章，N2）

新增「整本小說匯入 → 自動切章」，核心與命令列完成，介面「匯入」頁延後（backlog）。

- `t2c/importer.py`（只用標準函式庫）：切章邏輯移植自 Novel Studio 的 `studio/importer.py`（`split_text`／`normalize`／`plan`／`preview`／`commit`），包含「第X章」、英文 `Chapter N`、`Prologue` 等特殊章、Markdown `#` 標題、卷名略過、開頭目錄略過、重複標題合併（有 opencc 時繁簡寫法視為同一章名）。
  - 吃 `Path`（或一批 Path），不用 Novel Studio 的 base64 檔案約定；支援 `.txt`／`.md`／`.docx`（zipfile＋ElementTree 讀 `word/document.xml`，不加依賴）。
  - 落地 `<專案>/source/chNNN.txt`：檔頭 `# 第N章 章名`、空一行、正文（格式見 `docs/02_資料格式.md` 第 11 節）。
  - 重複匯入 `conflict="skip"`（預設）或 `"overwrite"`；覆寫前備份到 `<專案>/build/import/backup/<原檔名>.<時間>.bak`，每章每種檔名留 10 份；舊的 `chNNN.md` 備份後由 `.txt` 取代。
  - 簡轉繁（opencc）選用：沒安裝就跳過並列在 `warnings`，不讓匯入失敗。章號 0 或超過 999 時自動改成依順序編號（`numbering="titles"` 則明確報錯）。
  - Novel Studio 的 `fix_punct`（標點檢查器）沒有搬過來，t2c 不做標點改寫。
- `tools/import.py`：命令列（預覽預設、`--commit` 才寫檔；`--mode`、`--lang`、`--convert`、`--preface-as-chapter`、`--numbering`、`--start`、`--conflict`、`--json`）。
- 測試：`tests/test_importer.py`（27 項）＋樣本 `tests/data/n2_sample_six_chapters.txt`（6 章、含目錄與重複標題）。全專案 `pytest`：371 passed, 1 skipped。
- 與 Novel Studio **同一份樣本**逐項比對（章號、章名、字數、flags、正規化後正文、前言、warnings）：8 種情境（auto／chapter／markdown／sequential／preface_as_chapter／titles／英文特殊章＋Markdown／純 Markdown）全部相同；`.docx` 的讀取與 plan 也相同。
- 版本號 `t2c/__init__.py` 從 0.9.0（N1 時漏改）補到 1.2.0。


## 1.1.0 — 2026-11-09（設定頁，N1）

介面上多一頁「設定」，可以直接改工具自己的 `config.json`，不必再開文字編輯器。

- `t2c/settings.save()`：只寫白名單的鍵（`providers`、`default_provider`、`stage_providers`、`comfy`、`lettering`），物件型段落做一層合併（只送部分欄位不會清掉其他欄位），寫之前把舊檔備份成 `config.json.bak`，用暫存檔換名（不會留下半寫的設定檔）。`_` 開頭的鍵（`_說明`、`_path`）不寫進檔案。
- 驗證：provider 一定要有 `id` 與 `base_url`（`claude_code` 除外）、id 不能重複、`default_provider` 一定要在 `providers` 裡。
- `GET /api/settings`、`POST /api/settings`（`server/settings_api.py`）：GET 會回「金鑰環境變數有沒有設」，**不回傳金鑰值**。
- 介面「設定」頁：模型（預設 provider、各階段 provider、providers 表格可改／新增／刪除）、ComfyUI（位址、模型、出圖預設 JSON）、嵌字（直排、字級、字型路徑）。
- 測試：`tests/test_settings.py`（10 項）。


## 1.0.0 — 2026-11-09（M1 里程碑標完成）

M1（從一章小說到 PDF 的全流程驗收）依使用者決定標完成：雲端部分全部通過（pytest、新章節全流程到 PDF、`CLAUDE.md` 規則與資料格式逐條），Windows 實機第 5–7 步沒有逐項回報，仍算「沒有實機驗證」的項目（`docs/qa/M1.md` 第 5 節）。M-4 與 L-8–L-12 未處理，留在 `docs/backlog.md`。這一版只有文件變更，沒有程式變更。

## 0.9.0 — 2026-11-09（M1 修正）

依 `docs/qa/M1.md` 修 M-1、M-2、M-3 與 L-1–L-7。M-4（長得像的角色）等使用者決定記號；L-8–L-12 未動。

- **M-1 畫面外的說話者（格式變更，`docs/02_資料格式.md` 第 4、5、10 節）**：
  - 對話框新增種類 `radio`（通訊、電話、廣播：細密規則鋸齒的電子音框）與選填欄位 `offscreen`（預設 `false`）。`offscreen: true` 時 `speaker` 仍必填、必須是聖經角色，但**不可以**列在這一格的 `characters`；不送進生圖、不算進「exactly N people」。`thought`、`narration` 不能 offscreen。
  - 嵌字：offscreen 的 speech／shout／whisper 尾巴指向最近的格框邊（左右優先）、伸出框外被框切掉；offscreen 的 radio 沒有尾巴；radio 但說話者在畫面上（螢幕裡的臉）尾巴照常。尾巴都能在嵌字頁覆寫。
  - 劇本新增標記 `（通訊）`／`（電話）`／`（廣播）`／`（無線電）`→ radio，`（畫面外）`→ offscreen，可併寫 `（畫面外、喊）`；（通訊）不能再加語氣，（畫面外）不能和心聲併用。分鏡檢查會比對：劇本（通訊）→ kind 要 radio；劇本（畫面外）→ 要 offscreen。
  - 提示詞：劇本規則加聲音來源標記與「隔著通訊對話時，每一格只畫一邊的人」；分鏡規則 4 改成「不在畫面上的人不要列進 characters，加 offscreen」（拿掉舊的「把他放在畫面邊緣」）；範例加一句 `阿杰（畫面外、喊）`。
  - 介面：分鏡編輯區的對話框多「畫面外」勾選，勾了以後說話的人可以選不在這一格的角色；種類多「通訊（電子音）」。
  - 舊的分鏡、劇本照樣能讀（沒有新欄位＝和以前一樣）。
- **M-2 對話框閱讀順序**：
  - `letter.order_conflict()`：右翻時後一個對話框會不會先被讀到（整個在上面、跑到右上方、差不多高但整個在右邊）。自動擺位的順序成本從 0.6 提高到 2.0 並改用這個判斷；擺完再檢查一次，順序顛倒就列警告、標 `order_issue`，嵌字頁把那個框畫成紅框。
  - 分鏡檢查：anchor 順序顛倒列提醒（`check.anchor_order_issues`）。
  - M1 的〈大夜班〉：31 組對話框裡順序錯的從 4 組變成 0 組，沒有新增壓臉。
- **M-3 `t2c/` 自足**：`layouts/pages.json` → `t2c/data/pages.json`，`workflows/moss_layout.api.json` → `t2c/data/moss_layout.api.json`（**舊檔請刪掉**）。`settings.load(path=None, root=None)` 要由呼叫端給設定檔或所在資料夾；`workspace.create_project(..., sample=範例資料夾)` 取代 `from_sample=True`；新增 `comfy.workflow_path(cfg)`／`config_workflow(cfg)`：`comfy.workflow` 留空或舊寫法 `workflows/moss_layout.api.json` 都用內建的，相對路徑以 `config.json` 所在資料夾為準。`config.example.json` 的 `workflow` 改成空字串。工具資料夾的位置現在只在 `app.py`、`server/common.py`、`tools/*.py`。
- **L-1** 外觀字：補髮色髮型（dark、tousled…）、twin tails、眼鏡、鬍子、光頭、`in a … uniform／dress`；`wearing a headset` 等道具放行；單獨出現的衣物名詞（jacket、lab coat）只提醒。
- **L-2** 人改的分鏡有重複的格 id 或頁碼就不存檔。
- **L-3** 忠實度報告：整句找不到時依句讀拆開再比（兩句原文併成一個對話框不算改寫）；兩三個字的短片段要和原著某一句整句相同才算，所以「……是我」這種改寫仍會列出。
- **L-4** 規劃的 `source`（原著依據）在原著找不到時提醒（可用「……」省略中間）。
- **L-5** 提示詞裡角色的「設定」只取卡片本文第一段（不再帶進「待確認」「原文依據」等標題）。
- **L-6** 錯誤訊息裡引用的台詞，換行顯示成 ⏎。
- **L-7** 範例的出圖不進版控：`test_create_project_from_sample_with_renders` 在範例沒有出圖時跳過；新建專案勾「連同範例的出圖」而範例沒有圖時，介面停用勾選、核心回明確的錯誤（`/api/info` 多回傳 `sample_renders`）。
- 測試：新增 `tests/test_offscreen.py`（M-1）、`tests/test_portable.py`（M-3：只複製 `t2c/` 到別處也能 import、讀模板與 workflow、編譯一章）、`tests/test_m1_fixes.py`（M-2、L-1–L-6）；全部 335 項在雲端 Linux 通過，模擬新 clone（範例沒有出圖）也全過（2 項跳過）。

## 0.8.0 — 2026-11-09（S8：輸出）

- 新增 `t2c/export.py`（只用標準函式庫與 Pillow）：已輸出的 `pages/chNNN/pNNN.png` → PDF 或 CBZ，整章或單頁，輸出到專案的 `out/`（不進版控）。格式見 `docs/02_資料格式.md` 第 15 節。
  - **PDF**：自己寫檔（Pillow 的 PDF 輸出不能設閱讀方向）。`/ViewerPreferences << /Direction /R2L >>`、預設雙頁檢視（`/PageLayout /TwoPageRight`，第 1 頁單獨在右）、`/Lang`、`/Title`；頁面大小由 PNG 的 dpi 換算（B5＝515.9×728.5 pt）；內頁預設 JPEG 品質 90，可調或無損（Flate）。
  - **CBZ**：頁面 PNG 原檔＋ `ComicInfo.xml`（`Manga` = `YesAndRightToLeft`、第 1 頁 `FrontCover`、每頁寬高）。
  - 不重新組版：缺頁就報錯（一次列出缺的頁碼）；PNG 比分鏡、選圖、嵌字舊時列提醒；同樣輸入產生同樣位元組；寫完才換名，不會留下半個檔。
- 新增 `tools/export.py`（`--format pdf|cbz|all`、`--page`、`--out`、`--quality`、`--lossless`、`--single`）。
- 介面：「頁面」分頁加「整章 PDF／整章 CBZ／這頁 PDF」下載與「PDF 用單頁檢視開啟」；頁面沒輸出齊時按鈕停用並說明。新增 `GET /api/chapter/export`，`GET /api/chapter/pages` 多回傳 `export`（`docs/05_介面設計.md`）。
- 測試：新增 `tests/test_export.py` 22 項（解析 PDF 的 xref 與頁序、右翻旗標、無損像素、CBZ 與 ComicInfo、可重現、缺頁／壞圖／提醒、命令列）、`tests/test_ui.py` 1 項（下載）。雲端 Linux 以 poppler 實際轉出 PDF 的頁面，頁序與內容正確，`qpdf --check` 無錯。

## 0.7.0 — 2026-11-09（S7：介面）

- **介面**（`docs/05_介面設計.md`）：
  - 專案頁：開啟（路徑或瀏覽）、最近開過、新建（空白或複製範例，可連同範例出圖）、章節表（各階段有沒有檔案、出圖與選圖進度）、視覺聖經摘要、環境檢查（ComfyUI 與 VRAM、各模型的金鑰、本機 LLM 是否在執行）。
  - 章節頁分頁：原著（貼上、從檔案匯入）、規劃（表格檢視、重新產生、進階改 JSON）、劇本（Markdown 檢視與編輯、只重寫某頁、忠實度報告）、分鏡（一頁一張表；點一格開編輯區：欄位、在格子比例的畫布上拖角色／物件／狀聲詞框與對話框位置、即時編譯的 MOSS 提示詞；換模板、加頁）、出圖（候選縮圖點選即選圖、裁切焦點與放大即時預覽、整章／整頁／一格出圖、加畫 N 張、同 seed 重畫、出圖預設）、頁面（即時嵌字預覽、輸出 PNG、到嵌字頁微調）。
  - 「整章批次」：規劃 → 劇本 → 分鏡 → 出圖 → 輸出頁面，已有的檔案跳過，可勾「重做」。
  - 視覺聖經頁：草稿清單與一鍵確認入庫、卡片編輯（卡片原文與「待確認／原文依據」並排、存檔即檢查）、新增卡片（規劃裡缺卡的人物一鍵建立）、定裝圖出圖、加畫與挑選、改了定案卡片會提醒定裝圖過期。
  - 嵌字頁沒帶專案時用目前開啟的專案。
- **VRAM 排程**（`t2c/gpu.py`）：任務排隊、一次一個；呼叫本機 LLM 前請 ComfyUI 卸下模型（`POST /free`）；出圖前若本機 llama-server 還在執行（`GET /health`），任務暫停詢問「已關閉，繼續／照樣出圖／停止」。
- 新增核心模組（只用標準函式庫、PyYAML、Pillow）：`t2c/workspace.py`（總覽、新建專案、原著／規劃／劇本／分鏡的讀寫與檢查、每格出圖狀態、選圖、加畫用的 seed）、`t2c/render.py`（逐格出圖，介面用；可停止、有進度事件）、`t2c/gpu.py`。
- 新增 `server/`（API 與背景任務）：`project_api.py`、`bible_api.py`、`tasks.py`、`common.py`；`app.py` 只組起來並保留嵌字端點。拿掉 S0 的示範端點（`/api/hello`、`/api/demo-task`）。
- **加畫的 seed**：仍由格 id 決定，從候選編號 0 往上找還沒畫過的（`workspace.next_seeds`），所以可重現、不覆蓋舊圖。
- **修正**：`compose.candidates()` 沒列出帶出圖預設後綴的候選（`…_s123_draft.png`），和它的說明不符；現在會列出。
- 人在介面改的分鏡：先過 `compile_chapter()`（不過就擋），其他檢查列成提醒；劇本、原著、草稿卡照存並回報檢查結果；定案卡片有錯就擋。資料格式沒有改變。
- 測試：新增 `tests/test_ui.py` 13 項（假模型、假 ComfyUI、假本機伺服器）；`test_smoke.py` 改成不依賴示範端點。雲端 Linux 全部 249 項通過。

## 0.6.0 — 2026-11-08（S6：視覺聖經）

- 新增 `t2c/bible_check.py`（純規則）：`look_en` 必須英文、≥ 6 字、有性別與年齡字，不得含服裝／表情／動作字；服裝要有 `default`、以 `He/She/They wears` 開頭、人稱與 `look_en` 一致；地點不得有人物字。掃描結果每條外觀事實要附原文逐字引文，對不上就丟掉。
- 新增 `t2c/bible_prompts.py`：掃描與成卡的提示詞（範例用虛構人物，測試保證範例通過檢查；字表和檢查共用同一份）。
- 新增 `t2c/bible.py`：`Builder`（逐章掃描 → 合併證據 → 逐人成卡；失敗把全部錯誤回修，最多 `max_fix`；章節雜湊快取）、`lint()`、`accept()`（草稿 → 定案，先過檢查，不覆蓋既有定案卡）、`sheet_jobs()`／`render_sheets()`（定裝圖：角色全身與胸像各服裝一組、地點一張，重用 `compile_chapter()` 與 ComfyUI）、`contact_sheet()`（Pillow 拼比較表）、`pick()`（挑選紀錄與過期偵測）、`status()`／`matrix_markdown()`（服裝矩陣：誰有哪些服裝、有沒有定裝圖、被哪些章用到）。provider 階段名 `bible`。
- 新增 `tools/bible.py`：`extract`、`scan`、`draft`、`check`、`accept`、`sheet`、`contact`、`pick`、`status`；`--show-prompt` 不需要金鑰。
- **資料格式新增**：角色卡 `outfit_notes`、`status`；`bible/drafts/`、`bible/picks.json`；`build/bible/`、`renders/bible/`（`docs/02_資料格式.md` 第 3、13 節）。舊卡片不受影響。
- `config.example.json`：`stage_providers.bible`。`.gitignore`：`work/`。
- 測試：新增 `tests/test_bible.py` 30 項（假模型；一項走假伺服器；出圖用假的 ComfyUI）；全部測試（不含需要 ComfyUI 的 `test_smoke.py`）在雲端 Linux 共 230 項通過。
- 範例：`work/mars_war` 的《第一次火星獨立戰爭》8 張角色與 9 張地點草稿（尚未確認，不是範例專案的一部分）。

## 0.5.0 — 2026-11-08（S5：文字端提示詞）

- 新增 `t2c/prompts.py`：三階段提示詞（改編規劃、漫畫劇本、分鏡 JSON）。模板清單由 `layouts/pages.json` 自動產生（每格的位置與形狀）；範例用虛構角色；同階段的前綴完全相同，DeepSeek／llama.cpp 的前綴快取會生效；每次只送 system＋一則 user。
- 新增 `t2c/script.py`：劇本解析（頁、格、鏡頭詞、角度詞、語氣標記、旁白、狀聲詞）、說話者對應聖經（姓名／別名／id）、劇本檢查、忠實度報告（台詞與原著逐字比對、原著引號台詞是否保留）。
- 新增 `t2c/check.py`：改編規劃與分鏡頁的驗證，一次列出全部錯誤（寫明頁、格）。分鏡台詞必須和劇本逐字相同（只能加 `\n`）、每行 ≤ 12 字（旁白 16）、英文欄位不可有中文、不可描述外觀、說話者要在場、座標與 id 合法、每格 ≤ 3 個對話框。
- 新增 `t2c/adapt.py`：`Adapter.run_plan()`／`run_script()`／`run_storyboard()`／`run_all()`。產生 → 驗證 → 把全部錯誤回給模型修（最多 `max_fix` 次，預設 3）→ 分鏡最後再過 `compile_chapter()` 才存檔。劇本、分鏡逐頁產生，可以只重做指定頁（其他頁、含人改過的維持原樣）；不覆蓋既有檔案（要 `force`）；模型原始輸出存在 `build/adapt/`；可依階段選 provider（`adapt`／`script`／`storyboard`）。
- `t2c/project.py`：新增 `source_path()`、`load_source()`（略過 frontmatter）、`plan_path()`、`script_path()`、`load_plan()`。
- 新增 `tools/adapt.py`：`--stage`、`--pages`、`--page`、`--provider`、`--force`、`--max-fix`、`--show-prompt`（只印提示詞，不需要金鑰）、`--stream`。
- **資料格式新增**：`source/chNNN.txt`、`plan/chNNN.json`（`docs/02_資料格式.md` 第 11、12 節）；劇本格式補上鏡頭詞表與語氣標記 `（喊）`、`（小聲）`（第 4 節）。分鏡格式沒有新欄位，補充每格 ≤ 3 個對話框、每行字數的規則。
- 範例：新增 `examples/sample_comic/source/ch001.txt`（原創，對應範例劇本）。
- 新增 `docs/04_提示詞設計.md`。
- 測試：新增 `tests/test_adapt.py` 49 項（腳本化假模型；最後一項透過假伺服器走真正的 `llm.chat_json`）；`test_core`、`test_llm`、`test_adapt` 在雲端 Linux 共 115 項，除了一項因工作區缺 `tools/panels.py` 無法執行外全部通過。

## 0.4.0 — 2026-11-08（S4：LLM 連線）

- 新增 `t2c/llm.py`（只用標準函式庫）：OpenAI 相容的串流 `chat()`、`chat_json()`（JSON 模式；語法錯誤時把錯誤回給模型修一次；`finish_reason=length` 直接報錯）、`parse_json()`（容忍 ```json 圍欄與前後雜訊，物件或陣列）。
- 重試：429、408、5xx、連線失敗、尚未收到任何字就斷線，最多 3 次，等待 2／4／8 秒（尊重 `Retry-After`）；401、402、404 等不重試；已經吐出字之後斷線不重試（會重複）。
- 取消：`should_stop` 在背景執行緒讀取、主執行緒每 0.2 秒檢查；按停止會切斷連線（本機模型也跟著停）並丟出 `Cancelled`。介面任務傳 `lambda: job.stopping`。
- token 估算：`estimate_tokens()`、`estimate_messages()`、`context_left()`、`check_context()`；中日韓字乘 `cjk_token_ratio`（沒設定時 DeepSeek 0.6、其他 1.2）。
- providers 沿用 Novel Studio 的欄位（`base_url`、`model`、`key_env`、`context_tokens`、`max_output`、`temperature`、`json_mode`、`extra`、`reasoning`）；`find_provider()` 依 指定 → `stage_providers` → `default_provider` 選。金鑰來源：環境變數 → 系統金鑰庫（服務 `novel-studio`、帳號 = provider id，與另外兩個專案共用，只讀不寫；需要 `pip install keyring`，沒裝就略過）。`list_models()` 也會先檢查金鑰。
- 新增 `tools/llm_check.py`：對每個 provider 要一份 JSON；`--stop-after N` 測停止；`--models` 列模型。
- 資料格式沒有變動；`config.json` 沒有新欄位（`reasoning` 為選填，格式同 Novel Studio）。
- 測試：新增 `tests/test_llm.py` 39 項（本機假伺服器）；雲端 Linux 全過。

## 0.3.0 — 2026-11-08（S3：嵌字）

- 新增 `t2c/letter.py`：對話框（橢圓、雲狀思考＋小圓點、爆炸喊叫、虛線悄悄話、旁白方框）、尾巴指向說話者的臉、直排繁中（欄由右到左、`，。、` 置中、括號與刪節號轉 90 度、`！？` 縱中橫）、斷行禁則、自動避開臉／其他對話框／重要物件、狀聲詞（黑字白邊、可傾斜）、橫排模式。
- `t2c/compose.py`：新增 `crop_box()`、`crop_window()`、`page_panels()`、`render_page()`、`save_page()`、`find_page()`；`compose_chapter()` 多了 `lettering`、`letters`、`guides` 參數（不給 `lettering` 時行為與 0.2.0 相同）。
- `tools/pages.py`：預設組版後嵌字；新增 `--no-letter`、`--guides`、`--config`。**`pages/chNNN/pNNN.png` 現在是嵌好字的頁面**，要沒有字的版本加 `--no-letter`。
- 介面新增「嵌字」頁（`web/static/letter.js`）：拖對話框、尾巴尖端、臉框、狀聲詞；改字級、每欄字數、尾巴有無；按「存檔」寫入 `letters/chNNN.json` 並重新輸出頁面。API：`/api/letter/plan`、`/api/letter/preview.jpg`、`/api/letter/art.png`、`/api/letter/save`。
- **資料格式新增**：`letters/chNNN.json`（格式版本 1），見 `docs/02_資料格式.md` 第 10 節；`config.json` 的 `lettering` 新增 `shout_font`、`dialogue_pt`、`narration_pt`，字型可以留空自動找（第 03 文件第 7 節）。分鏡格式沒有新增欄位，只補充說明：座標相對於生成的圖、台詞裡的 `\n` 強制換欄。
- 範例分鏡：k3 的喊叫、k5 的心聲加上 `\n` 分句（自動斷句會把「教／授」拆開）。
- 測試：新增 `tests/test_letter.py` 65 項、`tests/test_smoke.py` 2 項（嵌字 API）；全部 120 項在雲端 Linux 通過。
## 0.2.0 — 2026-11-08（S2：組版）

- 新增 `t2c/compose.py`：選圖紀錄 `picks/chNNN.json`、cover 裁切（`focus`、`zoom`）、格框與頁邊、輸出 `pages/chNNN/pNNN.png`（B5 比例 1820×2570、254 dpi、預設灰階）。
- 新增 `tools/pages.py`：`--list`、`--pick`、`--focus`、`--zoom`、`--numbers`、`--color`、`--out`。
- **資料格式新增**：`picks/chNNN.json`（格式版本 1），見 `docs/02_資料格式.md` 第 8、9 節。既有的 `project.yaml`、分鏡、聖經、模板沒有變動。
- 範例：新增 `examples/sample_comic/picks/ch001.json`（S1 初選的 5 張）。
- 測試：新增 `tests/test_compose.py` 20 項；`pytest tests/test_core.py tests/test_compose.py` 47 項全過（雲端 Linux）。

## 0.1.2 — 2026-11-08（S1：出圖預設）

- `config.json` 新增 `comfy.presets`、`comfy.default_preset`：每組可覆蓋 `steps`、`cfg`、`sampler`、`scheduler`，並可接 LoRA（`lora`、`lora_strength`）。`config.example.json` 附 `final`（照原 workflow）與 `draft`（4 步＋`moss_image_sft_4step_v2.0` LoRA）。沒有 `presets` 時行為與 0.1.0 相同。
- `t2c/comfy.py`：新增 `apply_preset()`、`render_name()`；`prepare()` 多一個 `preset` 參數。
- `tools/panels.py`：新增 `--preset`、`--seed`；非預設的出圖預設，檔名加 `_<預設名>` 後綴。
- 測試新增 6 項（含用假的 ComfyUI 跑命令列）；`pytest tests/test_core.py` 27 項全過。
- 專案資料格式（`project.yaml`、分鏡、聖經）沒有變動。

## 0.1.1 — 2026-11-08（S1 實測後的調整）

- 編譯：每格 summary 固定加 `The image has no border or frame.`（放在「不要對話框」句之前），避免圖內多畫邊框。
- 編譯：一格有 2 個以上角色時，角色 caption 最前面加左右位置句（依 `box` 中心判斷；He／She 由 `look_en` 推斷）。
- 範例：`project.yaml` 的 `candidates` 2 → 3；第 2 格的「a hand」改成「one hand」。
- 測試：新增 3 項（無邊框句、左右位置句、`side_of_frame` 門檻）。
- 依據與數字見 `docs/qa/S1_出圖實測.md`。資料格式沒有新增欄位。

## 0.1.0 — 2026-11-08（S0）

- 用 fekit 0.0.1 範本建立專案（模組：i18n、md、filepicker、table）。
- 核心 `t2c/`：格子模板與 MOSS bbox 換算、漫畫專案讀取、分鏡編譯、ComfyUI 客戶端。
- 資料格式第 1 版：`project.yaml`、角色／地點卡、漫畫劇本、分鏡 JSON（見 `docs/02_資料格式.md`）。
- 命令列 `tools/panels.py`；範例專案 `examples/sample_comic/`；測試 `tests/test_core.py`。
