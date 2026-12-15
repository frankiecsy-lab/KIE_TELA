# KIETELA WEBUI v0.3.0
tela 引擎(sfumato-ai/tela)的**本地 MiniMax-H3 工作台** — Python FastAPI 網頁介面 + MCP API。
功能匯合自 Tela-H3-Studio v0.4.5(網頁版)與 tela-studio 1.2.5(Electron 版),獨立實作,不屬於 sfumato-ai / panxxpan。
## v0.3.0 新功能(完整對照官方說明書)
- **RelayVSR/SeedVR2 放大**(`--upscaler` spec:mods)⚠ 新引擎功能(v0.5.18 未列)
- **潜空间請求模式**(`--request request.safetensors -o latent.safetensors`)⚠ 新引擎功能
- **tela serve 常駐伺服器管理**(OpenAI 兼容 `/v1/images/generations`,獨立於 render 佇列)
- **完整官方下載目錄**(15 項:base VAE、text encoder、INT4/NVFP4 DiT 三件套、FL2VA INT8、Image VAE、AnyFlow2、CodecOPSD、pi-H3 DWD、Viggle Remake 全系)
- **官方 --shots 分鏡模式**(`--shots @storyboard.json`,含 JSON 編輯器/驗證器)
- **官方 --guides 批次模式**(每條 guide 一個輸出,支援 `--name` 模板)
- **官方 preset 語意**(`--preset anyflow2-ref2va/t2va/viggle-remake`;明確覆蓋 `_explicit` 旗標)
- **knots 6 組官方速查**(pika6/fl2v8/anyflow2_ref2va4/anyflow2_t2va4/viggle6/viggle_edit6)
- **9 種 quant 矩陣** + `--swiglu-quant` ⚠ + spark 微調 ⚠ + step-cache/encode-cache ⚠
- **完整不相容警告矩陣**(facefix/dwd/cfg/分窗/keyframe-until/LoRA fold/multistep blend…)
- **MCP 22 工具**(新增 serve_status/start/stop、quantize、presets_list、downloads_catalog、download_start、refmod_list/delete、generate_upscale、render_request)
- **6 分頁前端**(gen/lib/queue/repo/term/bench;庫管理與系統功能全收在 ⚙ 系統設置子菜單)
- **TELA_* 完整環境變數支援**(TELA_MODELS/CACHE/OUTPUT_DIR/VRAM_BUDGET/GPU_LIMIT/PRELOAD_CODECS/CRF 等)
## 功能
- **影片生成**:文生 T2V / 首尾幀 FL2VA / 多參考 Ref2VA(≤9 圖+1 影片,順序 = `<Picture N>`)
  - 時長 1–15 秒(幀數自動對齊 17k+5 ≈24.8fps)、5 種長寬比、0.4–2.0 MP 階梯、`||` 分段控制 beats
  - **音訊軌模式**(生成頁與測試台同):AI 生成 32kHz 立體聲 / 繼承參考影片原聲 / 上傳外部音軌驅動(上傳後以 `--audio <path>` 送出,未選檔自動按 AI 生成處理)/ 靜音輸出
  - **分鏡 --shots**(官方 storyboard schema:prompt/frames/seconds/seed/cfg/refmod/ref/first_frame/last_frame/chain)
  - **guides 批次**(每條 guide 一個輸出,`--name` 模板如 `%date:yyyy-MM-dd%_%counter%`)
  - **preset 模式**(anyflow2-ref2va/t2va、viggle-remake;支援明確覆蓋 checkpoint/lora/steps/sampler)
- **靜態圖 H3-Image**:1/2/4/8/16MP,`--image-vae auto`
- **角色替換**:設定圖 + 動作參考影片(Ref2VA 經典 Swap / Viggle Remake preset 開關)、附加參考

- **🖌 圖片編輯(工具台)**:載入圖片 → 拖裁切框(八向手柄 + 三分線)→ **比例圖示鈕**(以圖形示範 1:1/4:5/9:16/16:9…)與 **主流像素**一鍵套用(IG 貼文 1080×1080、IG 直式 1080×1350、限動/Reels 1080×1920、YouTube 縮圖 1280×720、1080p/4K、頭像 512、OG 1200×630、FB 封面、X 1600×900、A4 300dpi、T恤 4500×5400)→ **去水印**(畫布上框出浮水印區域,delogo 內插 / 模糊 / 馬賽克,可多處)→ **TELA 去背**(rembg U2Net ONNX,CPU,約 1–3 秒;可選 alpha matting 軟邊)→ **背景色含透明**(透明存 PNG/WebP;指定色則自動合成,JPG 會自動改 PNG)→ 任意比例一鍵置中(1:1 / 4:5 / 9:16 / 16:9 / 3:2 / 2:3 / 4:3 / 3:4 / 21:9 / 2:1 / 5:4 / 1.91:1,cover 裁切或 contain 加邊)→輸出尺寸/長邊上限、旋轉 90°、水平/垂直翻轉、PNG/JPG/WebP + 品質;結果存 `outputs/edits/<任務id>/`(`edit.json` 記完整 ops 可重現),作品庫新增「圖片編輯」分類,可「↺ 再編輯」。全程 ffmpeg(無 Pillow),純 CPU;REST `POST /api/imgedit|imgedit/probe`、`GET /api/imgedit/ratios|{group}`;MCP `kietela_edit_image`。- **🎬 鏡頭拆分(工具台)**:長影片 → 依**場景切換**自動切成每一鏡(one shot = one file)。ffmpeg 全片解碼算每幀 `scene_score`,自適應門檻(max(你的門檻, 全片 92 百分位))+ 最短鏡長 + 最多鏡數 → 逐鏡輸出 `outputs/shots/<任務id>/shot_001.mp4 …` + `shots.json`(每鏡起訖/長度/MB);`codec=h264`(預設)精確重編,切點誤差 <1 幀且輸出時間軸從 0 起;`copy` 無損快切,但 ffmpeg 只能從關鍵幀起切——切點不在關鍵幀時該段會**自動改重編**(copy_fallback),避免每段開頭多出上一鏡尾巴。另支援**手動切點**(`cuts`)與**強制等分 N 段**(`equal_segments`)。切點用**實際幀 PTS(微秒向下取整)**決定,不再用 `round(i/fps,3)`——24.8/29.97fps 下四捨五入會越過幀邊界,造成新鏡少第一幀、前鏡多留尾幀;每段輸出後以 `nb_read_frames` 核對應有幀數,`copy` 不符會自動轉 h264 重編(`framesync`),`shots.json` 記 `frames`/`expected_frames`/`actual_start`。純 CPU,不佔 GPU;作品庫新增 **「鏡頭組」** 分類(以組聚合、縮圖、刪除)。REST `POST /api/shots|shots/probe`、`GET /api/shots/{group}`;MCP `kietela_split_shots`。
- **🌐 影片下載器(工具台)**:yt-dlp 內嵌下載(首選 Python 套件,同進程 progress hook;退回 yt-dlp.exe)。貼 YouTube / Bilibili / 其他站點 URL → 🔍 解析(標題/片長/上傳者/最高畫質/縮圖/縮圖)→ 選畫質(最佳 / 1080 / 720 上限 / 只存音軌 / 單檔 mp4)→ 選**保存資料夾**(outputs/downloads 及其子夾、影片庫、媒體庫檔案夾;可「記住」= 存 user_settings `dl_dest`,下次/重啟自動選;也可自訂 `downloads/我的片` 並一鍵建夾、📂 開資料夾)。YouTube 2026 的 sig/n challenge 需 JS runtime:預設偵測 node(+`--remote-components ejs:github`),可手動改 runtime 並記住。支援字幕(zh/en)、整份播放清單、代理、cookies.txt(前端可直接上傳)。合併固定 mp4,ffmpeg 用本機新版(Gyan 8.0,避開 PATH 上的 2013 舊版會對新檔報 Operation not permitted)。下載走佇列(`kind=dlurl`,純網路不佔 GPU),進度/速度/ETA 在佇列頁;完成自動複製到媒體庫 Output/ 並可一鍵「🎥 轉文字」。REST:`GET /api/ytdl/status|folders`、`POST /api/ytdl|probe|mkdir|open`;MCP `kietela_download_url`;檔案由 `/downloads` 靜態掛載提供。**抖音(Douyin)**:yt-dlp 的 extractor 2026 起需 Argus 簽名 Cookie,故改走 **Playwright 無頭 Chromium** 開頁(登入彈窗自動略過)→ 攔截 `aweme/v1/web/aweme/detail` 取 `play_addr` 直鏈 → requests 直連 CDN 下載(不經過 yt-dlp),支援 720/1080/最佳、**斷流 Range 續傳**(港台線常斷在 8MB)、頁面連線重置自動重試。支援 `v.douyin.com/xxx`、`/video/<id>`、`?modal_id=<id>`;需 `pip install playwright && playwright install chromium`。

**Facebook / Reels**:`facebook.com/share/r/…`、`/reel/<id>`、`fb.watch/…` 直接走 yt-dlp(Facebook extractor)。臉書直式影片的 height 是長邊,所以「1080/720 上限」已改用 yt-dlp `-S res:N`(短邊),不會再挑到 405×720 的低解析檔;**H.264 優先**選項對應 Facebook 的 `hd`(已合併 H.264),避免 FB 預設給的 AV1 在老播放器/剪輯軟體上不相容。分享文案(「看這個 …facebook.com/share/r/… 超好笑」)同樣會自動抽連結;`tests/_smoke_facebook.py` 19 斷言(含真實 720/1080/H.264 三次下載)。
- **🎥 視頻轉文字(T2V 逆向 · 工具台)**:把影片讀成「足以用文生視頻完全重現」的文字 —— 後端 ffprobe 讀尺寸/幀率/片長/音軌,依片長抽樣影格(短片時均、長片每窗 2 點,預設上限 12,每批 ≤6 張送視覺 LLM),每段回主體外貌(含背景人物)、背景深度層/時段/陳設/標牌文字、光線、色調、道具、逐 0.5–1 秒動作時間線、環境聲/音效/對白(<d>逐字原文</d>)/配樂,再彙總 H3 六段式 + `||` 每窗自足(窗數=片長/每窗秒數);另存英文 .txt(可直接 `@` 餵 tela)+ 中文譯本 + 結構 JSON。支援**純文字模式**(貼手寫分鏡或 JSON,不抽格)、一鍵「➡ 帶回生成頁(T2V)」(seconds 依原片與 17k+5 對齊)、「⚗ 測試台」。**純 CPU + 外部 LLM(`kind=vid2txt`),不需 tela 引擎、不佔 GPU**,可與 GPU 任務並行;MCP 工具 `kietela_vid2txt`,結果用 `GET /api/vid2txt/result/{task_id}` 取。
- **🧩 Comfy 分頁(主導覽)**:左側功能選單 + 右側功能頁,「🩹 相片修復」已接上(工作流放 `comfy_workflows/`,每個 `.json` 一支功能,參數**自動全掃描**成 UI 欄位並附 hover 問號說明;換工作流表單自動跟著換;選圖 → 上傳 → `POST /prompt` → 輪詢 `/history` → `/view` 回圖存 `outputs/comfy/`;跑前有節點/模型自檢;**已附一支只用 ComfyUI 原生節點的版本**(`repair__old_photo_native.json`,免裝第三方 lrzjason 節點包);缺的 3 個 Qwen 2511 模型已加進下載目錄「Comfy · Qwen 相片修復」組並已實測出片:破損老照片 denoise 0.9 → 6 秒修復完成、裂痕全消(0.55 幾乎沒效果,勿用預設);Comfy 伺服器在「⚙ 系統設置 › 🧩 Comfy」登記、測連線、可填本機啟動器 `.bat` 從 WEBUI ▶ 啟動/⏹ 停止(見下)
- **🕳 視頻轉深度(結構控制 · 工具台)**:影片 → **近白遠黑灰階深度影片**,可直接當生成頁 `--control` 的結構控制訊號。後端 ffmpeg rawvideo 單遍解碼 → **Depth-Anything**(`transformers` + `torch`,**純 CPU、不需 ComfyUI、不佔 GPU**;預設 V2-Small 約 25M 參數、首用自動下載 ~100MB)→ 逐幀單目深度 → (**每 N 幀算一次** + 沿時間補值的加速)→ 時序盒式平滑(抑制逐幀閃爍)→ 全片 2/98 百分位**統一**拉伸(不逐幀 min-max,避免閃爍;近處=白、遠處=黑)→ x264 單遍輸出(保留原解析度/FPS)。輸出與首幀 PNG 存 `outputs/depth/`,作品庫新增「深度」分類;可「⬇ 下載 mp4」或「➡ 帶回生成頁」一鍵填 `--controlnet` + `--control`(自動挑 ControlNet-Union、dit 切 int8、分窗改單次直出、幀數依控制片對齊 17k+5)。`kind=depth` 純 CPU 可與 GPU 任務並行;REST `POST /api/depth|depth/probe`、`GET /api/depth/result/{task_id}`;MCP `kietela_video_to_depth`。測試 `tests/_smoke_depth.py` 28 斷言。**注意**:單目逐幀深度**沒有時序一致性**,閃爍靠平滑壓;它是景深/構圖骨架,不是 3D 建模。
- **結構控制 ControlNet(`--controlnet` + `--control`)** 🆕 引擎 0.5.20:生成頁「進階 → 結構控制」— 選 `model_patches/` 內的 ControlNet-Union 權重(`minimax_h3_fun_controlnet_union_pruned_bf16` 或 2.0 版,檔案掃描新增 `controlnets`)+ 控制圖/影片(`slot-control`)+ strength/start/end;支援 **Depth / Pose / Canny**。硬限制在命令預覽即時警告:須 `dit=int8/bf16`、**不可分窗**、不可與 canvas/mask/facefix、step-cache、ref-cache、CodecOPSD `:ref` LoRA 併用。實測(RTX 4090,243 幀 1312×736、dit=int8):135s 出片、peak 17.5GB,輸出逐幀鎖在深度骨架。下載目錄新增 ControlNet-Union v1/2.0 兩張卡;MCP `kietela_generate_video` 增 `controlnet`/`control_path`/`control_strength|start|end`
- **🖼 圖片換人(多模型 · 工具台)**:靜態圖主體替換 —— 原圖 + 新人圖(1-3 張)+ 可選遮罩 → **多模型一次提交**(H3-Image 純參考 6步 / AnyFlow2 4步 / Pika Flex 6步 / Acc-8Step / Ref2VA 原生 25步;清單資料化,`imgswap_presets` 可自訂)。兩種方式:**整圖重繪**(原圖作 `<Picture 1>`,整張重建但鎖構圖)與**遮罩換臉**(原圖作 `--canvas` + 遮罩 + denoise 0.45–0.95,可開 FaceFix 裁切重繪);遮罩可在原圖上**拖框一鍵生成**(rawvideo PNG,免 Pillow/OpenCV)。**AI 拆新人圖/原圖**自動填外貌與被換對象;**✨ 生成換人詞**走專用六段式模板(標籤對應隨模式自動切換:遮罩模式新人從 `<Picture 1>` 起,整圖模式原圖是 `<Picture 1>`);支援 RefMod / LoRA 統一強度 / 批次 / 超分接力。成片在 `outputs/imgswaps/`(作品庫「圖片換人」分類),`kind=imgswap`
- **局部重繪**:canvas 底影片 + mask + denoise + facefix(進階區)
- **RelayVSR/SeedVR2 放大** ⚠ 新引擎(`--upscaler seedvr2-7b:quant=bf16`)
- **潜空间請求** ⚠ 新引擎(`--request req.safetensors -o latent.safetensors`)
- **tela serve 常駐伺服器**(OpenAI 兼容 `/v1/images/generations`,獨立於 render 佇列,TELA_API_KEY 環境變數)
- **任務佇列**:單 GPU 序執行、批次 1–8 張(seed 遞增)、暫停/重排/取消、SSE 即時日誌與進度。佇列頁分**⏳ 未完成 / ✅ 已完成**兩區;任務每次狀態變化落庫(`kietela_auth.db.tasks`),**重啟後歷史不丟失**,遺留的排隊/執行任務標記為 `interrupted`(服務重啟中斷);「清除歷史」清空已完成區。**頂欄「佇列 N」徽章點擊即彈窗快速檢視**(主導覽的佇列分頁不變):目前執行中任務置頂(狀態中文名「生成中」、進度條由 `step x/y (n%)` 解析、用時、「⏹ 終止」),排隊任務依序顯示「第 N 位」徽章、↑↓ 調序、「✕ 取消」;可 ⏸ 暫停/▶ 繼續;每 3 秒自動更新並同步頂欄徽章;「↗ 完整佇列頁」進入原分頁(歷史與 SSE 日誌);**📜 任務日誌持久展開** — 完整佇列頁手動打開的 TERMINAL 日誌框不再被 3 秒自動重繪關掉(內容經快取跨重繪還原、執行中任務由 SSE 續傳),再按一次 📜 才收合
- **作品庫**:上方新增**🌐 下載欄**
- **作品庫縮圖比例(右上角)**:`🖼 自動 / ▭ 橫向 / ▯ 直向 / ◻ 正方形(預設)` —— 預設正方形以 `object-fit:cover` 裁切多餘(橫向片裁左右、直向片裁上下,不出黑邊);橫向優先=16:9 cover,直向優先=9:16 cover 且卡片自動變窄;選擇記憶於 localStorage。**詳細彈窗**:圖片保持原始比例(不裁切不變形,上限 420px 等比縮放);影片以卡片寬度填滿,高度由影片真實寬高比(`--dar`)決定,橫向/直向都不留黑邊(實測 736×1312 直式影片 box 730×1301、1312×736 橫式 box 730×410)。測試:`tests/_smoke_lib_aspect.py` 21 斷言。(貼 YouTube/Bilibili 網址 → 選資料夾/畫質 → 立即下載,完成自動出現在作品庫)、分類新增**「下載」與「鏡頭組」**;縮圖、參數 chips、一鍵重跑、取尾幀(鏈式長片)、刪除、開資料夾;每個作品的 meta.json 記錄**完整提交參數**(可原樣重現),`seed:-1` 在提交時即解析為**真實隨機 seed** 並保存(佇列顯示/作品詳細/MCP 皆為實際值);「ℹ️ 詳細」頂部以中英對照顯示提示詞(英文提交版 + 中文譯本)與**所掛 RefMod**
- **工作流卡**:內建 11 張(Turbo8/Pika6/Turbo4/Acc8/TaoMate3/Native25/H3-Image×2/AnyFlow2 ref2va+t2va/Viggle Remake)、存目前參數、ComfyUI JSON 匯入
- **提示詞庫**(已儲存/近期提交)+ **RefMod 編譯器(彈窗)**:從「庫管理」或「🎒 個人倉庫」打開 —— 模組名稱/概念類型(**社群慣例五值:identity 角色身份 / style 畫風 / motion 動作 / audio 音色 / general 綜合** —— 引擎不限死取值,但 ComfyUI 節點與 Tela Studio 等前端讀 `.safetensors` 檔頭時按這些標準字眼自動分類顯示圖示)/保留程度(fully_preserved…weak_reference 帶語義說明)/儲存精度(bf16 默認推薦)/來源參考素材(多選拖序)/描述備註/進階(標籤·取樣上限·遮罩),管理(刪除)在「🎒 個人倉庫 › RefMod」;編譯成功自動保留縮圖(第一張參考圖 → `outputs/thumbs/refmods/`)
- **LLM 助手**(OpenAI 兼容,可接 LM Studio / DeepSeek):AI 寫提示詞、潤飾、影像分析生提示詞
- **系統**:`tela doctor`(device/models_dir 參數)、模型掃描/缺漏、**官方模型下載目錄**(15 項,hf-mirror 優先)、**`tela quantize` 量化**(int4/nvfp4,含 act-scales/hessians/hadamard/lora-bake)、**preset 掃描**
- **MCP API**(同 port `/mcp`,**29 個** `kietela_*` 工具)+ **stdio 橋接**(`mcp_stdio_bridge.py`)
- 即時命令預覽(任何參數變動都顯示將執行的完整 tela 指令 + 不相容警告)
- 右上角 **🔔 提示音圖示**(點一次循環):🔔 全部(成功+錯誤)→ 🔉 僅錯誤 → 🔇 關閉,狀態即時寫入帳號設定(`user_settings.sound`)並跨裝置同步;「系統設置 › 🔔 通知音」另有**逐項事件音效**:TOAST 成功 / TOAST 錯誤 / **提示詞優化完成** / **成品完成** / 多流完成 / **任務失敗錯誤** / 警告 —— 每項可從 10 種 WebAudio 合成音效(叮、和弦、鐘聲、泡泡、木琴、水滴、滴答、錯誤×3)下拉選擇,並有每項「試聽」與「恢復預設」;選擇存 `user_settings.sound_events` 跨裝置同步。**三語介面**:繁體中文 / 简体中文 / English 即時切換(右上角下拉,偏好記憶於瀏覽器);動態內容(佇列/日誌/預覽)自動跟隨,命令與引擎輸出保持原文);**頂欄佈局**:主題(☀/☾)按鈕位於語言下拉右側;標題右側「引擎 vX · WEBUI vY」版本徽章即時取自 `GET /api/status`
- **終端模式**(`>_ 終端` 分頁):純命令直接執行 — `--help`/`--version` 即時回傳;`render/refmod/quantize/serve/doctor` 走佇列串行執行,SSE 即時日誌、可取消、命令歷史(↑↓)
- **測試台**(⚗ 分頁):左側菜單 = 6 張蒸餾家族卡(LightX2V 8步/AnyFlow2 4步/Pika Flex 6步/CZX 15步/原生 25步/pi-H3 4步),**六卡下方以分隔線顯示「🎒 我的工作流」**(個人倉庫儲存的工作流逐項列出:名稱/模式徽章/家族/縮圖,點擊即套用;選中項記憶於瀏覽器,**F5 重新整理後自動還原該工作流的家族/模式與全部參數**;點家族卡或「一鍵恢復預設」清除選中,「💾 儲存為工作流」與「🎒 個人倉庫 › 📥 導入測試台」也會設為當前選中),每張卡 FL2VA/REF2VA 雙模式,參數 = 17862 /api/preview-cmd 權威解析(INT4 底座 + dit=w4a8 + vae-dec=int8 + LoRA :branch;pih3 用 INT8 底座 + 17gb + 強制單次直出);REF2VA 模式附「參考媒體」拖拉框(≤9 圖 + 1 影片,↑↓ 調序 = `<Picture N>`,可開關是否送出)**與 RefMod 掛載**(`🧬 選擇 RefMod…`**彈窗**以**網格縮圖**列出已編譯 RefMod(只顯示縮圖+名字,點卡片掛上/取消,✓ 標記選中),提交以 `name:強度:copies` 隨 `--refmod` 送出,角色一致性;已選 RefMod 在卡片區以**縮圖**顯示,**縮圖下直接調每項獨立強度/COPIES**(1.0=完全保留;0.7=釋放動作;copies=重複掛載次數;無需回到彈窗),可 ✕ 移除;選擇保留於家族/模式切換,並連同每項強度/COPIES 納入工作流快照);LoRA 獨立一列可疊加(第一條=主、其後=副,每條可選 fold/branch/ref);完整進階參數(分窗/blend/rope、Spark tau/warmup/min-rows、ref-cache/ref-vlm-drop、**ref-tokens 參考 token 剪枝**(full/codec/pcrg + `:drop[:sigma]` 後綴,codec 需 CodecOPSD `:ref` LoRA)、**ref-mask 前景保留遮罩**(路徑輸入或 📁 上傳)、cuda-graph、VRAM budget、pix-fmt、附加 CLI)留空即不傳,ref-tokens/ref-mask 跨家族/模式切換保留並納入工作流快照;一鍵恢復全部預設(含配方外的長寬比/種子/分窗等;提示詞與參考檔保留),輸入提示詞即可出片;**💾 儲存為工作流**把當前全部參數(家族/模式/LoRA/取樣/進階,不含提示詞與參考檔)存入「🎒 個人倉庫」,並可隨時從下拉**📥 導入(疊加)**覆蓋回當前參數。**參數所見即所送**:底座/DWD/LoRA 即使未被模型掃描列出也會以「(配方)」選項顯示並實際發送;解析度階梯固定 0.4/0.5/0.98MP 三檔;測試台永不繼承全域 default_preset;切換家族/模式會 toast 提示參數已重置為該配方(CZX=0.5MP·15s,其餘=0.98MP·5s);**可選超分(接力)**:勾選後主生成任務完成時自動發起獨立 `--upscaler` 任務(RelayVSR ×2/×4、SeedVR2 3B/7B,倍率/權重精度/關鍵影格間隔可調,目標尺寸即時顯示)—— 兩任務不同時佔用顯存(等效 Hard Reload),超分輸出進作品庫,命令預覽同時顯示兩段指令;超分設定一併存入「儲存為工作流」快照;**音訊軌模式**四檔(AI 生成 32kHz 立體聲/繼承參考影片原聲/上傳外部音軌驅動/靜音輸出);**RefMod 掛載附強度/COPIES 設定**(卡片下方兩欄,套用到所有勾選卡片 → `name:強度:copies`,提交與預覽實際使用,並納入工作流快照);**📋 自訂提示詞快速填入**(提示詞卡右上按鈕開彈窗,列表一鍵「填入/附加」;「＋ 儲存目前提示詞」同時保存**原始、優化英文、中文譯本三份**(列表標「📚 三段」),「填入」時三份一起帶回提示詞/優化/譯文欄,「附加」只追加原始;資料與「🎒 個人倉庫 › 自訂提示詞」相通,`prompts.saved` 可選 `en`/`zh` 欄位,編輯(text/label)不會丟失);**提示詞左右兩欄 + LLM 優化**:左欄原始提示詞、右欄優化提示詞,LLM 下拉選設定檔,「✨ 優化提示詞」依當前模式送 LLM——FL2VA=詳細補全,REF2VA=MiniMax 六段式重寫,**自動附帶已掛參考媒體清單(<Picture N> 標籤)與 RefMod 強度脈絡**,**「分段」下拉 = || 長片分段數(自動 = 分窗「自訂」時按窗數,否則 1 段;手動選 N≥2 會即時反推窗幀——取「17k+5」中 ≥(frames+(N−1)×重疊)/N 的最小值——並自動把分窗設為自訂 N 窗對齊,時長不足時提示最多可切窗數;LLM 輸出 N 個自足完整結構塊、段間以單獨一行 ` || ` 分隔,對應引擎 per-window beats 語義,每段含自己的主體/標籤/時間;推理模型自動提高輸出額度)**,並一併生成**中文譯本**(譯的是**優化後英文結果**,非原始提示詞;右欄上方 **EN/中文 TAB 切換**,提交以英文為準);**提交自動採用右欄英文版**(為空才回退左欄原始提示詞,無需手動套用),以英文優化結果提交時中文譯本存入作品 meta;兩段優化模板在「⚙ 系統設置 › ✍ 提示詞優化」可修改/儲存/恢復默認(佔位符 {{prompt}}/{{seconds}}/{{refs}}/{{refmods}};模板含 ===ZH=== 分隔行要求即產生譯文);優化行為說明(自動採用英文、譯本語義、CFG 限制、首尾幀指引)收進「?」懸浮提示,不再佔用卡面,完成狀態精簡為「✅ 優化完成(EN + 中文譯本)」。**右側成品欄**(黏性欄位:任務完成後直接播放影片、顯示真實 seed/用時/提示詞摘要,附「ℹ️ 詳細 / 📂 開資料夾 / → 作品庫」與本次會話成品歷史,超分接力完成後同樣顯示);**執行卡移至右欄成品上方**(生成 / 🌊 多流生成 / 取消 / 即時日誌放在成品欄頂部;**命令預覽默認打開、無按鈕**——進入測試台即生成完整指令,任何參數變動自動更新,右欄在窄螢幕自動改為整排堆疊不再隱藏);**參數卡三欄佈局**(輸出規格 / 模型 / 採樣參數 / 進階(分窗·Spark·核心加速) / 超分一律三欄排列;「模型進階(量化/DWD)」與「進階(分窗…)」兩區不再摺疊,直接展開可見);**🧹 清空鍵**(提示詞卡表頭「📋 自訂提示詞」右側:清空三欄提示詞前,**默認先把現有內容自動保存**到「自訂提示詞」——原始+英文+中文三份**加上目前 RefMod 掛載(名稱/強度/COPIES)**,標籤「清空前自動保存」,列表以 🧬 徽章標示;「填入」時三份帶回並**自動掛回 RefMod**;保存失敗則不清空);**🌊 多流生成**(生成按鈕旁:彈窗列出**所有工作流**——6 張內建家族卡(按當前模式的配方)+「🎒 我的工作流」個人倉庫快照,可多選一次全部提交(單 GPU 串行;提示詞/參考媒體/RefMod 用目前畫面內容,Seed 相同可公平比較;提交後界面自動還原);每個成品的 **meta.json 記錄來源工作流 `flow` 與批次 `flow_batch`**,成品列表以 🌊 徽章、詳細欄以「工作流」列顯示;多流提交不含超分接力);**⚖ 比較**(成品欄表頭:彈窗以網格顯示本次會話全部成品,「▶ 全部播放(從頭) / ⏸ 全部暫停」同時控制所有影片,預設靜音避免多軌混音、可「🔊 全部開聲」逐一对比,方便肉眼比較各工作流表現;**改版後為滿屏不滾動**,依影片數量自動選最貼近螢幕的列/欄等比例鋪滿;每支影片左上標工作流、左下顯示 **seed · 生成耗時 · 分辨率 · 步數/取樣器 · 已掛 RefMod**,右下有**獨立聲音開關**(開一支會自動靜音其餘,避免疊音);底部固定一條**聯動播放/停止 + 進度條 + 循環**;彈窗打開**預設循環並自動聯動播放**,以第一支為時鐘,其餘漂移 >0.35s 自動拉回;**Esc 可關閉**)
- **個人倉庫**(🎒 分頁):縮圖卡片式管理你的 **RefMod**(**點縮圖/卡片或「📋 參數」彈窗顯示完整參數**:種類(v1–v5)、dtype、latent shape、token 數、檔案大小、refmod_meta 原始欄位、bundle 逐成員(圖/音/影、來源 shape、取樣率、描述);卡面直接標 `kind vX`、dtype 與描述,無描述會紅字提示;)(用於 REF2VA 多參考/角色一致性;右上「➕ 編譯新 RefMod」打開**編譯器彈窗**,縮圖 = 編譯時第一張參考圖,可「→ 到生成頁使用」自動切到多參考並勾選、刪除)與**自訂工作流**(測試台儲存的參數快照;📥 導入測試台(疊加)、✏️ 改名、刪除)與**自訂提示詞**(常用提示詞模板完整管理:表單新增/編輯/刪除,與提示詞庫及測試台快速填入同一份資料 `prompts.saved`,`PUT /api/prompts/{kind}/{id}`)。三個子頁切換,完整新增/刪除功能;工作流為每用戶資料(`user_data.benchflows`)
- **🧩 Comfy 伺服器設定**(系統設置 › Comfy):登記多個 Comfy 伺服器(名稱 / IP·主機名 / Port / HTTPS),可直接貼 `http://192.168.1.8:8188` 自動拆主機與端口;圓鈕選一個**默認**;**每台 Comfy 各自**有「♻ 常駐(不釋放) / ♻ 完成即釋放」下拉(後者 = 該伺服器在每次任務完成/失敗/取消後,背景 `POST /free` 卸載模型 + 清顯存快取,把 VRAM 還給其他程式;下一次生成自動重新載入;純背景、不影響任務結果;也可在新增/編輯表單設定),面板另有「♻ 立即釋放全部(測試)」;每筆可「測連線」(打 `/system_stats` 取 Comfy 版本 / GPU / 顯存空閒,舊版自動退回 `/object_info`,3–10 秒超時、不佔 GPU)。設定存 `kietela_config.json`(`comfy_servers`(每筆含 `free_after`) / `comfy_default`);REST `GET|POST /api/comfy/servers`、`POST /api/comfy/test`(表單草稿或已存 `sid` 皆可測)、`POST /api/comfy/free`(手動/全部釋放);測試 `tests/_smoke_comfy.py` 27 斷言。只做連線設定,不啟動或安裝 Comfy。
- **系統設置**(經右上角用戶選單進入,不再佔用導航列):左側子菜單切換 9 個面板 —— **LLM 測試台**(Prompt/AI Reply 並排,可選任一設定檔直測)、**LLM 多設定檔管理**(名稱/API Base URL/API Key/取得模型/測試連接,默認檔供 AI 寫提示詞/潤飾/影像分析;未設定時沿用舊版單一設定)、**✍ 提示詞優化**(測試台兩段 LLM 優化模板原文:FL2VA 詳細補全 / REF2VA MiniMax 六段式重寫,佔位符 {{prompt}}/{{seconds}}/{{refs}}/{{refmods}},可更改保存或一鍵恢復默認,存於 `kietela_config.json`)、**系統日誌**、**庫管理**(原 📚 分頁:工作流卡/ComfyUI 匯入、RefMod 編譯器(彈窗)與管理、提示詞庫、上傳素材)、**系統模型**(原 🖥 分頁:doctor/模型掃描/下載/量化/Preset/引擎設定)、**Serve**(原 🖧 分頁)、**MCP API**(原 🔌 分頁)、**一鍵重啟 WEBUI**(os.execv 原地重啟,同一視窗與 port)。當前面板記憶於用戶設置
- **系統監控(右上角)**:常駐顯示 **CPU% / GPU% / 顯存 已用/總量G / 內存 已用/總量G** 四條迷你進度條(`GET /api/sysmon`;ctypes GetSystemTimes/GlobalMemoryStatusEx + nvidia-smi(utilization.gpu),零新依賴;前端 5 秒輪詢,窄螢幕自動隱藏)
- **更新檢查**(系統設置 › 🔄):兩個目標 —— **系統更新**(KIETELA 倉庫,默認 `https://github.com/frankiecsy-lab/KIE_TELA`)與**引擎更新**(tela,默認 `https://github.com/sfumato-ai/tela`);**URL 可輸入自訂**(私有 fork/鏡像亦可,`.git` 後綴自動剝除)。走 `api.github.com` 取 latest Release(無 Release 退回 Tags),顯示 目前版本 → 最新版本、是否可更新、發布日期與 Release 說明,一鍵開 Release 頁/倉庫;引擎當前版本以 `tela --version` 讀取(不佔 GPU),URL 記憶於 `kietela_config.json`
- **引擎直接更新**(系統設置 › 🔄 › ⬇ 直接更新引擎):後台執行緒一鍵完成 —— 依現 engine_path 變體(cu134/cu128/通用)自動選對應 `tela-windows-x86_64*.zip` → 串流下載(進度 MB/百分比,前端輪詢)→ **SHA256SUMS 校驗** → 解壓安裝到現引擎同級目錄 `<dist>-<版本>` → **自動切換 engine_path**(舊版保留原目錄可回滾);佇列有任務執行中會拒絕;完成後新任務即刻用新引擎(無需重啟 WEBUI)
- **系統日誌**(系統設置 › 📜):所有使用者操作落庫(`kietela_auth.db.events`)—— 登入/登出/改密、任務提交/完成/失敗/取消、引擎設定修改、服務重啟、serve 啟停、作品刪除、佇列清歷史、MCP 工具呼叫。支援**關鍵字搜尋、類別/級別(info/warn/error)/用戶過濾、新舊排序、筆數選擇、一鍵清空**;超過 20000 筆自動丟棄最舊
- **登入(JWT)**:開啟頁面先顯示登入框(僅帳號/密碼+訊息,無註冊)。帳號存 SQLite(`kietela_auth.db`,首次啟動自動建立),密碼 PBKDF2 雜湊;登入發 **access token**(HS256 JWT,預設 60 分)+ **refresh token**(預設 30 天,落庫、每次刷新輪換、登出即撤銷)。前端 401 自動用 refresh 換新並重試,失效才跳回登入框;SSE 日誌串流以 `?token=` 帶 token。`/api/status`、靜態資源與 `/mcp`(MCP 客戶端)保持開放。登入後右上角顯示**用戶名膠囊**,下拉選單含「👤 帳號設置」(獨立頁面:帳號資訊 + 更改登入密碼,同時寫回 `kietela_config.json`)、「⚙ 系統設置」與「⎋ 登出」。預設帳號 **admin / kietela**,在 `kietela_config.json` 改 `login_user`/`login_password`(重啟生效)、`access_ttl_min`/`refresh_ttl_days` 調效期、`auth_enabled:false` 可完全關閉登入。零新依賴(stdlib sqlite3 + hmac 手刻 JWT)
## 啟動
雙擊 `啟動KIETELA.bat`(或 `python run_kietela.py`)。
預設 http://127.0.0.1:17871(port 被佔用會自動往後找)。
需求:Windows + NVIDIA RTX 30/40/50(≥12GB VRAM 跑 0.98MP)、Python 3.9+、`pip install fastapi uvicorn requests`、ffmpeg 在 PATH。
## 每用戶資料
所有資料以使用者分離存放於 `kietela_auth.db`(與帳號同庫,零新依賴):
- **作品庫**:每個作品只有擁有者看得到(`works` 表:檔名→用戶;任務完成自動登記擁有者,既有舊檔一次性補登記給預設帳號);每個作品有「ℹ️ 詳細」完整資料(meta.json 全文:提示詞/參數/引擎計算/耗時/GPU)
- **提示詞庫 / 工作流卡 / 自訂工作流**:每用戶獨立(`user_data` 表;舊 prompts.json/recipes.json 開機自動遷移;「🎒 個人倉庫」的自訂工作流存於 `user_data.benchflows`)
- **介面設置自動保存**:語言、深色模式、上次分頁、系統設置子面板(`user_settings` 表;登入後以 DB 為準,localStorage 僅作登入前快取)
- MCP / 關閉登入等無用戶情境 → 自動歸屬預設帳號(`login_user`)
## 檔案結構
```
KIE_TELA\
├── app.py               # 路由層(HTTP + MCP;邏輯全在 kietela/)
├── kietela\             # config / engine / jobs / library / llm / sysmon / auth / userdata / logdb / downloader / mcp / serve
├── static\index.html    # 前端(單檔,繁中源文;導航 6 分頁 gen/lib/queue/repo/term/bench,庫管理與系統功能全收在 ⚙ 系統設置子菜單)
├── static\i18n.js       # 三語引擎(繁/简/EN 即時翻譯,詞典+逐字表+正則,勿手動改介面字串以外的部分)
├── mcp_stdio_bridge.py  # MCP stdio → HTTP 橋接
├── run_kietela.py       # 啟動器
├── 啟動KIETELA.bat       # 雙擊啟動
├── HANDOVER.md          # 交接文件(架構、引擎知識、測試記錄)
├── kietela_config.json  # 設定(首次儲存後產生;含登入帳號/密碼)
├── kietela_auth.db      # SQLite(首次啟動自動建立):帳號 / refresh token / 每用戶資料 / 系統日誌 events / 佇列任務 tasks
├── official_docs\       # 官方文件快照(README/cli.md/refmod.md)
└── outputs\             # videos/ images/ imgswaps/ vid2txt/ downloads/ shots/ clips/ edits/ swaps/ upscale/ uploads/ logs/ cache/ thumbs/
```
## 引擎呼叫方式(核心)
```
tela.exe render
  --checkpoint minimax_h3_fl2va_pruned_int8_convrot.safetensors
  --lora minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors:1
  --quant vae-video-dec=int8 --spark on --sampler euler --cfg 1.0 --shift 6/3 --steps 8
  --size 1312x736 --frames 124 --audio generate
  --crf 16 --pix-fmt yuv420p --seed -1 --preview off
  --prompt @<utf8檔> -o <out.mp4>
```
環境變數:`CUDA_DEVICE_ORDER=PCI_BUS_ID`、`TELA_MODELS=<模型目錄>`、`COMFYUI_MODELS=<模型目錄>`(render 模型根目錄走環境變數,沒有 `--models`)。
其他模式加:`--first-frame/--last-frame`、`--ref path[:size][:w<spec>]`、`--image-vae auto`、`--canvas/--mask/--denoise/--facefix`、`--preset viggle-remake`、`--refmod name[:strength[:copies]]`、`--shots @json`、`--guides file`、`--upscaler spec:mods`、`--request file`。
## MCP 客戶端設定
**① Streamable HTTP**
```json
{ "mcpServers": { "kietela": { "url": "http://127.0.0.1:17871/mcp" } } }
```
**② stdio 橋接(Claude Desktop 等)**
```json
{
  "mcpServers": {
    "kietela": {
      "command": "python",
      "args": ["D:\\Projects\\KIE_TELA\\mcp_stdio_bridge.py", "--url", "http://127.0.0.1:17871/mcp"]
    }
  }
}
```
**29 個工具**:`kietela_capabilities / doctor / generate_video / generate_image / generate_imgswap / kietela_vid2txt / download_url / kietela_split_shots / kietela_trim_video / kietela_edit_image / generate_swap / generate_upscale / render_request / extract_last_frame / task_status / queue_list / task_cancel / history_list / refmod_create / refmod_list / refmod_delete / quantize / presets_list / serve_status / serve_start / serve_stop / downloads_catalog / download_start / video_to_depth`。
Agent 流程:`kietela_generate_video` → `task_id` → `kietela_task_status` 輪詢 → 檔案在 `outputs\videos\`。
## 疑難排解
- **VRAM 不足(preflight OOM)**:引擎會列佔用程序(LM Studio、strata.exe、瀏覽器、DJI Studio…)。先卸載 LM Studio 模型或關閉程式;以「系統模型→tela doctor」的 CUDA 空閒為準(nvidia-smi 在 WDDM 下可能不同)。空閒 ≥12GB 再跑 0.98MP;6GB 用 0.4MP。
- **生成很慢**:tela 會串流溢出到 NVMe 不 OOM,但 RAM 越緊越慢。
- **引擎找不到**:設定頁填 `engine_path`(預設 `D:\tela\tela-windows-x86_64-cu134\bin\tela.exe`)。
- **Remake 模式要先下載**:下載目錄 →「Viggle-Remake INT4」⬇(非 GPU 任務,可邊跑邊下載)。
- **Native 25步+TeaCache 卡報錯**:`--step-cache` 旗名未官方確認(v0.5.18 有 `--step-cache` 但未確認值),刪除該卡 extra_args 即可。
- **新引擎功能警告**:v0.3.0 支援的某些旗標(--upscaler/--plato-key/res_2s/swiglu-quant/spark-tuning 等)為較新引擎功能,v0.5.18 未列;命令預覽會顯示警告但不阻擋。
- **中文提示詞**:全程 UTF-8(prompt 經 @file),無需調整。
## 授權與聲明
- 推理引擎 tela:sfumato-ai/tela,**BUSL-1.1**(個人/學術/<$1M 商業用途免費)。
- 本專案為獨立實作,未使用 Tela-H3-Studio / tela-studio 原始碼;模型權重各有其授權,本專案不含任何權重。
- 與 MiniMax、sfumato AI、Viggle 無官方關聯。
