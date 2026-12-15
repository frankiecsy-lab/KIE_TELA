/* KIETELA i18n — 繁體(zh-Hant) / 简体(zh-Hans) / English 三語切換
 * 原理:介面原始字串為繁體;繁→簡用「詞組優先 + 逐字表」;EN 用「精确字典 → 正則模式 → 短語貪婪替換」。
 * 以 MutationObserver 覆蓋所有動態渲染;原始文字以 WeakMap 快取,切回繁體即完整還原。
 * 語言偏好存 localStorage.ktLang。跳過 .cmdbox/pre/code(命令與引擎輸出)。 */
(function () {
  "use strict";

  /* ---------- 繁 → 簡 ---------- */
  const T2S_PHRASES = [
    ["佇列", "队列"], ["隊列", "队列"], ["資料夾", "文件夹"], ["影片", "视频"],
    ["音訊", "音频"], ["唯讀", "只读"], ["欄位", "字段"], ["套用", "应用"],
    ["潤飾", "润色"], ["清單", "列表"], ["視窗", "窗口"], ["記憶體", "内存"],
    ["遮罩", "蒙版"], ["貼上", "粘贴"], ["螢幕", "屏幕"], ["滑鼠", "鼠标"],
    ["軟體", "软件"], ["硬體", "硬件"], ["資訊", "信息"], ["檔案", "文件"],
    ["網路", "网络"], ["程式", "程序"], ["介面", "界面"], ["預覽", "预览"],
  ];
  const T2S_FROM = "並佇佔併來個傳優儲內刪動務匯參啟單圖執報夾實寫寬對帶幀庫張後徑從態憶戶掃換損擇擊敗數時暫書會條構樂標樣橋檔檢欄權歷沒減測潤為無狀獨環發確稱範籤約級組結給統經綴線編繪繼續臉與蓋號裡製複見視覽訂計訊記設許詞試誌認語誤說調請證譯議讀變貼資軌較載輯這連進運遞選釋錄錯鍵鐘長開閒關陣階際隨靜頁須預頭頻題類顯飾駐驗體點齊們據應當過於間識碼項種細節規則義順註備產創況難簡雜亂舊邊遠離閉鎖緩滿夠儘誰嗎麼裏衝觸饋佈絕斷簽處補價費達網絡畫虛擬軟隊拢钮浏账钥總彙毕丢弃挡虽却导溃顿着幾該";
  const T2S_TO = "并伫占并来个传优储内删动务汇参启单图执报夹实写宽对带帧库张后径从态忆户扫换损择击败数时暂书会条构乐标样桥档检栏权历没减测润为无状独环发确称范签约级组结给统经缀线编绘继续脸与盖号里制复见视览订计讯记设许词试志认语误说调请证译议读变贴资轨较载辑这连进运递选释录错键钟长开闲关阵阶际随静页须预头频题类显饰驻验体点齐们据应当过于间识码项种细节规则义顺注备产创况难简杂乱旧边远离闭锁缓满够尽谁吗么里冲触馈布绝断签处补价费达网络画虚拟软队拢钮浏账钥总汇毕丢弃挡虽却导溃顿着几该";
  let CHARMAP = null;
  function charmap() {
    if (!CHARMAP) { CHARMAP = {}; for (let i = 0; i < T2S_FROM.length; i++) CHARMAP[T2S_FROM[i]] = T2S_TO[i]; }
    return CHARMAP;
  }
  function toSimp(s) {
    for (const [a, b] of T2S_PHRASES) if (s.indexOf(a) >= 0) s = s.split(a).join(b);
    const m = charmap();
    return Array.from(s).map(c => m[c] || c).join("");
  }

  /* ---------- English ---------- */
  const EN_EXACT = {
    /* header / nav */
    "KIETELA WEBUI — tela 工作台": "KIETELA WEBUI — tela workbench",
    "tela · MiniMax-H3 工作台 v0.3.0 · 完整對照官方說明書": "tela · MiniMax-H3 Workbench v0.3.0 · Full official manual coverage",
    "載入中…": "Loading…", "主題": "Theme", "介面語言": "Interface language",
    "顯示": "Display", "文字大小": "Text size", "黑暗模式": "Dark mode", "預覽": "Preview",
    "繁體中文": "Traditional Chinese", "简体中文": "Simplified Chinese",
    "通知音": "Sound", "提示音": "Notification sounds",
    /* login */
    "KIETELA 登入": "KIETELA Login", "請輸入帳號與密碼以繼續": "Sign in to continue",
    "帳號": "Username", "密碼": "Password", "登入": "Sign in", "⎋ 登出": "⎋ Sign out", "登出": "Sign out",
    "請輸入帳號與密碼": "Please enter username and password", "❌ 登入失敗": "❌ Login failed",
    "帳號或密碼錯誤": "Wrong username or password",
    "⚠ 登入已失效,請重新登入": "⚠ Session expired — please sign in again",
    /* user menu / account settings */
    "帳號選單": "Account menu", "已登入": "Signed in", "👤 帳號設置": "👤 Account Settings",
    "帳號設置": "Account Settings", "更改登入密碼": "Change Login Password", "更改密碼": "Change Password",
    "當前密碼": "Current Password", "新密碼": "New Password", "確認新密碼": "Confirm New Password",
    "請輸入當前密碼與新密碼": "Please enter current and new passwords",
    "新密碼至少 4 個字": "New password must be at least 4 characters",
    "兩次新密碼不一致": "New passwords do not match",
    "✅ 密碼已更改": "✅ Password changed", "當前密碼錯誤": "Current password is wrong",
    "帳號資訊": "Account Info", "本地單一帳號 · 資料存放於 kietela_auth.db": "Local single account · data stored in kietela_auth.db",
    "登入密碼已更新(同時寫入 kietela_config.json)": "Login password updated (also written to kietela_config.json)",
    /* work detail modal */
    "ℹ️ 詳細": "ℹ️ Details", "基本資訊": "Overview", "類型": "Type", "建立時間": "Created",
    "完成時間": "Finished", "耗時": "Elapsed", "任務 ID": "Task ID",
    "引擎計算結果": "Engine Computed", "生成參數": "Generation Parameters",
    "解析度": "Resolution", "潛空間二采": "Latent Second Pass",
    "TELA 指令": "TELA Command", "複製指令": "Copy Command",
    "複製提示詞": "Copy Prompt", "只能刪除自己的作品": "You can only delete your own works",
    "🎬 生成": "🎬 Generate", "⚡ 生成": "⚡ Generate", "🎬 導演台": "🎬 Director", "導演台": "Director",
    "導演台 — 多鏡頭調度與成片時間軸(即將推出);此頁為佔位,功能開發中。「生成」頁仍可在作品庫「→ 重跑」、提示詞庫「已帶入」與 RefMod「到生成頁使用」等处到達。":
      "Director desk — multi-shot scheduling and final-cut timeline (coming soon); this page is a placeholder under development. The Generate page remains reachable via Library \"→ Rerun\", prompt library \"Loaded\", and RefMod \"Use on Generate page\".",
    "🗂 作品庫": "🗂 Library", "⚙️ 佇列 ": "⚙️ Queue ",
    "📚 庫管理": "📚 Library Manager",
    "🖥 系統模型": "🖥 System & Models", "🔌 MCP API": "🔌 MCP API",
    /* modes / submodes */
    "影片(文生/首尾幀/多參考/分鏡)": "Video (T2V/First-Last/Multi-Ref/Storyboard)",
    "靜態圖(H3-Image)": "Image (H3-Image)", "角色替換(Ref2VA/Viggle)": "Character Swap (Ref2VA/Viggle)",
    "放大(RelayVSR/SeedVR2)": "Upscale (RelayVSR/SeedVR2)", "潜空间 Request": "Latent Request",
    "文生視頻": "Text to Video", "靜態圖 H3-Image": "H3-Image Still", "2D/3D 放大": "2D/3D Upscale",
    "▶ 提交生成": "▶ Submit", "▶ 提交放大": "▶ Submit Upscale", "▶ 提交 Render": "▶ Submit Render",
    "模式": "Mode", "文生 T2V": "Text T2V", "首尾幀 FL2VA": "First/Last FL2VA", "多參考 Ref2VA": "Multi-Ref Ref2VA",
    /* prompt area */
    "提示詞(可用 || 分段控制 Context Window beats)": "Prompt (use || to split Context Window beats)",
    "例:girl walking through a neon-lit rainy street at night, cinematic…\n多參考時引用 <Picture 1>、<Video 1>;對白用 <d>…</d>":
      "e.g. girl walking through a neon-lit rainy street at night, cinematic…\nIn multi-ref mode cite <Picture 1>/<Video 1>; dialogue in <d>…</d>",
    "✨ AI 寫提示詞": "✨ AI Write Prompt", "🪄 潤飾": "🪄 Polish", "💾 存提示詞": "💾 Save Prompt",
    "負向提示詞": "Negative Prompt",
    /* swap */
    "角色設定圖 <Picture 1>": "Character Sheet <Picture 1>", "上傳設定圖/人臉": "Upload sheet/face",
    "動作參考影片 <Video 1>": "Motion Reference <Video 1>", "上傳參考影片": "Upload reference video",
    "guide :Xmp(選填,remake 預設 1:1 cover-crop)": "guide :Xmp (optional; remake defaults to 1:1 cover-crop)",
    "附加參考(選)": "Extra references (optional)", "上傳": "Upload", "變體": "Variant",
    "Swap(Ref2VA 經典替換)": "Swap (classic Ref2VA)", "Edit(Ref2VA 經典剪辑)": "Edit (classic Ref2VA)",
    "音訊": "Audio", "keyframe-until(0..1,remake 常用 0.9)": "keyframe-until (0..1, remake often 0.9)",
    "pins(例 f0,none;空=不傳)": "pins (e.g. none,0; empty = omit)",
    /* video / image / upscale / request fields */
    "首幀 / 尾幀": "First / Last frame", "首幀": "First frame", "尾幀": "Last frame",
    "上傳參考圖/影片/音訊": "Upload refs (image/video/audio)", "時長:": "Duration:", "MP 階梯": "MP ladder",
    "主體/人臉參考(選)": "Subject/face reference (optional)", "👁 AI 分析→提示詞": "👁 AI Analyze → Prompt",
    "auto(優先用 ostris 2D)": "auto (prefer ostris 2D)", "off(强制 3D Video VAE)": "off (force 3D Video VAE)",
    "⚠ 較新引擎功能:--upscaler(RelayVSR/SeedVR2)在 v0.5.18 不存在,提交後引擎會報 unknown option — 需升級引擎才可用。":
      "⚠ Newer engine feature: --upscaler (RelayVSR/SeedVR2) does not exist in v0.5.18; the engine will report unknown option — upgrade the engine first.",
    "輸入圖/影片(保留原始 FPS 與音軌)": "Input image/video (keeps source FPS & audio track)",
    "修飾(例 quant=bf16 或 x4:vae=...)": "Modifiers (e.g. quant=bf16 or x4:vae=…)",
    "潜空间模式:": "Latent mode:", " — 吃预编码 request 檔。": " — consumes a pre-encoded request file.",
    "輸出檔名(outputs/latents/)": "Output filename (outputs/latents/)", "latent_自動.safetensors": "latent_auto.safetensors",
    "dit 量化": "dit quant", "text 量化": "text quant",
    /* size / batch */
    "長寬比": "Aspect ratio", "批次張/部數": "Batch count", "批次 Seed": "Batch seed",
    "各自隨機": "Random each", "遞增固定": "Increment fixed",
    /* advanced */
    "進階(preset / checkpoint / LoRA / 取樣 / 量化 / 記憶體 / 参考 / 分窗 / 局部重繪 / 分鏡 / 輸出)":
      "Advanced (preset / checkpoint / LoRA / sampling / quant / memory / refs / windowing / inpaint / storyboard / output)",
    "Preset(官方 key=value 預組;選了就不發 checkpoint/LoRA/steps/sampler,除非勾覆蓋)":
      "Preset (official key=value bundle; selecting one omits checkpoint/LoRA/steps/sampler unless override is checked)",
    "(不使用 preset)": "(no preset)", " 明確覆蓋模型參數": " Explicitly override model params",
    "模型與取樣": "Model & Sampling", "Checkpoint(「(預設)」=依模式用設定值)": "Checkpoint (\"(default)\" = per-mode configured value)",
    "CFG(分窗/DWD 必須 1.0)": "CFG (windowed/DWD must be 1.0)", "Shift(vid/aud)": "Shift (vid/aud)",
    "LoRA(可多條;:fold 需 INT8/BF16 base,INT4/NVFP4 用 :branch)": "LoRA (multiple allowed; :fold needs INT8/BF16 base, INT4/NVFP4 use :branch)",
    "+ 新增 LoRA": "+ Add LoRA", "Sigmas knots(官方 6 組一鍵)": "Sigmas knots (6 official one-click presets)",
    "Spark 微調": "Spark tuning", "🆕新引擎": "🆕New engine", "🆕?": "🆕?",
    "量化(--quant part=type,可重複;官方 7 部位)": "Quantization (--quant part=type, repeatable; 7 official parts)",
    "(不傳)": "(omit)", "(預設)": "(default)",
    "引擎 assets/ 自帶 h3-act-scales;INT4 ckpt 預設 w4a8、NVFP4 預設 nvfp4":
      "Engine assets/ bundles h3-act-scales; INT4 ckpt defaults to w4a8, NVFP4 to nvfp4",
    "記憶體 / 效能": "Memory / Performance", "spill-dir(NVMe 溢出)": "spill-dir (NVMe spill)",
    "capture-hessians(量化校)": "capture-hessians (quant calibration)", "text-encoder(「自動」=tela 依 GPU 選最佳)": "text-encoder (auto = best for your GPU)", "(自動 — tela 依 GPU 選最佳)": "(auto — tela picks the best for your GPU)", "(不使用 DWD)": "(no DWD)",
    "dwd-adapter(需 cfg 1.0 且不分窗)": "dwd-adapter (needs cfg 1.0 and single-pass)",
    "参考系統(--ref 后缀 :size / :w spec)": "Reference system (--ref :size / :w suffixes)",
    "(預設 full)": "(default full)", "codec(需 CodecOPSD :ref LoRA)": "codec (requires CodecOPSD :ref LoRA)",
    "ref-mask(路徑/off)": "ref-mask (path/off)",
    "分窗(Long Videos)": "Windowing (Long Videos)", "分窗": "Windowing",
    "單次直出(全片)": "Single pass (full clip)", "引擎自動分窗": "Engine auto-windowing", "自訂": "Custom",
    "引擎默認(不傳,自動分窗)": "Engine default (not sent, auto-windowing)", "單次直出(強制全片)": "Single pass (force full clip)",
    "window-blend(multistep 只能 pin)": "window-blend (multistep: pin only)",
    "計算:窗幀需對齊 17k+5(VAE 時間壓縮)→ 141、260、277、394…;總幀數=秒數×24.8 取整到 17k+5(30s=736f、60s=1484f)。提示詞 ≥2 段時會自動反推填入,通常不必手算":
      "Math: window-frames must align to 17k+5 (VAE temporal compression) → 141, 260, 277, 394…; total frames = seconds × 24.8 snapped to 17k+5 (30s=736f, 60s=1484f). With ≥2 prompt beats it is auto reverse-derived — no manual math needed",
    "計算:nW−(n−1)O ≥ 總幀數 且 O < W(n=窗數,W=窗幀)。同一時長、窗數不同則值完全不同:60s 7窗→260/39、4窗→394/…;30s 3窗→277/39。O 越大畫面越連貫(色偏越小),上限=覆蓋恰好等於總幀數":
      "Math: nW−(n−1)O ≥ total frames and O < W (n = windows, W = window-frames). Same duration with different window counts → entirely different values: 60s 7w→260/39, 4w→394/…; 30s 3w→277/39. Larger O = more coherent (less color drift); max = coverage exactly equals total frames",
    "分窗限制:cfg 必須 1.0;keyframe-until 必須 0;ref-cache/step-cache 自動停用":
      "Window limits: cfg must be 1.0; keyframe-until must be 0; ref-cache/step-cache auto-disabled",
    "局部重繪 / FaceFix": "Inpainting / FaceFix", "上傳底影片/圖 canvas": "Upload base canvas (video/image)",
    "上傳遮罩 mask(白=重繪)": "Upload mask (white = repaint)", "FaceFix(需 canvas+mask)": "FaceFix (needs canvas+mask)",
    "關": "Off", "開": "On", "否": "No", "是": "Yes",
    "RefMod(可重用主體 latent;name[:strength[:copies]])": "RefMod (reusable subject latents; name[:strength[:copies]])",
    "Ctrl 多選;在「庫管理 / 個人倉庫」的 RefMod 編譯器編譯": "Ctrl multi-select; compile in the RefMod compiler under Library Manager / My Repo",
    "分鏡 Storyboard(--shots @storyboard.json;引擎常駐逐鏡渲染並串接)": "Storyboard (--shots @storyboard.json; warm engine renders each shot and concatenates)",
    "📄 載入模板": "📄 Load template", "✓ 驗證": "✓ Validate", "💾 存檔並使用": "💾 Save & use", "或直接上傳 .json": "Or upload .json directly",
    "guides 批次(--guides list.txt;每條 guide 一個輸出;不能與 --ref 影片併用)": "Guides batch (--guides list.txt; one output per guide; cannot combine with --ref videos)",
    "上傳 guides.txt": "Upload guides.txt", "--name 模板(例 %date:yyyy-MM-dd%_%counter%)": "--name template (e.g. %date:yyyy-MM-dd%_%counter%)",
    "音軌 / 尺寸 / 輸出": "Audio track / Size / Output", "音軌檔(覆蓋音訊模式;": "Audio file (overrides audio mode; ",
    "修剪🆕": "Trim🆕", "上傳音軌": "Upload audio track",
    "顯式 W×H(32 倍數;留空用比例×MP)": "Explicit W×H (multiples of 32; blank = aspect × MP)",
    "CRF(0=無損)": "CRF (0 = lossless)", "附加 CLI 參數(shlex)": "Extra CLI args (shlex)", "例:--key value": "e.g. --key value",
    "📌 存為工作流卡": "📌 Save as workflow card",
    /* preview / cheat sheet */
    "命令預覽": "Command Preview",
    "模型根:TELA_MODELS(寫入)→COMFYUI_MODELS(唯讀回退);prompt @file UTF-8;單 GPU 序執行。":
      "Model roots: TELA_MODELS (write) → COMFYUI_MODELS (read-only fallback); prompt via @file UTF-8; single-GPU serial queue.",
    "提示詞速查": "Prompt cheat sheet",
    "· <b>[Shot 1]</b> 分段 · <b>&lt;Picture N&gt;</b> 參考圖 · <b>&lt;Video 1&gt;</b> 參考影片 · <b>&lt;Audio 1&gt;</b> 音軌": "",
    "· 對白 <b>&lt;d&gt;台詞&lt;/d&gt;</b> · 音樂結尾 <b>N/A</b>": "",
    "· <b>||</b> 分段控制 Context Window beats(寫了才分窗)": "",
    "· 時長自動對齊 17k+5 幀(≈24.8fps)": "",
    "· Swap 例:Replace the person in <Video 1> with the woman from <Picture 1>.": "",
    "分段": "segment", "參考圖": "ref image", "參考影片": "ref video", "音軌": "audio track", "對白": "dialogue",
    "台詞": "lines", "音樂結尾": "music ending", "寫了才分窗": "(windowing only when present)",
    "時長自動對齊": "duration auto-aligns to", "幀": "frames",
    "Ref2VA 建議六段式結構": "Ref2VA recommends the 6-part structure",
    /* library tab */
    "作品庫": "Library", "全部": "All", "影片": "Videos", "圖片": "Images", "替換": "Swaps", "放大": "Upscale",
    "📂 開啟資料夾": "📂 Open folder", "↻ 更新": "↻ Refresh",
    "尚無作品 — 到「生成」提交任務(VRAM 空閒時)": "No outputs yet — submit a job on the Generate tab (when VRAM is free)",
    "↻ 重跑": "↻ Rerun", "取尾幀": "Get last frame", "刪": "Del", "(無)": "(none)",
    /* queue */
    "任務佇列": "Task Queue", "⏸ 暫停佇列": "⏸ Pause queue", "▶ 繼續佇列": "▶ Resume queue",
    "⚙️ 佇列快速檢視": "⚙️ Queue Quick View", "佇列快速檢視": "Queue quick view", "↗ 完整佇列頁": "↗ Full queue page",
    "目前執行的任務可「⏹ 終止」;排隊中的可按 ↑↓ 調整順序或「✕ 取消」。狀態與進度每 3 秒自動更新;歷史與完整日誌請按「↗ 完整佇列頁」。":
      "Terminate the running task, or reorder (↑↓) / cancel (✕) queued ones. Status and progress refresh every 3 s; for history and full logs use ↗ Full queue page.",
    "⏹ 終止": "⏹ Terminate", "✕ 取消": "✕ Cancel", "目前執行中": "Running now",
    "載入佇列失敗": "Failed to load queue",
    "佇列是空的 — 目前沒有排隊或執行中的任務。": "Queue is empty — nothing queued or running.",
    "排隊中": "Queued", "生成中": "Generating", "已完成": "Done", "已取消": "Cancelled", "已中斷": "Interrupted", "失敗": "Failed",
    "🧹 清除歷史": "🧹 Clear history", "目前沒有任務。": "No tasks.", "取消": "Cancel", "開": "Open", "用時 ": "elapsed ",
    /* assets tab */
    "工作流卡": "Workflow cards", "📥 從 ComfyUI JSON 匯入": "📥 Import from ComfyUI JSON",
    "RefMod 編譯(tela refmod,GPU 任務)": "RefMod compile (tela refmod, GPU job)",
    "名稱(寫入 refmods/)": "Name (written to refmods/)", "標籤 --name": "Label --name", "⚙ 編譯": "⚙ Compile",
    "概念 --concept": "Concept --concept", "max-seconds(音訊上限)": "max-seconds (audio cap)",
    "frames(影片上限)": "frames (video cap)", "描述 --description": "Description --description",
    "上傳遮罩 mask(選;衰減背景 tokens)": "Upload mask (optional; attenuates background tokens)",
    "名稱": "Name", "大小": "Size", "尚無 RefMod": "No RefMods yet",
    "提示詞庫": "Prompt library", "已儲存": "Saved", "近期提交": "Recent", "使用": "Use", "空": "Empty",
    "上傳素材": "Upload media",
    "拖放或點擊上傳(圖/影片/音訊/遮罩/json → outputs/uploads)": "Drop or click to upload (image/video/audio/mask/json → outputs/uploads)",
    /* sys tab */
    "▶ 重新檢查": "▶ Re-check", "原始 JSON": "Raw JSON", "功能完整性檢查": "Feature completeness check",
    "🔍 檢查所有功能": "🔍 Check all features", "模型下載(官方目錄 · 非 GPU 任務)": "Model downloads (official catalog · non-GPU job)",
    "量化 Checkpoint(tela quantize)": "Quantize checkpoint (tela quantize)", "來源 checkpoint": "Source checkpoint",
    "輸出檔名": "Output filename", "自動 <name>-int4.safetensors": "auto <name>-int4.safetensors", "格式": "Format",
    "act-scales(引擎 assets/ 自帶)": "act-scales (bundled in engine assets/)", "(自動)": "(auto)",
    "hessians 目錄(Full-Hessian GPTQ)": "hessians directory (Full-Hessian GPTQ)",
    "lora 烘焙(逗號分隔檔名,可多條)": "lora bake (comma-separated names, multiple allowed)",
    "⚗ 量化(重 GPU,數十～上百分鐘)": "⚗ Quantize (heavy GPU, tens of minutes…)",
    "Preset(官方 --preset)": "Presets (official --preset)", "設定": "Settings", "路徑": "Paths",
    "引擎路徑 tela.exe": "Engine path tela.exe", "模型目錄(COMFYUI_MODELS,唯讀回退)": "Models dir (COMFYUI_MODELS, read-only fallback)",
    "TELA_MODELS(主要/寫入根;refmod 寫這裡)": "TELA_MODELS (primary/write root; refmods write here)",
    "(引擎預設 ~/.tela/models)": "(engine default ~/.tela/models)", "(引擎預設 ~/.cache/h3)": "(engine default ~/.cache/h3)",
    "ffmpeg 路徑(選;自動找能編 AAC 的)": "ffmpeg path (optional; auto-detects an AAC-capable one)",
    "生成預設": "Generation defaults", "預設時長": "Default duration", "預設比例": "Default aspect",
    "預設 MP": "Default MP", "預設生圖 MP": "Default image MP", "預設 Steps": "Default steps",
    "預設音訊": "Default audio", "預設 Preset": "Default preset", "預設 Checkpoint(影片 FL2VA)": "Default checkpoint (video FL2VA)",
    "預設 Checkpoint(Ref2VA/Swap)": "Default checkpoint (Ref2VA/Swap)", "預設 Checkpoint(生圖)": "Default checkpoint (image)",
    "效能/記憶體預設": "Performance/memory defaults", "輸出環境(TELA_OUTPUT_*)": "Output env (TELA_OUTPUT_*)",
    "關(不覆蓋)": "Off (no overwrite)", "tela serve(見「系統設置 › Serve」面板)": "tela serve (see the System Settings › Serve panel)",
    "LLM 助手(OpenAI 兼容)": "LLM assistant (OpenAI-compatible)",
    "API Base(例:https://api.deepseek.com/v1 或 http://localhost:1234/v1)": "API Base (e.g. https://api.deepseek.com/v1 or http://localhost:1234/v1)",
    "🔗 測試": "🔗 Test", "儲存設定": "Save settings", "模型掃描": "Model scan",
    "H3 checkpoints / LoRA / VAE 清單": "H3 checkpoints / LoRA / VAE list",
    /* serve tab */
    "tela serve — OpenAI 兼容常駐伺服器": "tela serve — OpenAI-compatible persistent server",
    "↻ 狀態": "↻ Status", "▶ 啟動 serve": "▶ Start serve", "■ 停止": "■ Stop", "📜 日誌": "📜 Logs",
    "啟動參數(未填用設定值)": "Launch args (blank = configured values)", "或 port": "or port",
    "(設定 serve_checkpoint)": "(settings serve_checkpoint)", "(與 checkpoint 二選一)": "(either this or checkpoint)",
    "(設定 serve_api_key)": "(settings serve_api_key)", "附加參數(shlex)": "Extra args (shlex)", "客戶端範例:": "Client example:",
    /* mcp tab */
    "MCP 端點(同 port Streamable HTTP)": "MCP endpoint (same port, Streamable HTTP)", "複製": "Copy",
    "▶ 測試 kietela_capabilities": "▶ Test kietela_capabilities", "↻ 工具清單": "↻ Tool list",
    "工具清單(22 個)": "Tool list (22 tools)", "工具": "Tool", "說明": "Description", "客戶端設定": "Client config",
    "② stdio 橋接(Claude Desktop 等)": "② stdio bridge (Claude Desktop etc.)",
    /* JS dynamic — exact */
    "已複製": "Copied", "提示詞是空的": "Prompt is empty", "標籤(可空):": "Label (optional):",
    "已存入提示詞庫": "Saved to prompt library", "給我一句想法(我會寫成 H3 提示詞):": "Give me an idea (I'll turn it into an H3 prompt):",
    "AI 撰寫中…": "AI writing…", "已生成": "Generated", "潤飾中…": "Polishing…", "已潤飾": "Polished",
    "先上傳一張參考圖": "Upload a reference image first", "AI 分析中…": "AI analyzing…", "已分析": "Analyzed",
    "已帶入": "Loaded", "參數已帶回(參考圖/音軌需重新上傳)": "Parameters restored (re-upload reference images/audio)",
    "尾幀任務已提交 → 存到 uploads/,生成頁可選作首幀": "Last-frame job submitted → saved to uploads/; pick it as a first frame on the Generate tab",
    "路徑不允許或不存在": "Path not allowed or missing", "已儲存工作流卡": "Workflow card saved",
    "(手動儲存)": "(manual save)", "貼上 ComfyUI workflow JSON:": "Paste ComfyUI workflow JSON:",
    "存為工作流卡?": "Save as workflow card?", "已匯入": "Imported", "工作流卡名稱:": "Workflow card name:", "我的工作流": "My workflow",
    "需名稱 + 至少一張參考": "Name + at least one reference required", "RefMod 編譯已入列": "RefMod compile queued",
    "模板已載入。欄位:": "Template loaded. Fields:", "(first_frame/last_frame 可用 prev/chain 串接)": " (first_frame/last_frame support prev/chain)",
    "量化是重 GPU 任務,可能數十～上百分鐘。確認?": "Quantization is a heavy GPU job and may take tens of minutes. Confirm?",
    "量化已入列": "Quantize queued", "停止 serve?(釋放常駐 GPU)": "Stop serve? (releases the resident GPU)",
    "啟動失敗": "Start failed", "初始化失敗:": "Init failed:", "已儲存(預設值立即生效)": "Saved (defaults take effect immediately)",
    "✓ 連線成功": "✓ Connected", "模型:": "Models:", "狀態": "Status", "引擎": "Engine", "模型": "Models",
    "檢查中…(約 20-60 秒)": "Checking… (about 20-60 s)", "檢查中…": "Checking…", "錯誤": "Error",
    "功能覆蓋率:": "Feature coverage:", "可用)": "available)", "模型統計:": "Model stats:", "缺少模型:": "Missing models:",
    "⬇ 下載": "⬇ Download", "✓ 已齊全": "✓ Complete", "缺:": "missing: ", "⚠ 缺:": "⚠ Missing:",
    "錯誤:": "Error: ", "失敗:": "Failed: ", "提交失敗:": "Submit failed: ", "上傳失敗:": "Upload failed: ",
    "儲存失敗:": "Save failed: ", "存檔失敗:": "Save failed: ", "模板載入失敗:": "Template load failed: ",
    "JSON 解析失敗:": "JSON parse failed: ", "LLM 失敗:": "LLM failed: ", "(系統模型頁設定 LLM)": " (configure the LLM on the System tab)",
    "較新引擎功能": "Newer engine feature", "(預設 — 依模式)": "(default — per mode)", "(選擇 LoRA)": "(select LoRA)",
    "(none = 停用 LoRA)": "(none = disable LoRA)", "(無模式)": "(no mode)", "清空": "Clear",
    "無 preset(引擎 presets/ 目錄為空?)": "No presets (engine presets/ directory empty?)", "preset 內容:": "preset contents:",
    "(不使用 preset — preset 自帶 checkpoint/LoRA/steps/sampler;選了就不發這些,除非勾「明確覆蓋」)":
      "(no preset — presets bundle checkpoint/LoRA/steps/sampler; selecting one omits these unless \"explicit override\" is checked)",
    "Pika 6步": "Pika 6-step", "FL2V 8步": "FL2V 8-step", "AnyFlow2 R4步": "AnyFlow2 R 4-step",
    "AnyFlow2 T4步": "AnyFlow2 T 4-step", "Viggle 6步": "Viggle 6-step", "Viggle Edit 6步": "Viggle Edit 6-step",
    "運行 ": "uptime ", "已設 API Key": "API key set", "… 探測中": "… probing", "未找到": "not found",
    "佇列 ": "Queue ", "GB CUDA空閒": "GB CUDA free", "空閒": "free", "缺": "missing",
    "保持 DiT 權重、codecs、Qwen3-VL KV prefix cache 常駐(10 次渲染 0 MiB VRAM 漂移)。":
      "Keeps DiT weights, codecs and the Qwen3-VL KV prefix cache resident (0 MiB VRAM drift over 10 renders).",
    "端點:/v1/models、/v1/images/generations、/v1/images/edits、/v1/videos、/content、/metrics、/render。":
      "Endpoints: /v1/models, /v1/images/generations, /v1/images/edits, /v1/videos, /content, /metrics, /render.",
    "常駐佔 GPU,與生成佇列獨立。": "Resident GPU usage; independent from the render queue.",
    "v0.5.18 無 /health /free(探測自動改用 /v1/models);API key 走 TELA_API_KEY 環境變數。":
      "v0.5.18 has no /health or /free (probe falls back to /v1/models); API key via the TELA_API_KEY env var.",
    "· Ref2VA 建議六段式結構": "· Ref2VA recommends the 6-part structure",
    /* terminal tab */
    "&gt;_ 終端": ">_ Terminal", ">_ 終端": ">_ Terminal",
    "終端模式(純 tela 命令)": "Terminal Mode (pure tela commands)",
    "例:--help(完整用法;不用打 tela 前綴)": "e.g. --help (full usage; no tela prefix)",
    "例:render --help(不用打 tela 前綴)": "e.g. render --help (no tela prefix)",
    "執行": "Run", "停止": "Stop",
    "↑↓ 命令歷史 · --help / --version 即時執行;render / refmod / quantize / serve / doctor 走佇列(單 GPU 串行,「停止」取消當前終端任務)":
      "↑↓ command history · --help / --version run instantly; render / refmod / quantize / serve / doctor go through the queue (single-GPU serial; Stop cancels the current terminal task)",
    "終端模式:直接輸入 tela 子命令(無需 tela 前綴)。\n例:--help(完整用法)| doctor | quantize --in a.safetensors -o b.safetensors --format int4\n--help / --version 即時執行;render / refmod / quantize / serve / doctor 進入佇列串行執行。":
      "Terminal mode: type tela subcommands directly (no tela prefix).\ne.g. --help (full usage) | doctor | quantize --in a.safetensors -o b.safetensors --format int4\n--help / --version run instantly; render / refmod / quantize / serve / doctor run serially through the queue.",
    "(無輸出)": "(no output)", "[錯誤] ": "[error] ", "[結束] ": "[end] ",
    "命令是空的": "Command is empty", "解析失敗:": "Parse failed:",
    "不支援的子命令:": "Unsupported subcommand:",
    "(僅 render/refmod/quantize/serve/doctor)": "(only render/refmod/quantize/serve/doctor)",
    "(可用:render/refmod/quantize/serve/doctor;查參數請加 --help)":
      "(available: render/refmod/quantize/serve/doctor; append --help to see options)",
    "找不到 tela 引擎,請在「系統模型」頁設定 engine_path": "tela engine not found — set engine_path on the System tab",
    "終端 · ": "Terminal · ",
    /* tools tab(工具台) */
    "🧰 工具台": "🧰 Toolbox", "工具": "Tools",
    "🎭 局部重繪修臉": "🎭 Face Fix (Inpaint)", "🎭 局部重繪修臉 ": "🎭 Face Fix (Inpaint) ",
    "🎨 色彩校準(分窗漂移)": "🎨 Color Match (window drift)", "🎨 色彩校準": "🎨 Color Match",
    "Banded Lab · 修正多窗長影片的逐窗色偏 / 飽和漂移(純 CPU 後製,原片不動)":
      "Banded Lab · fixes per-window color cast / saturation drift in long multi-window videos (CPU post-process, source untouched)",
    "① 校準強度": "① Correction strength", "強度": "Strength",
    "算法:以影片開頭數幀為 register,逐幀把上/中/下三段 Lab 均值超出制動閾值的漂移拉回(段間 smoothstep 混合),閾值內的自然光變不動。100%=完全制動;調低=保留部分逐窗氛圍變化。只改顏色,不動幾何與音軌。":
      "Math: uses the opening frames as register; per frame, pulls the top/mid/bottom band Lab means back beyond the brake threshold (smoothstep band blending); natural variation within threshold is kept. 100% = full brake; lower = keep some per-window mood. Color only — geometry and audio untouched.",
    "🎨 開始色彩校準": "🎨 Start Color Match", "已入列,進度在佇列頁": "Queued — progress on the queue page",
    "📖 色彩對齊原理與極限": "📖 How color alignment works — and its limits",
    "基準:取影片開頭第 10–40 幀的上/中/下三段 Lab 均值的中位數作為「正確顏色」(比用第一幀穩,避開開場淡入)。":
      "Reference: the median of top/mid/bottom band Lab means over frames 10–40 defines the “correct” color (steadier than frame 1; skips the fade-in).",
    "三段校準:上/中/下三段各自拉回基準、段界平滑過渡——色偏常呈「下半身更暗」的梯度,單一全局值壓不住。":
      "Three bands: each band is pulled back independently with smooth blending at borders — drift often gradients (“lower body darkens more”), which a single global value can't hold.",
    "漂移制動:每幀只把超出基準閾值(亮度 5 / 色度 4)的部分拉回,閾值內的自然光變不動,保留戲劇光影。":
      "Drift brake: only the part beyond the threshold (luma 5 / chroma 4) is pulled back; natural lighting variation inside the threshold is kept.",
    "時間門控:修正量只在同鏡相似幀之間平均、不跨鏡混合,硬切處立即切換,避免切點兩側互相拉扯。":
      "Temporal gating: corrections average only across similar same-shot frames, never across cuts — hard cuts switch instantly instead of dragging both sides.",
    "編碼探針:主渲染前先直通試編 40 幀,量出重編往返的系統性偏移(實測約 1.5)並預扣;輸出色彩標籤完整鏡像來源,與原片並排看不會整體變色。":
      "Encode probe: 40 frames are trial-encoded first to measure the round-trip bias (~1.5 measured) and pre-subtract it; color tags mirror the source so side-by-side there is no global shift.",
    "極限:": "Limits: ",
    "只修「整段平均」的色偏 / 亮度漂移——紋理變粗、皮膚斑點、細節流失這類眼睛看得到、均值量不到的漂移,本工具看不見,只能在生成端用提示詞約束;真實場景轉換只壓超出閾值的部分,強壓亮場景時像素會觸及 RGB 色域邊界(實測 60 秒多窗片 51→13,殘留多在轉場段)。":
      "It fixes only band-mean color/luma drift — texture coarsening, skin spots and detail loss (visible to the eye, invisible to means) can't be seen here and must be constrained in the generation prompt. Real scene transitions keep their motion; forcing bright scenes down hits the RGB gamut edge (measured 60s multi-window clip: 51→13, residual mostly at transitions).",
    "適用:分窗長片後段整體偏紅 / 偏灰、飽和下降的逐窗漂移(生成端 warmup / 重疊只能減緩,無法消除)。完成後在「作品庫」可見,詳細頁記錄校準前後的最大漂移值;60 秒影片約需 1 分鐘 CPU。":
      "For: late-clip red/gray cast and saturation drop across windows (generation-side warmup/overlap only slows it, never removes it). Result appears in the Works Library; its detail records max drift before/after. ~1 min of CPU per 60s clip.",
    "主流像素": "Common pixel sizes", "TELA 去背(rembg AI)": "TELA cutout (rembg AI)",
    "軟邊(alpha matting)": "Soft edges (alpha matting)", "去水印 / 去背": "De-watermark / cutout",
    "去水印方式": "De-watermark mode", "強度(模糊/馬賽克)": "Strength (blur/pixelate)",
    "去水印框": "Watermark box", "透明": "Transparent", "指定底色": "Custom colour",
    "delogo 內插(自然·推薦)": "delogo inpaint (natural, recommended)", "模糊": "Blur", "馬賽克": "Pixelate",
    "📋 參數": "📋 Params", "🧬 RefMod 參數": "🧬 RefMod Parameters",
    "張量表": "Tensor table", "成員(bundle v5)": "Members (bundle v5)",
    "refmod_meta 原始欄位": "refmod_meta raw fields", "📋 複製參數": "📋 Copy params",
    "作品庫縮圖顯示比例:自動(依檔案方向)、橫向、直向、正方形(裁切多餘)": "Library thumbnail aspect: auto, landscape, portrait, square (cropped)",
    "🖼 自動": "🖼 Auto", "▭ 橫向": "▭ Landscape", "▯ 直向": "▯ Portrait", "◻ 正方形(預設)": "◻ Square (default)",
    /* 🖌 圖片編輯 */
    "🖌 圖片編輯(裁切/比例)": "🖌 Image Editor (crop/ratio)",
    "🖌 圖片編輯": "🖌 Image Editor", "圖片編輯": "Image Editor",
    "主流比例": "Common ratios", "填滿方式": "Fit mode", "邊色(contain)": "Pad colour (contain)",
    "輸出尺寸": "Output size", "長邊上限": "Max long edge", "品質(JPG/WebP)": "Quality (JPG/WebP)",
    "儲存編輯結果": "Save edited image", "整張": "Whole image", "置中": "Centre",
    "水平": "Horizontal", "垂直": "Vertical", "重設": "Reset", "再編輯": "Edit again",
    "裁切: x": "Crop: x",
    /* ✂ 視頻裁切 */
    "✂ 視頻裁切(多段剪切)": "✂ Video Trimmer (multi-segment)",
    "✂ 視頻裁切": "✂ Video Trimmer", "視頻裁切": "Video Trimmer",
    "剪切片段": "Clips", "裁切結果": "Trim result",
    "只存這一段": "Save this clip only", "開始裁切(全部片段)": "Trim all clips",
    "目前播放位置後 3 秒": "3s from playhead", "用目前片段新增": "Add current clip",
    "另存合併檔": "Also save merged file", "合併檔名": "Merged name",
    "拖段落中間＝移動整段;拖左右邊緣手柄＝改起訖;點時間軸＝定位。雙擊段落可改名。":
      "Drag a clip body to move it; drag its edge handles to change in/out; click the timeline to seek. Double-click a clip to rename.",
    "裁切": "Trim", "整片": "Fit",
    /* 🎬 鏡頭拆分 + 作品庫下載欄 */
    "🎬 鏡頭拆分(長片切成鏡頭)": "🎬 Shot Split (long video → shots)",
    "🎬 鏡頭拆分": "🎬 Shot Split", "鏡頭拆分": "Shot Split",
    "① 選擇長影片": "① Choose long video", "② 偵測門檻與切法": "② Detection threshold & method",
    "場景切換門檻": "Scene-cut threshold", "最短鏡長(秒)": "Min shot length (s)",
    "最多幾鏡": "Max shots", "輸出編碼": "Output codec",
    "分析(不切檔)": "Analyze (no cut)", "開始拆分": "Start split",
    "本次結果": "Result", "鏡頭組": "Shot group",
    "🌐 下載欄": "🌐 Download bar", "貼 YouTube / Bilibili 網址,直接下載到作品庫": "Paste a YouTube / Bilibili URL to download into the library",
    "⬇ 下載": "⬇ Download", "下載": "Download", "作品庫(鏡頭組)": "Library (shot groups)",
    /* 分享文案自動抽連結 */
    "貼網址,或直接貼抖音/小紅書分享文案(會自動抽出連結)": "Paste a URL, or paste a Douyin/Xiaohongshu share text (link is extracted automatically)",
    "貼網址或分享文案(抖音/YouTube/Bili…),自動抽出連結": "Paste URL or share text (Douyin/YouTube/Bili…), link extracted automatically",
    /* 🌐 下載器(工具台) */
    "🌐 下載器(YouTube)": "🌐 Downloader (YouTube)",
    "🌐 影片下載器": "🌐 Video Downloader",
    "影片下載器": "Video Downloader",
    "① 視頻下載": "① Video download", "② 下載選項": "② Download options",
    "③ 保存目標資料夾": "③ Save to folder", "本次下載": "This download", "最近任務": "Recent tasks",
    "開始下載": "Start download", "解析": "Parse", "貼上": "Paste",
    "記住這個資料夾(下次自動選)": "Remember this folder (auto-select next time)",
    "自訂路徑": "Custom path", "使用": "Use", "新資料夾": "New folder",
    "畫質/格式": "Quality/format", "下載字幕(zh/en)": "Download subtitles (zh/en)",
    "允許播放清單(整個清單)": "Allow playlist (whole list)",
    "保存目標資料夾": "Save target folder", "影片下載器": "Video Downloader",
    /* 🎥 視頻轉文字(工具台) */
    "🎥 視頻轉文字(T2V 逆向)": "🎥 Video to Text (T2V reverse)",
    "🎥 視頻轉文字": "🎥 Video to Text",
    "影片 → 足以用文生視頻完全重現的文字 · 逐段分鏡/背景/人物/動作/鏡頭/光線/道具/音效/對白(視覺 LLM + H3 六段式)":
      "A video → text detailed enough to rebuild it with text-to-video · shot/background/people/action/camera/light/props/audio/dialogue per segment (vision LLM + H3 six-section)",
    "① 選擇影片": "① Choose video", "② 結果": "② Result",
    "先選影片": "Choose a video first", "轉成文字": "Convert to text", "規格預覽": "Spec preview",
    "視覺 LLM": "Vision LLM", "每窗秒數": "Seconds per window", "抽樣影格上限": "Max sample frames",
    "保留音軌描述": "Describe audio track", "精簡模式(少細節)": "Brief mode (fewer details)",
    "風格備註": "Style note", "貼入文字(手寫分鏡 / 已轉好的 VLM JSON)": "Paste text (storyboard / VLM JSON)",
    "用文字轉提示詞": "Text → prompt", "EN 英文": "EN English", "中文譯本": "Chinese translation",
    "結構 JSON": "Structure JSON", "複製": "Copy", "帶回生成頁(T2V)": "Send to Generate (T2V)",
    "測試台": "Bench",
    /* 🖼 圖片換人(工具台) */
    "🖼 圖片換人(多模型)": "🖼 Image Person Swap (multi-model)",
    "🖼 圖片換人": "🖼 Image Person Swap",
    "用人物圖換圖中人 · 多模型可選(原圖 + 新人圖 + 遮罩 + 六段式提示詞)":
      "Replace a subject in a still image with a person from a reference photo · multiple models selectable (original + newcomer refs + mask + six-section prompt)",
    "① 原圖與新人": "① Original image & newcomer",
    "② 換人方式與模型(可多選一次提交)": "② Swap mode & models (multi-select, submit together)",
    "③ 新人描述與換人提示詞": "③ Newcomer description & swap prompt",
    "④ 輸出規格與超分": "④ Output spec & upscale",
    "整圖重繪": "Whole-image redraw", "遮罩換臉(局部)": "Masked face swap (local)",
    "🌊 全選": "🌊 Select all", "清除選取": "Clear selection",
    "🚀 開始圖片換人": "🚀 Start image swap", "👁 預覽引擎命令": "👁 Preview engine command",
    "✨ 生成換人詞": "✨ Generate swap prompt",
    "原圖中人(被換)": "Subject in original (to replace)",
    "新人外貌(換成誰)": "Newcomer appearance (who to become)",
    "新人圖是三視圖": "Newcomer image is a turnaround sheet",
    "保留原圖光影": "Keep original lighting",
    "FaceFix 裁切重繪": "FaceFix crop-and-paste",
    "遮罩圖(白 = 要換的人臉/區域)": "Mask (white = face/region to swap)",
    "✏ 在原圖框選遮罩": "✏ Draw mask on original", "▦ 全幅": "▦ Full frame",
    "拖框生成遮罩": "Draw a mask box", "生成遮罩": "Generate mask", "清除框": "Clear box",
    "在新人參考圖": "Newcomer references",
    "新人參考圖": "Newcomer references", "AI 拆新人圖": "AI read newcomer", "AI 拆原圖": "AI read original",
    "先選原圖、上傳新人、勾選至少一個模型": "Pick the original, add newcomer refs, tick at least one model",
    "原圖": "Original image", "新人": "Newcomer",
    "選擇原圖": "Choose original image",
    "被換人的原圖 · PNG/JPG/WebP · 或影片(抽首幀)": "Source image to be swapped · PNG/JPG/WebP · or a video (first frame is extracted)",
    "⭐ 主": "⭐ main",
    /* 🧍 角色圖(三視圖)(工具台) */
    "🧍 角色圖(三視圖)": "🧍 Character Sheet (turnaround)", "🧍 角色圖": "🧍 Character Sheet",
    "一張角色照片 → 全身轉面參考圖(靜態圖 H3-Image · 身份由參考圖鎖住)":
      "One character photo → full-body turnaround reference (H3-Image still · identity locked by the reference image)",
    "① 角色參考圖": "① Character reference photo",
    "拖放或點擊上傳角色照(單張;建議先經「🖌 圖片編輯」去背/去浮水印,身份更乾淨)":
      "Drop or click to upload a character photo (single image; run “🖌 Image Edit” to remove the background/watermark first for a cleaner identity)",
    "📂 從作品庫選擇": "📂 Choose from Library",
    "從作品庫/媒體庫選一張角色圖(取代現有)": "Pick one character image from the library (replaces the current one)",
    "角色圖只能選圖片(影片請先抽首幀或截圖)": "Character sheet accepts images only (extract a frame or screenshot for videos)",
    "可選:再加一張「頭部/臉部特寫」— 生成時用它鎖五官,治「臉崩」(可先用「🖌 圖片編輯」從原圖裁頭肩)":
      "Optional: add a head/face close-up — used to lock facial features when generating (fixes “broken faces”). Crop a head-and-shoulders shot from the original with “🖌 Image Edit” first",
    "臉部特寫只能選圖片(影片請先抽首幀或截圖)": "The face close-up accepts images only (extract a frame or screenshot for videos)",
    "請選擇圖片檔(png/jpg/webp)": "Please choose an image file (png/jpg/webp)",
    "請先上傳或選擇角色參考圖": "Upload or pick a character reference image first",
    "模式": "Mode",
    "人物三視圖=全身轉面圖(只穿內褲最乾淨,適合做身份 RefMod);服裝提取=ghost mannequin 無頭人台:把照片中穿的衣服原樣提取成商品參考圖(保留款式/顏色/圖案/logo,去掉人體),適合做服裝素材或電商圖。兩種模式的背景統一為漸層灰。":
      "Person turnaround = full-body rotation sheet (underwear only, ideal for identity RefMod). Clothes extraction = headless ghost-mannequin: lifts the outfit worn in the photo into a product reference sheet (keeps style/colors/patterns/logos, removes the body) — for wardrobe assets or e-commerce. Both modes share the same gradient-gray background.",
    "人物三視圖": "Person turnaround",
    "服裝提取(ghost mannequin)": "Clothes extraction (ghost mannequin)",
    "服裝角度": "Clothing angles",
    "提取出的衣服以幾個角度並排:三視圖=正/側/背(電商標準);四視圖多一個 45° 側面;僅正面/正面+背面適合只要主圖或兩面圖的場合。":
      "How many angles of the extracted outfit to show side by side: three-view = front/side/back (e-commerce standard); four-view adds a 45° angle; front only / front+back for single-hero or two-panel shots.",
    "僅正面": "Front only", "正面+背面": "Front + back",
    "服裝": "Outfit",
    "三視圖中角色穿的服裝。「只穿素白內衣褲」會依性別自動含胸圍(女性=白色胸圍+內褲);「全裸」身材最清楚,適合做 RefMod 身材基底;要保留原服裝請改用「🖼 圖片換人」或「服裝提取」模式。":
      "What the character wears in the turnaround. “Plain white underwear” automatically includes a bra for women (white bra + briefs); “fully nude” shows the clearest body shape — ideal as a RefMod body base. To keep the original outfit, use “🖼 Image Person Swap” or the “Clothes extraction” mode.",
    "只穿素白內衣褲(女性含胸圍)": "Plain white underwear (bra included for women)",
    "全裸(身材最清楚)": "Fully nude (clearest body shape)",
    "素白T+灰短褲": "Plain white tee + gray shorts",
    "自訂…": "Custom…", "自訂服裝(英文)": "Custom outfit (English)",
    "視角": "Views",
    "三視圖=正/側/背;四視圖多一個 45° 側面(單格解析度會被稀釋);臉特寫+三視圖在左側加大頭部特寫,做 RefMod 時臉資料更多。":
      "Three-view = front/side/back; four-view adds a 45° angle (per-panel resolution gets diluted); face close-up + three-view puts a large head study on the left — more facial data for RefMod.",
    "三視圖(正/側/背)": "Three-view (front/side/back)",
    "四視圖(+45° 側)": "Four-view (+45°)", "臉特寫+三視圖": "Face close-up + three-view",
    "解析度(MP)": "Resolution (MP)",
    "-1=隨機。臉不像或肢體畸形時固定其他選項換 seed 重試;固定 seed 改服裝可對比服裝一致性。":
      "-1 = random. If the face is off or limbs are malformed, keep the other options and retry with a new seed; fix the seed and change the outfit to compare outfit consistency.",
    "② 提示詞(依選項自動生成,可手改)": "② Prompt (auto-generated from options, editable)",
    "選好參考圖與選項後自動生成": "Auto-generated once a reference and options are set",
    "🔄 重組提示詞": "🔄 Rebuild prompt",
    "把手動改過的提示詞還原成依選項生成的版本": "Restore the prompt to the option-generated version",
    "🚀 生成角色圖": "🚀 Generate character sheet", "🚀 生成服裝圖": "🚀 Generate outfit sheet",
    /* 作品庫相片放大檢視 */
    "點擊放大檢視(←/→ 切換圖片)": "Click to enlarge (←/→ to browse images)",
    "關閉 (Esc)": "Close (Esc)", "上一張 (←)": "Previous (←)", "下一張 (→)": "Next (→)",
    "流程:上傳/選取角色照 →(可選)加一張頭部特寫鎖五官 → 選模式與角度 → 🚀 生成。「人物三視圖」出全身轉面參考圖(內衣褲依性別自動含胸圍,或選全裸);「服裝提取」把照片裡穿的衣服原樣提取成 ghost mannequin 無頭人台商品圖(保留款式/顏色/圖案/logo)。所有視圖背景統一為漸層灰。走「靜態圖 H3-Image」管線(`--frames 1` 出 PNG,非影片),成品在「作品庫 › 圖片」(`img_*`)。臉不像就換 Seed 重試,或加臉部特寫當第一參考。所有選項自動記住上次的選擇。做出滿意的三視圖後,直接丟進「🧬 RefMod 編譯器」(概念=identity)就能編成可重用角色卡。":
      "Flow: upload/pick a character photo → (optional) add a head close-up to lock the face → choose mode and angles → 🚀 generate. “Person turnaround” outputs a full-body rotation sheet (underwear auto-includes a bra for women, or choose fully nude); “Clothes extraction” lifts the outfit worn in the photo into a ghost-mannequin product image (keeps style/colors/patterns/logos). Every view shares one unified gradient-gray background. Runs the H3-Image still pipeline (`--frames 1` → PNG, not video); results land in “Library › Images” (`img_*`). If the face is off, retry with a new Seed or add a face close-up as the first reference. All options remember your last choices. When the turnaround looks right, drop it into the “🧬 RefMod compiler” (concept = identity) to make a reusable character card.",
    /* 🎭 視頻換人(工具台) */
    "🎭 視頻換人(換角色)": "🎭 Video Person Swap", "🎭 視頻換人": "🎭 Video Person Swap",
    "以新角色圖替換原影片中的角色 · AI 拆圖 + 按引擎自動生成換人詞(六段式 / Viggle,移植自 Tela Studio 換人流程)":
      "Replace the character in a source video with a new character image · AI image reading + engine-aware AI generation of the swap prompt (six-section / Viggle, ported from Tela Studio's swap flow)",
    "① 換人引擎": "① Swap engine",
    "Ref2VA 經典:角色設定圖+原片逐幀替換,保真最高;Viggle 換人(6步):走 viggle-remake 配方,速度快、動作遷移強;Viggle 編輯:用一句指令改影片內容。":
      "Ref2VA classic: character sheet + per-frame replacement of the source, highest fidelity; Viggle swap (6 steps): viggle-remake recipe, fast with strong motion transfer; Viggle edit: change video content with one instruction.",
    "Ref2VA 經典換人": "Ref2VA classic swap", "Ref2VA 經典剪輯": "Ref2VA classic edit",
    "Viggle 換人(6步)": "Viggle swap (6 steps)", "Viggle 視頻編輯": "Viggle video edit",
    "沿用原片音軌 = 保留原聲音(Viggle 配方預設);AI 生成 = 依新畫面重配;無音訊 = 靜音。":
      "Keep source audio = original sound (Viggle recipe default); AI generate = re-scored for the new picture; none = silent.",
    "沿用原片音軌": "Keep source audio", "無音訊": "No audio",
    "關鍵幀錨定 --pins(僅 Viggle)": "Keyframe anchoring --pins (Viggle only)",
    "留空=三視圖自由換人(不錨定);可填幀號如 12,184 或 none,0。":
      "Empty = free swap from the turnaround (no anchoring); frame numbers like 12,184 or none,0 allowed.",
    "留空=不錨定;例 12,184": "empty = no anchor; e.g. 12,184",
    "② 新角色、原影片與參考": "② New character, source video & references",
    "新角色圖片(必填)": "New character image (required)",
    "換上的人物外貌:單張全身/半身設定圖或人臉圖(三視圖更佳)。上傳後可點「AI 拆圖」自動生成外貌描述。":
      "The new character's look: one full/half-body turnaround or face photo (turnaround works best). After upload, “AI read” fills the appearance description.",
    "被替換角色的來源影片;輸出尺寸跟隨原片。從媒體庫選或直接上傳;試片建議先 5 秒。":
      "The source video whose character is replaced; output size follows it. Pick from the media library or upload; start with a 5s test.",
    "追加參考圖(可選 ≤6)": "Extra reference images (optional ≤6)",
    "服裝 / 道具 / 場景參考,附加給模型強化一致性(≤6 張,自動限 0.5mp);四種引擎均支持。留空 = 僅按角色圖自由換裝。":
      "Clothing / prop / scene references added to the model for consistency (≤6 images, auto-capped at 0.5mp); supported by all four engines. Empty = dress freely from the character image.",
    "掛已編譯的 RefMod 強化角色一致性(與生成頁多參考同一套);四種引擎均支持 — Ref2VA 可用角色圖或 RefMod 二者其一,Viggle 官方守衛要求至少角色圖或 RefMod 之一。支持純 RefMod(不傳角色圖):生成時模板會改用純文字外貌描述、全篇不引用 <Picture 1>(實測:殘留的 <Picture 1> 引用會讓模型找不到身份來源而不換人);外貌描述留空時模型通常不換人(RefMod 只強化一致性),建議先點「AI 拆圖」— 無角色圖時會自動從 RefMod 縮圖讀取描述。":
      "Mount a compiled RefMod for character consistency (same set as the generate page); supported by all four engines — Ref2VA accepts either the character image or a RefMod; Viggle's official guard requires at least one of them. Pure-RefMod works (no character image): generation switches the template to a plain-text appearance description with no <Picture 1> anywhere (measured: a dangling <Picture 1> leaves the model without an identity source, so no swap happens); with an empty appearance description the model usually does not swap (the RefMod only reinforces consistency) — press “AI read-out” first; without a character image it reads the description from the RefMod thumbnail automatically.",
    "選中的 RefMod 沒有縮圖,無法 AI 拆圖:請手動填寫外貌描述(模型需要文字來辨認要換成誰,RefMod 只強化一致性)":
      "The selected RefMod has no thumbnail, so AI read-out is unavailable: type the appearance description manually (the model needs text to know who to swap in; the RefMod only reinforces consistency)",
    "正在從 RefMod 縮圖讀取外貌…": "Reading appearance from the RefMod thumbnail…",
    "已按 RefMod 身份組裝 — 但實測:外貌描述留空時模型通常不換人,建議填寫描述後再組裝一次":
      "Assembled with the RefMod identity — but measured: with an empty appearance description the model usually does not swap the person; fill in the description and assemble again for reliable results",
    "+ 掛載": "+ Mount", "未掛載": "None mounted", "(無)": "(none)",
    "③ 角色描述與換人提示詞": "③ Character descriptions & swap prompt",
    "原人物描述(換誰)": "Original character (who to replace)", "AI 拆圖": "AI read",
    "例:中間穿白襯衫的男生(單人鏡頭可留空);點 AI 拆圖自動讀取原片人物":
      "e.g. the guy in the middle wearing a white shirt (leave empty for single-person shots); AI read pulls it from the source",
    "例:中間穿白襯衫的男生 / 左側的金毛犬(單主體鏡頭可留空);點 AI 拆圖自動讀取":
      "e.g. the guy in the middle in a white shirt / the golden retriever on the left (leave empty for single-subject shots); AI read pulls it automatically",
    "新角色外貌描述(換成誰)": "New character appearance (replace with whom)",
    "簡述性別、髮型、服飾等核心外貌;點 AI 拆圖自動讀取角色圖":
      "Brief gender, hair, outfit and core look; AI read pulls it from the character image",
    "只影響生成的換人詞措辭(女性/男性),引擎本身由角色圖決定。":
      "Only affects the wording of the generated prompt (woman/man); the engine follows the character image itself.",
    "不指定": "Unspecified", "女": "Female", "男": "Male",
    "指令結構": "Prompt structure",
    "Tela 框架:先錨定鏡頭/背景/動作不變,再指定替換對象與新外貌(推薦,遷移最穩);精簡一句:只說換成誰。組裝結果可自由編輯。":
      "Tela framework: first anchor camera/background/motion as unchanged, then name the target and new look (recommended, steadiest transfer); one-liner: just say who to swap in. The result stays editable.",
    "Tela 框架指令(預設)": "Tela framework prompt (default)", "精簡一句": "One-liner",
    "輸出片段長度,尺寸跟隨原片;先試 5 秒,滿意的片段再拉長。":
      "Output clip length; size follows the source. Test 5s first, extend only the takes you like.",
    "最終換人提示詞(可自由編輯;留空時「✨ 優化換人詞」會依左欄描述生成,已有內容則按同一模板優化)":
      "Final swap prompt (editable; when left empty, “✨ Optimize swap prompt” generates it from the left-column descriptions; existing content is optimized with the same template)",
    "自動組裝換人詞": "Auto-assemble swap prompt",
    "✨ 優化換人詞": "✨ Optimize swap prompt",
    "依所選引擎自動切換模板(Ref2VA→「換人 REF2VA」六段式,Viggle→「Viggle 換人」精簡指令):提示詞欄留空時依左欄描述+動作鎖定生成,已有內容時優化之;支持純 RefMod;結果可再手動編輯":
      "Switches template by the selected engine (Ref2VA → “Swap REF2VA” six-section, Viggle → “Viggle swap” concise instruction): with an empty prompt box it generates from the left-column descriptions + motion lock; with content it optimizes it; pure RefMod supported; the result stays hand-editable",
    "優化中…": "Optimizing…",
    "生成中…": "Generating…",
    "已依左欄描述按「換人 REF2VA」模板生成(可再手動編輯)": "Generated from the left-column descriptions with the Swap REF2VA template (still hand-editable)",
    "已依左欄描述按「Viggle 換人」模板生成(可再手動編輯)": "Generated from the left-column descriptions with the Viggle swap template (still hand-editable)",
    "生成失敗:": "Generation failed: ",
    "請先在左欄填寫「新角色外貌描述」,或上傳角色圖 / 掛 RefMod": "Fill the “new character appearance description” in the left column first, or upload a character image / mount a RefMod",
    "已按「換人 REF2VA」模板優化(可再手動編輯)": "Optimized with the Swap REF2VA template (still hand-editable)",
    "已按「Viggle 換人」模板優化(可再手動編輯)": "Optimized with the Viggle swap template (still hand-editable)",
    "按左欄描述與動作鎖定重新組裝,並覆蓋提示詞欄(手動編輯過的內容會被取代)": "Rebuilds the prompt from the descriptions and motion lock in the left column, overwriting the prompt box (hand edits will be replaced)",
    "填好上方描述後點「自動組裝換人詞」;或直接手寫(Viggle 編輯引擎 = 直接寫編輯指令,如:移除山坡上的風力發電機,保持光照與鏡頭運動不變)":
      "Fill the descriptions above then press Auto-assemble; or write it yourself (Viggle edit engine = a plain edit instruction, e.g. remove the wind turbines on the hill, keep lighting and camera motion)",
    "🚀 開始人物換臉": "🚀 Start face swap", "👁 預覽引擎命令": "👁 Preview engine command",
    "先選角色圖與原影片": "Pick the character image and source video first",
    "流程:選原影片與新角色圖(更換後自動 AI 拆描述,原片會抽 3 影格辨別替換對象與動作)→ 點「✨ 優化換人詞」:提示詞欄留空時依左欄描述與動作鎖定自動生成,已有內容時按同一模板優化;模板依所選引擎自動切換(Ref2VA 經典=六段式換人,Viggle=精簡編輯指令),支持純 RefMod(不傳角色圖)→ 結果可自由編輯 → ① 引擎列右側「🚀 開始人物換臉」提交。成片在「作品庫 › 替換」,進度在佇列頁。換人品質取決於角色圖清晰度與原片主體佔比;輸出尺寸跟隨原片,先以 5 秒試片再拉長。":
      "Flow: pick the source video + new character image (replacing either asset auto-runs the AI read; the video is sampled at 3 frames to identify the replacement target and its action) → press “✨ Optimize swap prompt”: with an empty prompt box it auto-generates from the left-column descriptions and motion lock; with content it optimizes it with the same template; the template switches by the selected engine (Ref2VA classic = six-section swap, Viggle = concise edit instruction); pure RefMod works (no character image) → the result is freely editable → submit with “🚀 Start face swap” on the right of the ① engine row. Results land in Works › Swaps; progress on the queue page. Quality depends on character-image clarity and subject size; output size follows the source — test 5s, then extend.",
    "原片動作(鎖動作)": "Source action (motion lock)",
    "寫明原片主體在做什麼,組裝時會鎖進提示詞,防止換人後動作丟失(例:原片在吃東西、成片卻只是站著)。點「原人物描述」旁的「AI 拆圖」會自動讀取;留空 = 只寫泛化的「重複相同動作」。":
      "Describe what the source subject is doing; it gets locked into the assembled prompt so the action survives the swap (e.g. the source eats but the result just stands). The “AI read” on the left fills it automatically; empty = a generic “repeat the same actions” clause only.",
    "英文短語,例:walking toward the camera while eating a sandwich, hand repeatedly raised to mouth;AI 拆圖自動讀取":
      "English phrase, e.g. walking toward the camera while eating a sandwich, hand repeatedly raised to mouth; AI read fills it",
    "也能換動物 / 卡通角色": "Animals / cartoon characters can be swapped too",
    "(本質是主體替換):描述裡寫清種類與位置即可;動物建議用 Ref2VA 經典引擎(Viggle 為人物動作遷移設計)。":
      "(it is subject replacement at heart): just state species and position in the descriptions; for animals prefer the Ref2VA classic engine (Viggle is designed for human motion transfer).",
    "就緒 — 可提交": "Ready — submit", "識別中…": "Reading…",
    "正在抽取原片影格…": "Extracting a source frame…",
    "已讀取新角色外貌": "New character look read", "已讀取原片人物特徵": "Source character read",
    "已讀取原片主體特徵": "Source subject read",
    "請先填寫或用 AI 拆圖取得「新角色外貌描述」": "Fill or AI-read the new character appearance first",
    "請先選擇原影片": "Choose the source video first",
    "請先上傳新角色圖片(或掛 RefMod)": "Upload the character image first (or mount a RefMod)",
    "請先自動組裝或填寫換人提示詞": "Auto-assemble or write the swap prompt first",
    "請先點「✨ 優化換人詞」生成,或填寫換人提示詞": "Press “✨ Optimize swap prompt” to generate one, or write the swap prompt first",
    "已入列 — 進度在佇列頁,成片在作品庫 › 替換": "Queued — progress on the queue page, result in Works › Swaps",
    "🎭 換人任務已入列": "🎭 Swap job queued",
    /* 🧬 RefMod 換人(極簡面板) */
    "🧬 視頻換人(VIGGLE)": "🧬 Video Swap (VIGGLE)",
    "掛已編譯的 RefMod 直接換人(Viggle 六步 · 免角色圖 · 免 AI 拆圖;實測身份與傳圖等價)":
      "Swap with a pre-baked RefMod (Viggle 6-step · no character sheet · no AI image read; identity fidelity measured equal to a sheet)",
    "① 原影片": "① Source video",
    "被替換角色的來源影片;輸出尺寸跟隨原片,試片建議先 5 秒。":
      "The video whose character you replace; output follows its size — try 5 seconds first.",
    "② RefMod": "② RefMod",
    "掛用「RefMod 編譯」面板預先烤好的角色 latent(即角色圖的 VAE 輸出),身份與傳圖等價且免每次編碼;可掛多個(多人各掛一個)。若清單是空的,請先到 RefMod 編譯面板用角色圖建立。":
      "Mount a character latent pre-baked by the RefMod compiler (the character image's VAE output) — identity equals a sheet upload with no per-run encoding; mount several (one per person). Empty list? Bake one from a character image in the RefMod compiler first.",
    "掛上選取的 RefMod": "Mount the selected RefMod", "重新掃描 refmods/ 清單": "Rescan the refmods/ list",
    "＋ 掛上": "＋ Mount",
    "未掛載 — 從上方下拉選 RefMod 按「＋ 掛上」": "Not mounted — pick a RefMod above and press “＋ Mount”",
    "(尚無 RefMod — 請先到「RefMod 編譯」面板建立)": "(No RefMod yet — bake one in the RefMod compiler first)",
    "③ 換人提示詞": "③ Swap prompt",
    "外貌描述必須與 RefMod 是同一人 — 實測:文字描述與 RefMod 不符時,文字會蓋過參考甚至導致不換人。掛上已在烘培時生成外貌的 RefMod 會自動帶入描述;若沒有,按「🤖 自動提取」用其縮圖請視覺模型寫好並組詞,再人工核對。也可手動填外貌按「⚡ 組換人詞」(生成引用 <Video 1>、不含 <Picture N> 的精簡指令)。":
      "The appearance description must match the RefMod's character — measured: a conflicting text description overrides the reference or blocks the swap. Mounting a RefMod whose bake already produced an appearance auto-fills it; otherwise press “🤖 Auto-extract” to have the vision model draft it from the thumbnail and build the prompt — then double-check. Or type the appearance and press “⚡ Build swap prompt” (concise instruction referencing <Video 1>, no <Picture N>).",
    "已帶入該 RefMod 烘培時的外貌描述 — 請核對": "Auto-filled the appearance description baked with this RefMod — please verify",
    "新角色外貌一句話(例:middle-aged East Asian man with slicked-back dark hair, a thin mustache, shirtless broad build)":
      "New character appearance in one sentence (e.g., middle-aged East Asian man with slicked-back dark hair, a thin mustache, shirtless broad build)",
    "依外貌描述生成 Viggle 精簡換人詞(與 RefMod 搭配使用)": "Build a concise Viggle swap prompt from the appearance (pairs with the RefMod)",
    "⚡ 組換人詞": "⚡ Build swap prompt",
    "按「⚡ 組換人詞」自動生成,或直接貼上換人指令(引用 <Video 1>,不要寫 <Picture N>)":
      "Press “⚡ Build swap prompt” to generate, or paste a swap instruction (reference <Video 1>, never <Picture N>)",
    "秒數": "Seconds", "幀數": "Frames", "種子": "Seed",
    "-1 或留空 = 隨機;固定種子可重現同一結果。": "-1 or blank = random; a fixed seed reproduces the same result.",
    "🚀 開始 視頻換人(VIGGLE)": "🚀 Start video swap (VIGGLE)",
    /* 🧬/🎞 面板設置自動保存 + 清空重置 */
    "🗑 清空重置": "🗑 Clear & Reset",
    "清空本面板所有設置(原影片、RefMod、外貌描述、意圖、提示詞、秒數、種子、成片)並停止自動保存":
      "Clear all settings in this panel (source video, RefMods, appearances, intent, prompt, seconds, seed, output) and stop auto-saving",
    "清空本面板所有設置(原影片、RefMod、外貌描述、意圖、提示詞、秒數、種子、畫幅、成片)並停止自動保存":
      "Clear all settings in this panel (source video, RefMods, appearances, intent, prompt, seconds, seed, aspect, output) and stop auto-saving",
    "已清空本面板設置(自動保存已停止,重新設置後恢復)": "Panel settings cleared (auto-save paused; resumes when you set things again)",
    "⚠ 此原影片沒有音軌,成片不會帶聲音;嘴型同步條款仍會寫入提示詞": "⚠ This source video has no audio track — the output will be silent; lip-sync clauses will still be written into the prompt",
    "⚠ 這看起來是換人成片(再當原片會幾乎零變化),成片不會帶聲音;嘴型同步條款仍會寫入提示詞": "⚠ This looks like a previous swap output (using it as the source again changes almost nothing) — the output will be silent; lip-sync clauses will still be written into the prompt",
    "🔗 自動跟隨原片:開": "🔗 Auto-follow source: ON",
    "🔗 自動跟隨原片:關": "🔗 Auto-follow source: OFF",
    "開著:選取或更換原影片會自動把幀數設為不超出原片的最大合法值(17k+5),並把原片解析度填入進階「輸出解析度」。點一下關掉,之後幀數與解析度固定沿用上次保存的值": "On: selecting or changing the source video sets the largest legal frame count (17k+5) that fits it, and fills its resolution into the advanced “Output resolution”. Click to turn off; frame count and resolution then keep their last saved values",
    "關著:選取或更換原影片不會改動幀數與解析度,固定使用上次保存的值。點一下開啟自動跟隨": "Off: selecting or changing the source video never changes frame count or resolution; last saved values are kept. Click to enable auto-follow",
    "📂 作品庫/媒體庫": "📂 Library / Media",
    "完成時間": "Completed",
    "引擎只接受 17k+5 幀(22、39、56…@24.8fps),每一格都是合法值,右側為參考秒數。選了原影片後上限釘在原片的下一格:超出原片的部分自動凍結尾幀補齊(標籤標「尾凍 N 幀」),可覆蓋原片全長。「🔗 自動跟隨原片」開著時自動設到原片內最大合法幀數,並把原片解析度填入進階「輸出解析度」。": "The engine only accepts 17k+5 frames (22, 39, 56… @24.8fps) — every stop is a valid value; the right shows reference seconds. Once a source video is chosen the maximum is pinned to its next grid: frames beyond the source are auto-filled by freezing its last frame (labeled “tail-freeze N frames”), covering the source's full length. With “🔗 Auto-follow source” on it snaps to the largest in-source frame count and fills the source resolution into the advanced “Output resolution”.",
    "引擎只接受 17k+5 幀(22、39、56…@24.8fps),每一格都是合法值,右側為參考秒數。選了原影片後上限釘在原片的下一格:超出原片的部分自動凍結尾幀補齊(標籤標「尾凍 N 幀」),可覆蓋原片全長。「🔗 自動跟隨原片」開著時自動設到原片內最大合法幀數。純文字生視頻:自行決定幀數。": "The engine only accepts 17k+5 frames (22, 39, 56… @24.8fps) — every stop is a valid value; the right shows reference seconds. Once a source video is chosen the maximum is pinned to its next grid: frames beyond the source are auto-filled by freezing its last frame (labeled “tail-freeze N frames”), covering the source's full length. With “🔗 Auto-follow source” on it snaps to the largest in-source frame count. Text-to-video: choose the frame count yourself.",
    "先選原影片並掛 RefMod": "Choose the source video and mount a RefMod first",
    "還差原影片": "Source video missing", "還差 RefMod": "RefMod missing",
    "還差換人詞(按「🤖 自動提取」或填外貌按「⚡」)": "Swap prompt missing (press “🤖 Auto-extract”, or fill the appearance and press “⚡”)",
    "就緒 — 可提交(Viggle 六步 · 已掛 RefMod)": "Ready — submit (Viggle 6-step · RefMod mounted)",
    "請先填寫外貌描述或按「🤖 自動提取」(需與 RefMod 同一人)": "Fill the appearance first or press “🤖 Auto-extract” (must match the RefMod)",
    "🤖 自動提取": "🤖 Auto-extract",
    "對下拉選取(未選則第一個已掛)的 RefMod 提取外貌並存回它自己的檔案;多個 RefMod 請逐一選取各提取一次。需已在系統設置配置視覺模型":
      "Extracts the appearance for the RefMod selected in the dropdown (or the first mounted one) and saves it into that file; with several RefMods, select and extract each once. Requires a vision model in Settings",
    "⏳ 提取中…": "⏳ Extracting…",
    "請先掛上或選擇 RefMod": "Mount or select a RefMod first",
    "這個 RefMod 沒有縮圖(來源可能是影片)— 請手填外貌描述":
      "This RefMod has no thumbnail (its source may be a video) — type the appearance manually",
    "提取失敗:": "Extraction failed: ",
    "縮圖上傳失敗": "Thumbnail upload failed",
    "模型未回傳內容 — 請手填外貌描述": "The model returned nothing — type the appearance manually",
    "外貌描述會寫進 RefMod 檔案標頭,掛載後換人詞直接引用。可選 LLM 後按 🤖 從來源參考素材的第一張圖自動生成。":
      "The appearance description is written into the RefMod file header and quoted directly by swap prompts once mounted. Pick an LLM and press 🤖 to generate it from the first source reference image.",
    "可選:記錄角色/服裝特徵;或按 🤖 從來源圖自動生成": "Optional: note character/clothing traits; or press 🤖 to generate from the source image",
    "讀圖用的 LLM 設定檔(留空 = 系統設置目前啟用的默認檔;需具視覺能力的模型)":
      "LLM profile used to read images (blank = the currently enabled default in System settings; must be a vision-capable model)",
    "🤖 生成描述": "🤖 Generate description",
    "把來源參考素材的第一張圖送視覺模型,生成英文外貌描述填入此欄": "Sends the first source reference image to the vision model and fills this field with an English appearance description",
    "🖼️ 圖片轉文字": "🖼️ Image to text",
    "提取內容": "Extract",
    "要視覺模型描述這張圖的哪部分;默認全部 = 場景+人物+動作+鏡頭一次寫全":
      "Which part of the image the vision model should describe; default “all” covers scene + person + action + camera in one pass",
    "全部(場景+人物+動作+鏡頭)": "All (scene + person + action + camera)",
    "背景 / 場景": "Background / scene",
    "人物外貌": "Person appearance",
    "動作 / 行為": "Action / movement",
    "鏡頭 / 構圖": "Camera / composition",
    "🤖 提取": "🤖 Extract",
    "提取結果會顯示在這裡;可先編輯,再複製或插入提示詞": "The extracted text appears here; edit it, then copy or insert it into the prompt",
    "📋 複製": "📋 Copy",
    "➕ 插入提示詞": "➕ Insert into prompt",
    "圖片轉文字(提取描述)": "Image to text (extract a description)",
    "請先在來源參考素材加入一張圖片": "Add an image to the source references first",
    "已生成外貌描述 — 請核對後再編譯": "Appearance description generated — verify it before compiling",
    "沒有可用圖片": "No image available",
    "模型未回傳內容": "The model returned nothing",
    "沒有可複製的內容": "Nothing to copy",
    "沒有可插入的內容": "Nothing to insert",
    "已插入提示詞(原始分頁)": "Inserted into the prompt (Raw tab)",
    "⏳ 讀取中…": "⏳ Reading…",
    "已提取外貌並組詞,並存回 RefMod 檔案 — 下次掛上自動帶入(請核對)": "Appearance extracted, prompt built and saved back into the RefMod file — it will auto-fill next time you mount it (please verify)",
    "請先掛上 RefMod": "Mount a RefMod first",
    "請先按「⚡ 組換人詞」或填寫換人提示詞": "Press “⚡ Build swap prompt” first, or write the swap prompt",
    "已入列 — 完成後自動顯示成片": "Queued — the result appears here when done",
    "完成 ✅": "Done ✅", "任務未成功 — 詳情見佇列頁": "Job failed — see the queue page for details",
    "🧬 視頻換人(VIGGLE)完成": "🧬 Video swap (VIGGLE) finished", "已入列": "Queued",
    "提交後自動追蹤本面板最後一個任務,完成即在這裡播放;成片同時存入作品庫 › 替換。":
      "Tracks this panel's last job and plays it here when done; also saved to Works › Swaps.",
    "尚未提交 — 成片完成後自動顯示在這裡": "Nothing yet — the result appears here automatically when done",
    /* 🧬 RefMod 換人(改版:同排對比 + 聯動播放 + 多選導入 + 逐列提取 + 意圖→最終提示詞) */
    "選原影片 → 導入 RefMod → 用你自己的語言寫換人意圖 → ✨ 優化出最終英文提示詞 → 提交(Viggle 六步 · 免角色圖 · 免 AI 拆圖)":
      "Pick the source video → import RefMods → write your swap intent in your own language → ✨ optimize into the final English prompt → submit (Viggle 6-step · no character sheet · no AI image read)",
    "原影片": "Source video", "成片": "Result",
    "提交後自動追蹤本面板最後一個任務,完成即在這裡播放,並與原影片同步聯播比對;成片同時存入作品庫 › 替換。":
      "Tracks this panel's last job and plays it here when done, in sync with the source for comparison; also saved to Works › Swaps.",
    "尚未提交": "Nothing submitted yet", "成片完成後自動顯示在這裡": "The result appears here automatically when done",
    "清除成片": "Clear result", "重選": "Re-pick",
    "▶ 聯動播放": "▶ Sync play", "原影片與成片同步播放 / 一起暫停;再點一次暫停": "Play the source and result in sync; press again to pause",
    "拖拉同時定位兩條影片": "Drag to seek both videos together",
    "RefMod 角色": "RefMod characters",
    "按「導入 RefMod」多選已烘培的角色 latent(即角色圖的 VAE 輸出,身份與傳圖等價);每列右側是該角色的外貌描述,會自動從 RefMod 檔案讀入,沒有就點 🤖 用縮圖提取。換多人就各導入一個,再在下方換人意圖裡點名。清單為空請先到「RefMod 編譯」面板建立。":
      "Press “Import RefMod” to multi-select baked character latents (the character image's VAE output — identity equals a sheet upload); each row's right side is that character's appearance, auto-read from the RefMod file — press 🤖 to extract from the thumbnail if missing. For multiple people, import one each and name them in the swap intent below. Empty list? Bake one in the RefMod compiler first.",
    "🧬 導入 RefMod…": "🧬 Import RefMod…", "🧬 導入 RefMod": "🧬 Import RefMod",
    "尚未導入 — 可導入多個(每人一個)": "None imported — you can import several (one per person)",
    "換人意圖(你的語言)": "Swap intent (your language)",
    "直接寫你要換誰、換成誰,可點名 RefMod 名稱,例:左邊的人換 PAKO,右邊的人換 LAMSUET。✨ 優化提示詞 會把點名的 RefMod 綁定到它的外貌描述,產出下方最終英文提示詞。":
      "Write who to replace and with whom in your own words — you may name RefMods, e.g. “swap the person on the left with PAKO, the one on the right with LAMSUET”. ✨ Optimize prompt binds each named RefMod to its appearance description and produces the final English prompt below.",
    "例:左邊的人換 PAKO,右邊的人換 LAMSUET,保留原本的動作、鏡頭與背景":
      "e.g. swap the person on the left with PAKO, the person on the right with LAMSUET; keep the original actions, camera and background",
    "優化用的 LLM 設定檔(留空 = 系統設置目前啟用的默認檔)": "LLM profile for optimization (blank = the default enabled in Settings)",
    "依已導入 RefMod 的數量與外貌描述,把上方意圖優化為最終英文換人提示詞":
      "Optimizes the intent above into the final English swap prompt using the imported RefMods' count and appearance descriptions",
    "最終提示詞(英文 · 提交用)": "Final prompt (English · submitted as-is)",
    "由 ✨ 優化提示詞 生成,可直接手動修改後提交;引用 <Video 1>,不要寫 <Picture N>。":
      "Generated by ✨ Optimize prompt; edit freely before submitting. Reference <Video 1>, never <Picture N>.",
    "按「✨ 優化提示詞」自動生成,或直接貼上英文換人指令":
      "Press “✨ Optimize prompt” to generate, or paste an English swap instruction",
    "載入原影片自動對齊其長度(超出引擎上限自動鉤住);1–60 可拉桿微調。":
      "Auto-matches the source video's length on load (clamped to the engine limit); drag to fine-tune 1–60 s.",
    "先選原影片並導入 RefMod": "Choose the source video and import a RefMod first",
    "勾選本次換人要用的角色(可多選,每人一個);外貌描述會在導入後逐列顯示,沒有描述的點列右 🤖 提取。清單為空請先到「RefMod 編譯」面板烘培。":
      "Check the characters to use in this swap (multi-select, one per person); appearances show per row after import — press 🤖 on a row if one is missing. Empty list? Bake one in the RefMod compiler first.",
    "未選擇": "None selected", "已選 ": "Selected ", "＋ 導入所選": "＋ Import selected",
    "讀取 RefMod 清單失敗": "Failed to load the RefMod list",
    "請先勾選至少一個 RefMod": "Check at least one RefMod first",
    "已導入 RefMod": "RefMods imported", "已導入": "Imported",
    "無外貌描述 — 導入後點 🤖 提取": "No appearance — import it and press 🤖 to extract",
    "尚無 RefMod — 請先到「RefMod 編譯」面板烘培": "No RefMod yet — bake one in the RefMod compiler first",
    "無縮圖(來源可能是影片)": "No thumbnail (source may be a video)",
    "外貌描述(英文短語)— 留空點右側 🤖 自動提取": "Appearance (short English phrase) — leave blank and press 🤖 to auto-extract",
    "用這個 RefMod 的縮圖提取外貌並寫回它自己的檔案(需已在系統設置配置視覺模型)":
      "Extracts this RefMod's appearance from its thumbnail and writes it back into its own file (requires a vision model in Settings)",
    "請先導入 RefMod": "Import a RefMod first",
    "按「導入 RefMod」多選已烘培的角色 latent(即角色圖的 VAE 輸出,身份與傳圖等價);每列右側是該角色的外貌描述,會自動從 RefMod 檔案讀入,沒有就點 🤖 用縮圖提取。清單為空請先到「RefMod 編譯」面板建立。":
      "Press “Import RefMod” to multi-select baked character latents (VAE outputs of character images — identity-equivalent to passing the image). The right of each row shows that character’s appearance, auto-read from the RefMod file; if missing, press 🤖 to extract from the thumbnail. If the list is empty, create one in the “RefMod compiler” panel first.",
    "已提取外貌並存回 RefMod 檔案 — 下次導入自動帶入(請核對)":
      "Appearance extracted and saved into the RefMod file — it will auto-fill on next import (please verify)",
    "請先用你自己的語言寫換人意圖(例:左邊的人換 PAKO)":
      "Write your swap intent in your own language first (e.g. swap the person on the left with PAKO)",
    "請先按「🧬 導入 RefMod」導入至少一個": "Press “🧬 Import RefMod” and import at least one first",
    "⏳ 優化中…": "⏳ Optimizing…", "模型無回應": "The model returned nothing",
    "已生成最終英文提示詞 — 請核對後提交": "Final English prompt generated — please verify before submitting",
    "還差最終提示詞(寫意圖按「✨ 優化提示詞」或直接貼上)":
      "Final prompt missing (write the intent and press “✨ Optimize prompt”, or paste one)",
    "請先按「✨ 優化提示詞」或填寫最終提示詞": "Press “✨ Optimize prompt” first, or fill the final prompt",
    /* 🧬 RefMod 換人 › ⚙ 引擎參數(進階區) */
    "⚙ 引擎參數(參考解析度・輸出解析度・負向提示詞・附加 CLI・最終命令)":
      "⚙ Engine parameters (reference resolution · output resolution · negative prompt · extra CLI · final command)",
    "原片參考解析度 guide_mp": "Source reference resolution guide_mp",
    "例:0.28mp(留空 = 引擎默認)": "e.g. 0.28mp (blank = engine default)",
    "輸出解析度 size": "Output resolution size",
    "例:1024x576 或 0.57mp(留空 = 跟隨原片)": "e.g. 1024x576 or 0.57mp (blank = follow the source)",
    "例:--vram-budget 18gb --ref-tokens 512": "e.g. --vram-budget 18gb --ref-tokens 512",
    "附加 CLI": "Extra CLI",
    "負向提示詞(選填,英文)": "Negative prompt (optional, English)",
    "例:extra people, deformed face(留空 = 不傳 --prompt-neg)": "e.g. extra people, deformed face (blank = no --prompt-neg)",
    "🔍 預覽最終引擎命令": "🔍 Preview final engine command",
    "不提交、不佔 GPU:後端解析後顯示實際會執行的完整 tela 命令,含 preset、checkpoint、量化、幀數、音軌等所有未顯示的隱含參數":
      "No submit, no GPU use: the backend resolves and shows the exact full tela command — including every implicit parameter not shown here (preset, checkpoint, quantization, frames, audio)",
    "以上全部留空 = 引擎默認配方;此面板提交固定走 Viggle Remake(忠實編輯,沿用原片音軌)":
      "All blank = the engine's default recipe; this panel always submits via Viggle Remake (faithful edit, keeps the source audio track)",
    "請先填寫最終提示詞": "Fill the final prompt first",
    "請先按「✨ 優化提示詞」或填寫六段式提示詞": "Press “✨ Optimize prompt” first, or fill the six-section prompt",
    "RefMod 換人模板(點名綁定 — 🧬 視頻換人(VIGGLE)面板「✨ 優化提示詞」專用":
      "RefMod swap template (name-binding — for the 🧬 Video Swap (VIGGLE) panel's “✨ Optimize prompt”",
    "用戶以原語言寫換人意圖並點名 RefMod(例:左邊的人換 PAKO);{{refmods}} 會注入「名稱: 外貌描述」清單,模板任務是把點名綁定到對應描述,產出最終英文換人提示詞。名稱本身不要出現在輸出裡。":
      "The user writes the swap intent naming RefMods (e.g. swap the left person with PAKO); {{refmods}} injects a “name: appearance” list — the template must bind each named RefMod to its description and produce the final English swap prompt. The names themselves must not appear in the output.",
    "後端尚未更新 — 請到「服務控制 › 🔄 重啟 WEBUI」重啟後重新打開本頁,即可載入 RefMod 換人默認模板":
      "Backend not updated yet — restart via “Service control › 🔄 Restart WEBUI” and reopen this page to load the RefMod swap default template",
    /* 🎞 Ref2VA 換人(六段式面板:有原片=再生成換人,無原片=純文字生視頻) */
    "🎞 視頻換人(REF2VA)": "🎞 Video Swap (REF2VA)",
    "導入 RefMod → 寫意圖 → ✨ 優化出六段式提示詞 → 提交(Ref2VA 經典 · 選了原影片=再生成換人,不選=純文字生視頻)":
      "Import RefMod → write intent → ✨ optimize into a six-section prompt → submit (Ref2VA classic · with a source video = regenerate-swap, without = pure text-to-video)",
    "選填。選了=用 Ref2VA 對原片換人:模型會重新生成(保留鏡頭、動作與場景特徵,但非逐幀復刻,要忠實編輯請用 🧬 視頻換人(VIGGLE))。不選=純文字生視頻:RefMod 角色直接出現在你描述的新場景。":
      "Optional. With a video = Ref2VA swaps people by regenerating it (keeps camera, motion and scene character, but is not a frame-exact edit — use 🧬 Video Swap (VIGGLE) for faithful editing). Without = pure text-to-video: the RefMod characters appear in your described scene.",
    "選擇原影片(可免)": "Choose source video (optional)",
    "留空 = 純文字生視頻 · 選了 = 再生成換人": "Empty = text-to-video · chosen = regenerate-swap",
    "移除原影片(切回純文字生視頻)": "Remove source video (back to text-to-video)",
    "提交後自動追蹤本面板最後一個任務,完成即在這裡播放;選了原影片時可與原片聯動比對。成片同時存入作品庫 › 替換。":
      "Auto-tracks this panel's last task and plays it here when done; with a source video you can compare them in sync. Results also save to Library › Swaps.",
    "拖曳同時定位兩條影片": "Drag to seek both videos together",
    "按「導入 RefMod」多選已烘培的角色 latent(即角色圖的 VAE 輸出,身份與傳圖等價);每列右側是該角色的外貌描述,會自動從 RefMod 檔案讀入,沒有就點 🤖 用縮圖提取。清單為空請先到「RefMod 編譯」面板建立。":
      "“Import RefMod” multi-selects baked character latents (VAE outputs of character images — equivalent to passing the image). Each row shows that character's appearance, auto-loaded from its RefMod file; press 🤖 to extract one from the thumbnail if missing. Empty list? Bake one in the RefMod compiler panel first.",
    "選了原影片:寫你要換誰、換成誰,可點名 RefMod,例:左邊的人換 PAKO,右邊的人換 LAMSUET,保留動作與鏡頭。未選原影片:寫你要生成的場景與角色,例:PAKO 和 LAMSUET 在雨夜的東京街頭並肩撐傘走,霓虹倒影。✨ 優化提示詞 會把 RefMod 綁定到外貌描述,產出六段式 Ref2VA 提示詞。":
      "With a source video: say who to swap for whom, naming RefMods (e.g. swap the left person with PAKO, the right with LAMSUET; keep motion and camera). Without: describe the scene and characters to generate (e.g. PAKO and LAMSUET walking side by side under umbrellas on a rainy Tokyo street, neon reflections). “✨ Optimize prompt” binds each RefMod to its appearance and produces a six-section Ref2VA prompt.",
    "有原片:例:左邊的人換 PAKO,右邊的人換 LAMSUET,保留動作、鏡頭與背景 / 無原片:例:PAKO 與 LAMSUET 在雨夜東京街頭並肩撐傘走,霓虹倒影,電影感":
      "With video e.g.: swap the left person with PAKO, the right with LAMSUET, keep motion, camera and background / Without e.g.: PAKO and LAMSUET walking side by side under umbrellas on a rainy Tokyo street, neon reflections, cinematic",
    "最終提示詞(英文 · 六段式 · 提交用)": "Final prompt (English · six-section · submitted)",
    "由 ✨ 優化提示詞 生成(Ref2VA 官方六段式:subject_definitions / summary / retention_analysis / detailed_description / overall_soundscape / non_diegetic_music),可直接手動修改後提交。":
      "Generated by “✨ Optimize prompt” (official Ref2VA six-section format: subject_definitions / summary / retention_analysis / detailed_description / overall_soundscape / non_diegetic_music). You may edit it manually before submitting.",
    "按「✨ 優化提示詞」自動生成六段式 Ref2VA 提示詞,或直接貼上":
      "Press “✨ Optimize prompt” to generate a six-section Ref2VA prompt, or paste one",
    "選了原影片:載入即自動對齊其長度(超出引擎上限自動鉤住);1–60 可拉桿微調。純文字生視頻:自行決定時長。":
      "With a source video: auto-matches its length on load (capped at the engine limit); fine-tune 1–60 with the slider. Text-to-video: choose the duration yourself.",
    "純文字生視頻沒有原片可參照,需指定輸出畫幅(解析度沿用系統設置的默認 MP)。選了原影片時輸出自動跟原片,此項隱藏。":
      "Text-to-video has no source to follow, so pick an output aspect (resolution uses the default MP from Settings). Hidden when a source video is chosen — the output follows it.",
    "依已導入 RefMod 的數量與外貌描述,把上方意圖優化為六段式 Ref2VA 提示詞(有原片=換人編輯,無原片=參考生成)":
      "Optimizes the intent above into a six-section Ref2VA prompt using the imported RefMods and their appearances (with video = swap edit, without = reference generation)",
    "🚀 開始 視頻換人(REF2VA)": "🚀 Start video swap (REF2VA)",
    "導入 RefMod 並寫意圖(選原影片=換人,不選=純文字生視頻)":
      "Import RefMods and write an intent (with a source video = swap, without = text-to-video)",
    "🧬 導入 RefMod(Ref2VA)": "🧬 Import RefMod (Ref2VA)",
    "勾選本次要用的角色(可多選,每人一個);外貌描述會在導入後逐列顯示,沒有描述的點列右 🤖 提取。清單為空請先到「RefMod 編譯」面板烘培。":
      "Check the characters to use (multi-select, one per person); appearances show per row after import — press 🤖 on a row to extract a missing one. Empty list? Bake in the RefMod compiler panel first.",
    "請先寫要生成的場景與角色(例:PAKO 與 LAMSUET 在雨夜街頭並肩撐傘走)":
      "Describe the scene and characters to generate first (e.g. PAKO and LAMSUET walking side by side under umbrellas on a rainy street)",
    "已生成六段式提示詞 — 請核對後提交": "Six-section prompt generated — please verify before submitting",
    "已生成 — 但模型似乎未輸出完整六段式(可能被截斷),請核對":
      "Generated — but the model seems not to have output the full six sections (possibly truncated); please verify",
    "還差最終提示詞(寫意圖按「✨ 優化提示詞」或直接貼上六段式)":
      "Final prompt missing (write the intent and press “✨ Optimize prompt”, or paste a six-section prompt)",
    "🎞 視頻換人(REF2VA)完成": "🎞 Video swap (REF2VA) finished",
    "抽取影格失敗": "Frame extraction failed", "抽取影格逾時": "Frame extraction timed out",
    "請先上傳新角色圖片": "Upload the character image first",
    "角色圖上傳失敗:": "Character image upload failed: ", "影片上傳失敗:": "Video upload failed: ",
    "參考圖上傳失敗:": "Reference upload failed: ", "遮罩上傳失敗:": "Mask upload failed: ",
    "LoRA(可選,僅 Ref2VA)": "LoRA (optional, Ref2VA only)",
    "留空=用設定檔的換人 LoRA 預設;填檔案名則覆蓋。Viggle 引擎走 preset,不適用。":
      "Empty = the configured swap LoRA default; a file name overrides it. Viggle engines use the preset — not applicable.",
    "留空 = 引擎預設": "empty = engine default", "LoRA 強度": "LoRA strength",
    "參考遮罩 --mask(可選,僅 Ref2VA)": "Reference mask --mask (optional, Ref2VA only)",
    "只替換遮罩內區域(例:只換臉不換身);上傳黑白遮罩圖,白=要換的區域。Viggle 引擎不適用。":
      "Replaces only inside the mask (e.g. face but not body); upload a black/white mask, white = area to swap. Not for Viggle engines.",
    "角色類型": "Character type",
    "寫進換人詞的風格定位:真人寫實 / 3D 卡通 Q版(自動提精細度)/ 二次元動漫。":
      "Style wording written into the prompt: photorealistic / 3D cartoon chibi (auto detail boost) / 2D anime.",
    "真人寫實": "Photorealistic", "3D 卡通 / Q版": "3D cartoon / chibi", "二次元動漫": "2D anime",
    "進階選項": "Advanced options", "角色圖是三視圖": "Character image is a turnaround",
    "保留原背景光影": "Keep original background & lighting",
    "④ 輸出規格": "④ Output specs",
    "時長模式": "Duration mode",
    "先試 5 秒 = 只換開頭 5 秒快速驗證;自訂 = 依右側秒數(從原片開頭起算)。":
      "Try 5s = swap only the first 5 seconds for a quick check; custom = seconds on the right (from the video start).",
    "先試 5 秒(推薦)": "Try 5 seconds first (recommended)", "自訂秒數": "Custom seconds",
    "auto = 跟隨原片(推薦)。需與解析度同時明示才會覆蓋輸出尺寸。":
      "auto = follow the source (recommended). Output size is overridden only when both aspect and resolution are set.",
    "auto(跟原片)": "auto (follow source)",
    "常用建議:豎人物 9:16+0.98(720p);橫場景 16:9+0.98;求快 0.41(480p)。需與畫幅同時選擇才生效。":
      "Common picks: vertical person 9:16+0.98 (720p); wide scene 16:9+0.98; fast 0.41 (480p). Takes effect only together with an aspect choice.",
    "超分(接力)": "Upscale (chained)",
    "換人完成後自動接一筆「高畫質超分」任務(需保持本頁開啟;超分失敗不影響換人成片)。":
      "After the swap finishes, an HD upscale job is queued automatically (keep this page open; an upscale failure never affects the swap result).",
    "RelayVSR ×2": "RelayVSR ×2",
    "同參數跑多張對比;先跑 1 張,滿意再重複。":
      "Run the same parameters multiple times to compare; start with 1, repeat only takes you like.",
    "種子策略": "Seed strategy",
    "每次隨機 = 每張不同種子;遞增 = 以 Seed 為基準逐張 +1(Seed 留空時仍隨機)。":
      "Random = a different seed per take; increment = seed base +1 per take (still random if Seed is empty).",
    "每次隨機": "Random each time", "遞增(需填 Seed)": "Increment (requires Seed)",
    "換人進行中 — 完成後自動接力超分(請保持本頁開啟)": "Swapping — upscale chains automatically on completion (keep this page open)",
    "換人完成 — 超分已接力入列": "Swap done — upscale chained into the queue",
    "🎭 換人完成 → 超分已入列": "🎭 Swap done → upscale queued",
    "超分接力失敗:": "Upscale chain failed: ", "換人未成功 — 未接力超分": "Swap did not finish — upscale not chained",
    /* 🎭 換人面板美化(分段引擎 / 素材槽 / 進階收攏) */
    "Ref2VA 換人": "Ref2VA swap", "Ref2VA 剪輯": "Ref2VA edit", "Viggle 編輯": "Viggle edit",
    "Ref2VA 經典:角色設定圖 + 原片逐幀替換,保真最高;提示詞請用「H3 六段式」(實測必選);可掛 LoRA / 遮罩 / RefMod":
      "Ref2VA classic: character sheet + per-frame replacement of the source, highest fidelity; use the H3 six-section prompt (required in practice); accepts LoRA / mask / RefMod",
    "Ref2VA 剪輯:以提示詞編輯原片內容(改服裝、場景等),不需角色圖":
      "Ref2VA edit: edit the source video's content with a prompt (outfit, scene, …) — no character image needed",
    "Viggle 換人:走 viggle-remake 配方(6 步),速度快、動作遷移強;可錨定關鍵幀":
      "Viggle swap: viggle-remake recipe (6 steps), fast with strong motion transfer; keyframes can be anchored",
    "Viggle 編輯:一句指令改影片內容;官方守衛仍需角色圖或 RefMod 作參考":
      "Viggle edit: change video content with one instruction; the official guard still needs a character image or RefMod as reference",
    "② 新角色與原影片": "② New character & source video",
    "② 原影片與成品、新角色": "② Source video & result, new character",
    "▶ 聯動播放(原片 ⇄ 成片)": "▶ Sync play (source ⇄ result)", "⏸ 暫停": "⏸ Pause",
    "兩邊從頭同步播放,方便比對動作與身份;再點一次暫停": "Plays both from the start in sync to compare motion and identity; click again to pause",
    "拖拉同時定位原片與成片": "Drag to seek both the source and the result together",
    "需同時已有原影片與成品才能聯動播放": "Both a source video and a result are needed for sync play",
    "播放失敗:素材尚未就緒,可稍後重試": "Playback failed: a clip is not ready yet — try again shortly",
    "原影片:被替換角色的來源影片,輸出尺寸跟隨原片;試片建議先 5 秒。成品欄:提交後自動追蹤本面板最後一個換人任務,完成即可直接播放比對;兩側播放器等大,下方「▶ 聯動播放」可讓原片與成片從頭同步播放,進度條可拖拉同時定位兩支影片、右端顯示秒數。新角色輸入區(下方):角色圖單張全身/半身設定圖或人臉圖(三視圖更佳),可再附加參考圖與 RefMod;上傳或更換任一素材後會自動 AI 拆描述(失敗可手動點「AI 拆圖」)。":
      "Source video: the video whose character is replaced; output size follows it — start with a 5s test. Result: after submit it tracks this panel's last swap job and plays here for comparison; both players are the same size, the “▶ Sync play” button below starts them together from frame 0, and the scrubber seeks both videos at once with current/total seconds shown at the right end. New-character area (below): one full/half-body sheet or face photo (turnaround works best), plus optional extra reference images and RefMods; uploading or replacing any asset auto-runs the AI description read (if it fails, use “AI read” manually).",
    "上傳新角色圖片": "Upload new character image",
    "全身 / 半身 / 三視圖最佳 · 點擊選擇檔案 · 只掛 RefMod 時可留空": "Full / half body / turnaround works best · click to choose a file · leave empty when using a RefMod only",
    "無縮圖": "no thumbnail",
    "點 ✕ 可重選 · 更換後自動 AI 拆描述": "✕ to re-pick · replacing an asset auto-runs the AI read",
    "點 ✕ 可重選": "✕ to re-pick",
    "選擇原影片": "Choose source video",
    "被替換角色的來源影片 · 輸出尺寸跟隨原片": "The source video whose character is replaced · output size follows it",
    "📂 媒體庫": "📂 Media library", "🖥 上傳檔案": "🖥 Upload file", "移除": "Remove",
    "Seed(留空隨機)": "Seed (empty = random)",
    "追加參考圖": "Extra reference images", "+ 上傳(≤6)": "+ Upload (≤6)",
    "尚未附加 — 留空 = 僅按角色圖自由換裝": "None attached — leave empty = dress freely from the character image",
    "⚙ LoRA 與遮罩(僅 Ref2VA)": "⚙ LoRA & mask (Ref2VA only)",
    "⚙ 接力與批量(超分 · 重複 · 種子)": "⚙ Chaining & batch (upscale · repeats · seed)",
    "AI 拆圖模型": "AI read model",
    "只影響兩側「AI 拆圖」讀圖用的 LLM 設定檔;默認 = 使用「LLM 設置」中目前啟用的設定檔。需選具視覺能力的模型。":
      "Only affects which LLM profile the two “AI read” buttons use; default = the profile currently active in LLM settings. Pick a vision-capable model.",
    "默認(目前啟用)": "Default (currently active)", "(默認)": "(default)",
    "重新讀取我的 RefMod": "Reload my RefMods",
    "重新讀取 LLM 設定檔": "Reload LLM profiles",
    "已更新 AI 拆圖模型清單": "AI read model list updated", "讀取 LLM 清單失敗:": "Failed to load LLM list: ",
    "載入失敗 — 按 ↻ 重試": "Load failed — press ↻ to retry",
    "模型未回傳可解析的外貌描述,請重試或手填": "The model returned no parseable description — retry or fill it in manually",
    "模型未回傳可解析結果,請重試或手填": "The model returned no parseable result — retry or fill it in manually",
    "🎬 成品 — 提交後自動顯示於此": "🎬 Result — appears here automatically after submit",
    "⏳ 換人進行中 — 完成後自動顯示成品": "⏳ Swap in progress — the result appears here when done",
    "完成 — 可直接播放比對": "Done — play to compare",
    "🎬 換人成品已顯示於成品欄": "🎬 Swap result shown in the result column",
    "正在讀取原片(抽 3 影格)…": "Reading source video (sampling 3 frames)…",
    "正在讀取新角色外貌…": "Reading new character appearance…",
    "自動讀取失敗 — 可手動點「AI 拆圖」重試": "Auto read failed — try the “AI read” button manually",
    "AI 辨別:": "AI identified: ",
    "未能確定替換對象 — 若原片有多人,請在「原人物描述」手動描述要換的那位":
      "Could not pin down the replacement target — if the source has multiple people, describe the one to replace in “Original subject” manually",
    /* 換人提示詞英文化(17862 _build_swap_prompt 等價:英文 + <Picture 1>/<Video 1> 標籤) */
    "H3 六段式框架(英文,經典引擎必選)": "H3 six-section framework (English, required for the classic engine)", "精簡一句(英文,Viggle 適用)": "One-liner (English, for Viggle)",
    "兩種都生成英文提示詞(引擎按「英文 + <Picture 1>/<Video 1> 參考標籤」訓練,中文提示詞不會執行替換)。實測:Ref2VA 經典引擎需六段式才會執行替換(精簡一句常只沿原片續拍);Viggle Remake 用精簡一句即可。組裝結果可自由編輯。":
      "Both build English prompts (the engine is trained on English + <Picture 1>/<Video 1> reference labels; Chinese prompts do not trigger replacement). In practice: the Ref2VA classic engine only performs the swap with the six-section framework (the one-liner often just continues the source footage); Viggle Remake works with the one-liner. The result stays editable.",
    "英文短語,例:man in a white shirt at center / golden retriever on the left(單主體鏡頭留空即可);AI 拆圖自動讀取":
      "English phrase, e.g. man in a white shirt at center / golden retriever on the left (leave empty for single-subject shots); AI read fills it",
    "20-40 詞英文外貌描述(性別、髮型/毛色、服飾、體型);AI 拆圖自動讀取並同時判定類型/三視圖":
      "20-40 word English appearance (gender, hair/fur, outfit, build); AI read fills it and also detects type/turnaround",
    "留空即可:點「✨ 優化換人詞」會依左欄描述與所選引擎自動生成(Ref2VA→六段式換人,Viggle→精簡編輯指令;支持純 RefMod);也可先寫草稿再按鍵優化":
      "Leave it empty: “✨ Optimize swap prompt” generates from the left-column descriptions using the selected engine (Ref2VA → six-section swap, Viggle → concise edit instruction; pure RefMod supported); or draft first and press to optimize",
    "已讀取新角色外貌(英文)": "New character look read (English)",
    "已讀取原片主體特徵(英文)": "Source subject read (English)",
    "單主體鏡頭 — 原人物描述留空即可": "Single-subject shot — leave the original description empty",
    "FaceFix · 沿用人臉以外的原片畫面": "FaceFix · keeps everything outside the mask",
    "② 選擇影片(來自媒體庫)": "② Choose a video (from the media library)",
    "📂 從媒體庫選擇影片": "📂 Pick video from media library", "尚未選擇": "Not selected yet",
    "③ 塗抹遮罩(白色 = 要重繪的區域,通常是臉)": "③ Paint the mask (white = area to repaint, usually the face)",
    "筆刷": "Brush", "🧽 清除": "🧽 Clear",
    "▦ 全選(整幅精修)": "▦ Full frame (whole-frame refine)", "或上傳遮罩圖:": "or upload a mask image:",
    "拖動影片進度條,停下來的地方就是當前影格(會自動取為遮罩底圖),直接用筆刷塗出臉部;提交時遮罩會自動轉成 PNG 上傳。若已另行上傳遮罩圖,則以上傳的為準。":
      "Drag the video's seek bar — where it stops is the current frame (auto-loaded as the mask base). Paint over the face with the brush; the mask is auto-converted to PNG and uploaded on submit. An uploaded mask image takes precedence.",
    "① 重繪參數": "① Repaint parameters",
    "修臉建議 0.6~0.7;過低=只軟化不修復": "0.6-0.7 recommended for face fix; too low = softens without repairing",
    "Seed(默認沿用原片)": "Seed (defaults to the original)",
    "重繪提示詞(留空 = 人臉強化提示)": "Repaint prompt (empty = face-enhance prompt)",
    "🚀 開始修臉(局部重繪)": "🚀 Start face fix (inpaint)",
    "提交時沿用原片的模型 / 量化 / 採樣 / 規格參數,加上 canvas + mask + --facefix 只重繪遮罩區域(引擎會自動裁剪重繪並貼回)。完成後在作品庫可見,工作流標示為「局部重繪修臉」;進度在佇列頁查看。":
      "The submission reuses the source video's model / quantization / sampling / spec parameters plus canvas + mask + --facefix, repainting only the masked area (the engine crops, repaints and composites it back). The result appears in the Library tagged \"局部重繪修臉\"; progress shows on the Queue page.",
    "🗂 媒體庫": "🗂 Media Library", " — 選擇要局部重繪的影片": " — pick a video to repaint",
    "按影片縮圖右上角「✔ 選擇此影片」選為底片,左上角「ℹ️ 詳細」查看生成參數;影片可直接播放預覽。資料夾 / 篩選 / 排序 / 視圖的選擇會記住,預設顯示全部。":
      "Use \"✔ Use this video\" (top-right of the thumbnail) to set the base clip and \"ℹ️ Details\" (top-left) for generation parameters; videos play inline. Folder / filter / sort / view choices are remembered; everything is shown by default.",
    "沒有符合的媒體": "No matching media", "✔ 選擇此影片": "✔ Use this video",
    " — 選擇素材(影片/圖片)": " — pick media (video/image)",
    " — 多選加入測試台參考媒體(可連續按,完成後關閉)": " — multi-select into bench reference media (keep clicking; close when done)",
    "按卡片右上角「✔ 加入參考」把素材加入測試台參考媒體,選完再關閉(音訊/圖片/影片皆可;已在列表中的會自動跳過)。資料夾 / 篩選 / 排序 / 視圖的選擇會記住。":
      "Use \"✔ Add as reference\" (top-right of a card) to add media to the bench — audio / image / video all work; files already in the list are skipped. Close the window when done. Folder / filter / sort / view choices are remembered.",
    "✔ 加入參考": "✔ Add as reference",
    "📂 從作品庫導入…": "📂 Import from library…",
    "從作品庫/媒體庫挑選既有素材加入參考媒體:支援資料夾 / 類型(含音訊)/ 排序 / 網格清單篩選;按「✔ 加入參考」可連續多選,完成後關閉":
      "Pick existing media from the Library / Media folders as reference: full folder / type (incl. audio) / sort / grid-list filtering; click \"✔ Add as reference\" repeatedly, then close.",
    "此檔案已在參考媒體中": "This file is already in the reference list",
    "參考圖已達上限(9)": "Image reference limit reached (9)",
    "參考影片已達上限(16)": "Video reference limit reached (16)",
    "參考音訊已達上限(16)": "Audio reference limit reached (16)",
    "時間 新→舊": "Time ↓ (newest first)", "時間 舊→新": "Time ↑ (oldest first)",
    "大小 大→小": "Size ↓ (largest first)", "耗時 長→短": "Gen time ↓ (slowest first)",
    "原片": "Source", "修復成片": "Repaired result",
    "縮放": "Zoom", "請先選擇影片": "Select a video first",
    "尚未生成 — 提交後成片完成時會自動顯示在這裡,與原片並排對比": "Not generated yet — after submitting, the result appears here automatically, side by side with the source",
    "🎭 修臉完成 — 右側即成片": "🎭 Face fix done — result on the right",
    "✅ 已完成 — 成片路徑取得失敗,請到作品庫查看": "✅ Done — could not fetch the result path; check the Library",
    "已取影格 — 用筆刷塗出要重繪的區域": "Frame grabbed — paint the area to repaint",
    "影片尚未就緒 — 拖動進度條到要修的影格": "Video not ready — drag the seek bar to the frame to fix",
    "請先取影格並塗遮罩(或上傳遮罩圖)": "Grab a frame and paint a mask first (or upload a mask image)",
    "請先從媒體庫選擇影片": "Pick a video from the media library first",
    "已上傳遮罩圖(提交時以上傳的為準)": "Mask image uploaded (used on submit)",
    "遮罩準備失敗": "Failed to prepare the mask", "🎭 修臉任務已入列": "🎭 Face-fix task queued",
    /* bench tab */
    "⚗ 測試台": "⚗ Test Bench",
    "LightX2V 8步": "LightX2V 8-step",
    "AnyFlow2 4步": "AnyFlow2 4-step", "Pika Flex 6步": "Pika Flex 6-step", "CZX 15步": "CZX 15-step", "原生 25步": "Native 25-step", "pi-H3 4步": "pi-H3 4-step",
    "FL2VA 主力穩態": "FL2VA mainline", "抽卡 / 圖生極速": "Gacha / i2v speed", "無LoRA 電影質感": "No-LoRA cinematic", "TeaCache 滿血": "TeaCache full-quality", "DWD 免解碼秒出": "DWD decoder-free",
    "首推": "Top pick", "極速": "Fastest", "口碑": "Acclaimed", "滿血": "Full",
    "進階(分窗 / Spark 微調 / 核心加速 — 留空=不傳,維持原配方)": "Advanced (windowing / Spark tuning / core accel — empty = not sent, keeps recipe)",
    "每條 = 官方可重複的 --lora 檔:強度:模式。fold 僅限 INT8/BF16 底座(0ms),INT4/NVFP4 用 branch;兩條蒸餾 LoRA 不可同掛。":
      "Each row = one repeatable official --lora file:strength:mode. fold requires an INT8/BF16 base (0ms); use branch on INT4/NVFP4; two distilled LoRAs must not stack.",
    "附加 CLI 參數": "Extra CLI args", "Spark Tau": "Spark Tau", "Spark Warmup": "Spark Warmup", "Spark Min Rows": "Spark Min Rows",
    "ref-cache(DNA)": "ref-cache (DNA)", "例:1.3": "e.g. 1.3", "例:0.2": "e.g. 0.2", "例:12288": "e.g. 12288", "例:--cuda-graph on": "e.g. --cuda-graph on",
    "(CZX 推薦)": "(CZX recommended)",
    "Ref2VA(多參考)": "Ref2VA (multi-ref)", "FL2VA(文生/首尾幀)": "FL2VA (t2v / first-last frame)", "FL2VA(文生)": "FL2VA (t2v)",
    "參考媒體(REF2VA 多參考)": "Reference Media (REF2VA multi-ref)",
    "參考媒體(有參考自動 REF2VA · 清空自動 FL2VA)": "Reference Media (auto REF2VA when present · auto FL2VA when cleared)",
    "使用參考媒體(關閉 = 不傳 --ref,純文字流)": "Use reference media (off = no --ref, pure text flow)",
    "拖放或點擊上傳 參考圖/影片/音訊(最多 9 圖 / 16 影片 / 16 音訊;自動標記 <Picture N>/<Video N>/<Audio N>,點標籤插入提示詞;拖曳卡片或 ◀▶ 調序;右下角圓形徽章=保留/音色級別(提示詞優化會跟從);卡片下方 MP 輸入框=參考解析度,0=自動、0.23 只借動作/鏡頭、0.92 完整外貌)":
      "Drop or click to upload reference images/videos/audio (max 9 images / 16 videos / 16 audio; auto-tagged <Picture N>/<Video N>/<Audio N> — click a tag to insert it into the prompt; drag cards or use ◀▶ to reorder; the round badge at bottom-right sets the retention/voice level (the prompt optimizer follows it); the MP field under each card sets that reference's resolution — 0 = auto, 0.23 borrows motion/camera only, 0.92 keeps full appearance)",
    "多參考(最多 9 圖 / 16 影片 / 16 音訊;自動標記 <Picture N>/<Video N>/<Audio N>,點徽章插入提示詞;↑↓ 調序;chip 上可填 :size 後綴如 0.92mp)":
      "Multi-reference (max 9 images / 16 videos / 16 audio; auto-tagged <Picture N>/<Video N>/<Audio N> — click a badge to insert it into the prompt; ↑↓ reorder; chips accept a :size suffix like 0.92mp)",
    "參考媒體已達上限(41)": "Reference media limit reached (41)",
    "服裝開關:✓=用 RefMod 烘焙的服裝(提示詞鎖 clothing);✕=不用它,衣服由你在提示詞指定的 <Picture N> 搭配(標準行改為只鎖臉/髮型/體型;強度 1.0 會鎖死烘焙服裝,關閉時自動調 0.7)":
      "Outfit switch: ✓ = use the RefMod's baked outfit (prompt locks clothing); ✕ = drop it and dress the subject with the <Picture N> you name in your prompt (the standard lines lock face/hairstyle/build only; strength 1.0 hard-locks the baked outfit, so turning this off auto-lowers it to 0.7)",
    "聲線開關:✓=用 RefMod 內烘焙的聲音特質;✕=不用它,聲線由你在提示詞指定的 <Audio N> 搭配(標準行聲明音色以提示詞的音訊參考為準)。注意:RefMod 的音頻 latent 仍會進引擎,此開關是提示詞層 steer,要徹底剝離聲線請烘焙不含音頻的 RefMod":
      "Voice switch: ✓ = use the RefMod's baked voice character; ✕ = drop it and take the timbre from the <Audio N> you name in your prompt (the standard lines state that voice follows the prompt's audio reference). Note: the RefMod's audio latent still enters the engine — this is prompt-level steering; to fully strip the voice, bake a RefMod without audio",
    "已停用 RefMod 服裝:強度調至 0.7 — 1.0 會鎖死烘焙服裝,0.7 鬆開紋理保留身份":
      "RefMod outfit disabled: strength lowered to 0.7 — 1.0 hard-locks the baked outfit; 0.7 releases texture while keeping identity",
    "↻ 載入清單": "↻ Load list",
    "🧬 選擇 RefMod…": "🧬 Select RefMod…",
    "🧬 選擇 RefMod": "🧬 Select RefMod",
    "↻ 重新載入": "↻ Reload",
    "點卡片即可掛上 / 取消(✓ = 已選)。強度與 COPIES 在選中卡片縮圖下方直接調整;提交時以 name:強度:copies 隨 --refmod 送出。":
      "Click a card to attach / detach (✓ = selected). Strength and COPIES are adjusted under each selected card's thumbnail; sent as name:strength:copies via --refmod.",
    "未選擇 — 按「🧬 選擇 RefMod…」開啟彈窗;選好後可直接在卡片上調強度/COPIES":
      "None selected — press \"🧬 Select RefMod…\" to open the dialog; afterwards you can tune strength/COPIES directly on the cards",
    "尚無 RefMod — 在「庫管理 / 個人倉庫」的 RefMod 編譯器編譯後即可在此選用":
      "No RefMods yet — compile one in the RefMod compiler under Library Manager / My Repo, then select it here",
    "RefMod 清單載入失敗": "Failed to load the RefMod list",
    "已載入 RefMod 清單": "RefMod list loaded",
    "ref-tokens(參考 token 剪枝)": "ref-tokens (reference-token pruning)",
    "(引擎默認 full)": "(engine default full)",
    "ref-tokens 後綴(:drop[:sigma])": "ref-tokens suffix (:drop[:sigma])",
    "例:0.5 或 0.5:1.0(留空=默認)": "e.g. 0.5 or 0.5:1.0 (empty = default)",
    "遮罩圖/影片路徑 或 off": "mask image/video path or off",
    "上傳遮罩": "Upload mask",
    "已上傳 ref-mask 遮罩": "ref-mask uploaded",
    "上傳失敗:無回應路徑": "Upload failed: no path in response",
    "強度": "Strength",
    "📋 自訂提示詞": "📋 Custom Prompts",
    "📋 自訂提示詞(快速填入)": "📋 Custom Prompts (quick fill)",
    "＋ 儲存目前提示詞": "+ Save current prompt",
    "與「🎒 個人倉庫 › 自訂提示詞」、「庫管理 › 提示詞庫(已儲存)」同一份資料;「填入」取代現有內容,「附加」追加到後面。「＋ 儲存目前提示詞」會同時保存原始、優化英文與中文譯本三份(📚 三段),填入時一起帶回。":
      "Same data as Personal Vault › Custom Prompts and Library Manager › Prompt Library (Saved). Fill replaces the current text; Append adds it at the end. + Save current prompt stores all three parts (original, optimized English, Chinese translation — 📚 3-part) and restores them together on fill.",
    "已儲存(原始+英文+中文三份)": "Saved (original + English + Chinese, 3 parts)",
    "已填入三份(原始→提示詞,英文→優化欄,中文→譯文欄)": "Filled all three parts (original → prompt, English → optimized, Chinese → translation)",
    "📚 三段": "📚 3-part",
    "含英文優化與中文譯本,填入時三份一起帶回": "Includes optimized English and Chinese translation; all three parts are restored on fill",
    "尚無自訂提示詞 — 到「🎒 個人倉庫 › 自訂提示詞」或按上方「＋ 儲存目前提示詞」新增":
      "No custom prompts yet — add them under Personal Vault › Custom Prompts, or click + Save current prompt above",
    "填入": "Fill", "附加": "Append",
    "已填入提示詞": "Prompt filled in", "已附加提示詞": "Prompt appended",
    "目前提示詞是空的": "The current prompt is empty",
    "🧹 清空": "🧹 Clear",
    "清空提示詞三頁(原始/EN/中文);清空前自動保存到「自訂提示詞」(含英文/中文/RefMod 掛載)":
      "Clear all three prompt tabs (Original / EN / Chinese); the current content is auto-saved to Custom Prompts first (incl. English / Chinese / RefMod mounts)",
    "提示詞欄已是空的": "The prompt fields are already empty",
    "已清空(已自動保存到自訂提示詞)": "Cleared (auto-saved to Custom Prompts)",
    "含 RefMod 掛載(名稱/強度/COPIES),填入時一併掛回": "Includes RefMod mounts (name/strength/COPIES); re-attached on fill",
    "已填入三份並掛回 RefMod": "Filled all three parts and re-attached the RefMod mounts",
    "🌊 多流生成": "🌊 Multi-flow Generate",
    "多流生成:勾選多個工作流一次全部提交(單 GPU 串行),成品記錄來源工作流,完成後可⚖比較同步播放":
      "Multi-flow: tick several workflows and submit them all at once (serial on one GPU); each output records its source workflow, then ⚖ Compare plays them in sync",
    " — 一次提交多個工作流": " — submit many workflows at once",
    "全選": "Select all", "全不選": "Select none",
    "勾選要比較的工作流(內建家族模式自動判定:有參考媒體或 RefMod → REF2VA,否則 FL2VA;我的工作流 = 個人倉庫快照),按「🚀 提交」一次全部入列(單 GPU 串行執行)。勾選會記憶,下次打開自動還原。提示詞 / 參考媒體 / RefMod 一律用目前畫面的內容;長寬比 / 解析度 / 時長 / Seed 對所有工作流統一套用目前輸出規格的數值(規格獨立於工作流,不隨配方重置),確保成片長短、清晰度一致可直接對比。每個成品的 meta 會記錄來源工作流(flow),完成後在成品欄按「⚖ 比較」可同步播放所有輸出。多流提交不含超分接力。":
      "Tick the workflows to compare (built-in families pick the mode automatically: reference media or RefMods → REF2VA, otherwise FL2VA; My workflows = personal-vault snapshots), then 🚀 Submit queues them all (serial on one GPU). Your ticks are remembered next time. Prompt / reference media / RefMods all use what is on screen now; aspect ratio / resolution / duration / Seed are unified across all workflows to the current Output-spec values (the spec is independent of workflows and never reset by recipes), so outputs share length and clarity for a fair comparison. Each output's meta records its source workflow (flow). Afterwards ⚖ Compare in the output panel plays all results in sync. Multi-flow submissions skip the upscale relay.",
    "🚀 提交": "🚀 Submit",
    "內建配方": "Built-in recipe", "我的工作流": "My workflow",
    "⚖ 比較": "⚖ Compare",
    "同步播放/暫停所有批次成品,肉眼比較各工作流表現": "Play/pause all batch outputs together for a visual workflow comparison",
    "⚖ 比較成品": "⚖ Compare Outputs",
    "勾選後與其它影片同步比較": "Tick to compare this video in sync with others",
    "請先勾選至少 2 部影片再比較": "Tick at least 2 videos to compare first",
    "▶ 全部播放(從頭)": "▶ Play all (from start)", "⏸ 全部暫停": "⏸ Pause all",
    "🔇 全部靜音": "🔇 Mute all", "🔊 全部開聲": "🔊 Unmute all",
    "上方「▶ / ⏸」同時控制所有影片(預設靜音,避免多軌混音;可按「🔊 全部開聲」逐一对比後再切回),方便肉眼比較各工作流表現。列表為本次會話的全部成品(含單流生成)。":
      "The ▶ / ⏸ buttons above control every video at once (muted by default to avoid audio mixing; use 🔊 Unmute all to compare sound, then switch back). The list contains all outputs of this session (including single-flow runs).",
    "尚無成品 — 先用「🌊 多流生成」或「生成」提交任務": "No outputs yet — submit jobs with 🌊 Multi-flow Generate or Generate first",
    "工作流": "Workflow",
    "✅ 完成": "✅ Done", "❌ 失敗": "❌ Failed",
    "提交中…": "Submitting…", "沒有成功提交的任務": "No tasks were submitted successfully",
    "請至少勾選一個工作流": "Tick at least one workflow",
    "已儲存到自訂提示詞": "Saved to custom prompts",
    "自訂提示詞": "Custom Prompts",
    "常用提示詞模板的完整管理(新增 / 編輯 / 刪除);與「庫管理 › 提示詞庫(已儲存)」及「⚗ 測試台 › 📋 自訂提示詞」快速填入為同一份資料。":
      "Full management (add / edit / delete) of your prompt templates — the same data used by Library Manager › Prompt Library (Saved) and the bench's 📋 Custom Prompts quick-fill.",
    "標籤(可空)": "Label (optional)",
    "例:六段式-踢足球": "e.g. six-section-football",
    "提示詞內容": "Prompt text",
    "貼上完整提示詞…": "Paste a full prompt…",
    "＋ 新增": "+ Add", "💾 儲存修改": "💾 Save changes",
    "取消編輯": "Cancel editing", "編輯中…": "Editing…",
    "尚無自訂提示詞": "No custom prompts yet",
    "✏️ 編輯": "✏️ Edit",
    "已更新自訂提示詞": "Custom prompt updated", "已新增自訂提示詞": "Custom prompt added",
    "自訂提示詞 = 常用提示詞模板,與「庫管理 › 提示詞庫(已儲存)」及「⚗ 測試台 › 📋 自訂提示詞」快速填入同一份資料;左下表單新增,列表可編輯/刪除。":
      "Custom prompts are your reusable prompt templates — the same data used by Library Manager › Prompt Library (Saved) and the bench's 📋 Custom Prompts quick-fill. Use the form below to add; the list supports edit / delete.",
    "成品": "Results",
    "提交任務後,這裡會顯示進度與成品。": "Submit a task and its progress and result appear here.",
    "本次會話成品": "This session's results",
    "尚無": "None yet",
    "📂 開資料夾": "📂 Open folder", "→ 作品庫": "→ Library",
    "任務已入列,等待執行…(單 GPU 串行)": "Task queued, waiting… (single-GPU serial)",
    "✅ 完成 — 輸出在右側成品欄與「作品庫」": "✅ Done — output in the results panel on the right and in the Library",
    "✅ 完成 — 真實 seed 已存入作品 meta(「ℹ️ 詳細」可完整重現)":
      "✅ Done — the real seed is stored in the work's meta (fully reproducible via ℹ️ Details)",
    "任務已取消": "Task cancelled",
    "任務失敗:": "Task failed: ",
    "提示詞": "Prompt", "用時": "Elapsed",
    "系統監控": "System monitor", "顯存": "VRAM", "內存": "RAM", "引擎版本": "Engine version", "WEBUI 版本": "WEBUI version",
    "原始": "Original",
    "原始提示詞": "Original prompt", "優化提示詞(LLM)": "Optimized prompt (LLM)",
    "EN 英文": "EN", "中文": "Chinese",
    "(中文譯本 — 為「EN 英文」分頁優化結果的翻譯,由 LLM 一併生成,僅供對照;提交以英文為準)":
      "(Chinese translation — translates the optimized English text from the EN tab, generated by the LLM for reference only; submission uses the English version)",
    "按「✨ 優化提示詞」由 LLM 生成(英文),可再手動編輯;提交時自動採用此英文版(為空則回退原始提示詞)":
      "Generated in English by the LLM via ✨ Optimize prompt; edit freely. Submitting automatically uses this English version (falls back to the original prompt when empty)",
    "✨ 優化提示詞": "✨ Optimize prompt",
    "提交時自動採用右欄「優化提示詞」的英文版本,右欄為空才使用左欄原始提示詞;中文欄是「優化後英文」的譯本(非原始提示詞的翻譯),僅供對照,以英文優化結果提交時譯本會一併存入作品 meta(「ℹ️ 詳細」可見)。FL2VA=詳細補全,REF2VA=MiniMax 六段式重寫(自動附帶已掛參考媒體與 RefMod 脈絡);模板可在「⚙ 系統設置 › ✍ 提示詞優化」修改。":
      "Submitting automatically uses the English version in the right \"Optimized prompt\" pane; the left pane's original prompt is used only when it is empty. The Chinese pane is a translation of the OPTIMIZED English text (not of the original prompt), for reference only; when an optimized English prompt is submitted, the translation is stored in the work's meta too (visible in ℹ️ Details). FL2VA = detail enrichment; REF2VA = MiniMax six-section rewrite (attached reference media and RefMods are included automatically). Templates are editable under Settings › ✍ Prompt Optimization.",
    "提交時自動採用「EN 英文」分頁的優化版本,為空才使用「原始」分頁;「中文」分頁是「優化後英文」的譯本(非原始提示詞的翻譯),僅供對照,以英文優化結果提交時譯本會一併存入作品 meta(「ℹ️ 詳細」可見)。FL2VA=詳細補全,REF2VA=MiniMax 六段式重寫(自動附帶已掛參考媒體與 RefMod 脈絡);模板可在「⚙ 系統設置 › ✍ 提示詞優化」修改。蒸餾流 CFG=1.0,不支援負向提示詞;REF2VA 模式可在「參考媒體」卡掛參考圖/影片;首尾幀請用「生成」頁。":
      "Submitting automatically uses the optimized version in the EN tab; the Original tab is used only when it is empty. The Chinese tab is a translation of the OPTIMIZED English text (not of the original prompt), for reference only; when an optimized English prompt is submitted, the translation is stored in the work's meta too (visible in ℹ️ Details). FL2VA = detail enrichment; REF2VA = MiniMax six-section rewrite (attached reference media and RefMods are included automatically). Templates are editable under Settings › ✍ Prompt Optimization. The distilled flow runs CFG=1.0 (no negative prompt); in REF2VA mode attach reference images/videos in the Reference Media card; for first/last frames use the Generate tab.",
    "LLM 優化中…(含參考媒體/RefMod 脈絡)": "Optimizing with LLM… (reference media / RefMod context included)",
    "提示:REF2VA 六段式建議先掛參考媒體或 RefMod,否則無參考可定義標籤": "Note: for the REF2VA six-section rewrite, attach reference media or RefMods first — otherwise there are no references to define labels for",
    "後端模板與當前模式不一致,請 Ctrl+F5 強制刷新並重啟後端": "Backend template does not match the current mode — hard-refresh (Ctrl+F5) and restart the backend",
    "優化失敗:": "Optimize failed: ",
    "✅ 優化完成(EN + 中文譯本)": "✅ Optimized (EN + Chinese translation)",
    "✅ 優化完成(模板未含 ===ZH=== 譯本,僅英文)": "✅ Optimized (template has no ===ZH=== translation section — English only)",
    "|| 分段數:自動 = 分窗「自訂」時按窗數,否則 1 段;手動選 N ≥ 2 會自動反推窗幀並把分窗設為自訂(N 窗對齊);每段都是自足的完整結構": "|| Beat count: Auto = one per window when windowing is Custom, otherwise 1; choosing N ≥ 2 manually reverse-derives window-frames and sets windowing to Custom (N windows aligned); each beat is a self-contained full structure",
    "1(不分)": "1 (off)",
    "提示詞(EN · 提交)": "Prompt (EN · submitted)", "提示詞(中文)": "Prompt (Chinese)",
    "✍ 提示詞優化": "✍ Prompt Optimization",
    "提示詞優化模板(提交給 LLM 的提示詞)": "Prompt Optimization Templates (sent to the LLM)",
    "「⚗ 測試台 › ✨ 優化提示詞」依當前模式使用下方模板;「🎭 視頻換人 › ✨ 優化換人詞」依面板選的引擎自動使用「換人 REF2VA」或「Viggle 換人」模板;「🧬 視頻換人(VIGGLE) › ✨ 優化提示詞」使用「RefMod 換人」模板;「🎞 視頻換人(REF2VA) › ✨ 優化提示詞」依有無原影片自動使用「換人 REF2VA」(有原片)或「REF2VA」(純文字生視頻)模板,RefMod 外貌描述由面板拼進意圖文字。可用佔位符:{{prompt}}(原始提示詞)、{{seconds}}(目標秒數)、{{refs}}(參考媒體清單,自動生成 <Picture N> 標籤)、{{refmods}}(已掛 RefMod 與強度;RefMod 換人模板中為「名稱: 外貌描述」清單)。若要生成中文譯本(測試台 EN/中文 切換),模板需要求輸出 ===ZH=== 分隔行,其後為「優化後英文結果」的中文譯本(是英文輸出的翻譯,不是原始提示詞的翻譯);提交以英文為準。修改後按「儲存」,可隨時「恢復默認」。":
      "The bench's ✨ Optimize prompt uses the template matching the current mode; the swap panel's ✨ Optimize swap prompt automatically uses the Swap REF2VA or Viggle swap template depending on the engine selected; the 🧬 Video Swap (VIGGLE) panel's ✨ Optimize prompt uses the RefMod swap template; the 🎞 Video Swap (REF2VA) panel's ✨ Optimize prompt automatically uses the Swap REF2VA template (with a source video) or the REF2VA template (text-to-video), with RefMod appearances appended to the intent by the panel. Placeholders: {{prompt}} (original prompt), {{seconds}} (target duration), {{refs}} (reference media list with auto <Picture N> labels), {{refmods}} (attached RefMods and strengths; a “name: appearance” list in the RefMod swap template). To produce the Chinese translation (EN/Chinese tabs in the bench), the template must instruct the model to emit a ===ZH=== delimiter line followed by a Chinese translation of the OPTIMIZED English output (a translation of the English result, not of the original prompt); submission uses English. Save to apply; Restore defaults anytime.",
    "FL2VA 模板(詳細補全)": "FL2VA template (detail enrichment)",
    "REF2VA 模板(MiniMax 六段式重寫 — 測試台 ref2va 模式與 🎞 視頻換人(REF2VA)面板「純文字生視頻」使用)":
      "REF2VA template (MiniMax six-section rewrite — used by the bench's ref2va mode and the 🎞 Video Swap (REF2VA) panel's text-to-video mode)",
    "換人 REF2VA 模板(六段式換人 — 視頻換人面板「✨ 優化換人詞」與 🎞 視頻換人(REF2VA)面板選了原影片時使用":
      "Swap REF2VA template (six-section character swap — used by the swap panel's “✨ Optimize swap prompt” and the 🎞 Video Swap (REF2VA) panel when a source video is chosen)",
    "Viggle 換人模板(精簡編輯指令 — 視頻換人面板選 Viggle 變體時「✨ 優化換人詞」使用)":
      "Viggle swap template (concise edit instruction — used by the swap panel's “✨ Optimize swap prompt” when a Viggle variant is selected)",
    "vid2vid-remake 官方配方是一條精簡英文編輯指令,不需要六段式。支持多人:每個替換對象各寫一句 Replace,以位置+外貌唯一辨識並映射到對應 <Picture N>;參考編號必須與注入的參考清單一致,嚴禁自創。":
      "The official vid2vid-remake recipe is one concise English edit instruction — no six-section format needed. Multi-person supported: one Replace sentence per target, each uniquely identified by position + appearance and mapped to its <Picture N>; reference numbers must match the injected reference list — never invent them.",
    "後端尚未更新 — 請到「服務控制 › 🔄 重啟 WEBUI」重啟後重新打開本頁,即可載入 Viggle 換人默認模板":
      "Backend not updated yet — restart via “Service control › 🔄 Restart WEBUI”, then reopen this page to load the Viggle swap default template",
    "後端尚未更新 — 請到「服務控制 › 🔄 重啟 WEBUI」重啟後重新打開本頁,即可載入換人 REF2VA 默認模板":
      "Backend not updated yet — restart via “Service control › 🔄 Restart WEBUI”, then reopen this page to load the Swap REF2VA default template",
    "主體句語法 is the <身份短語> in <Picture 1> 與 identity 保留詞為 GPU 實測修正版:破句 is the character <描述> from <Picture 1> 會讓模型只改衣服不换臉;只掛 RefMod 時全篇不得出現 <Picture 1>。":
      "The subject-line grammar “is the <identity phrase> in <Picture 1>” and the identity retention clause are the GPU-verified fix: the broken sentence “is the character <description> from <Picture 1>” makes the model change only the clothes, not the face; with a RefMod only, <Picture 1> must not appear anywhere.",
    "💾 儲存模板": "💾 Save templates", "↺ 恢復默認": "↺ Restore defaults",
    "✅ 已儲存": "✅ Saved",
    "已儲存提示詞優化模板": "Prompt optimization templates saved",
    "已恢復默認模板": "Default templates restored",
    "步數(0=自動)": "Steps (0=auto)", "auto(引擎判定)": "auto (engine decides)", "VRAM Budget": "VRAM Budget",
    "輸出規格": "Output",
    "模型(可調 — 預設 = 當前模式配方)": "Models (adjustable — defaults = current mode recipe)",
    "採樣參數(可調 — 預設即蒸餾鎖定配方)": "Sampling (adjustable — defaults are the locked distilled recipe)",
    "解析度": "Resolution", "時長(秒)": "Duration (s)",
    "底座 checkpoint": "Base checkpoint",
    "採樣器": "Sampler", "步數": "Steps",
    "Shift(可空)": "Shift (optional)", "Knots(可空)": "Knots (optional)",
    "例:6/3(留空=引擎預設)": "e.g. 6/3 (empty = engine default)", "留空=免曲線(引擎自算)": "empty = curve-free (engine-computed)",
    "一鍵恢復預設": "Reset to defaults", "(系統預設 — 依模式)": "(system default — by mode)",
    "(不掛 LoRA)": "(no LoRA)", "auto(依 LoRA 推斷)": "auto (infer from LoRA)",
    "已恢復當前配方預設": "Current recipe defaults restored",
    "已恢復全部預設(提示詞與參考檔保留)": "All defaults restored (prompt and uploaded references kept)",
    "生成(含音效/語音)": "Generate (SFX/voice)", "無": "None", "-1 = 隨機": "-1 = random", "Seed(-1=隨機)": "Seed(-1=random)",
    "0.4MP(省 VRAM)": "0.4MP (low VRAM)", "0.98MP(≈1312×736)": "0.98MP (≈1312×736)",
    "命令預覽": "Preview command", "(命令預覽 — 參數變動自動更新)": "(Command preview — updates automatically as you change parameters)", "(參數變動自動更新)": "(Updates automatically as you change parameters)", "取消任務": "Cancel task",
    "描述你想要的畫面、動作與聲音…(Ref2VA 8 步蒸餾流,提示詞直接決定一切)":
      "Describe the scene, motion and sound you want… (Ref2VA 8-step distilled flow — the prompt decides everything)",
    "蒸餾流 CFG=1.0,不支援負向提示詞;REF2VA 模式可在上方「參考媒體」卡掛參考圖/影片;首尾幀請用「生成」頁。":
      "The distilled flow runs CFG=1.0 (no negative prompt); in REF2VA mode attach reference images/videos in the Reference Media card above; for first/last frames use the Generate tab.",
    "預設 = 頂部切換的模式配方(可一鍵恢復)。要掛 RefMod 或分鏡,請用「生成」頁。":
      "Defaults = the mode selected on top (one-click reset). For RefMods or storyboards use the Generate tab.",
    "模型進階(量化 / DWD — 預設全部 auto,不碰即原配方)": "Model advanced (quant / DWD — all default to auto; untouched = original recipe)",
    "LoRA(可疊加 — 第一條=主 LoRA,其後為副)": "LoRA (stackable — first row = main LoRA, later rows = secondary)",
    "DWD 介面卡": "DWD adapter",
    "蒸餾 LoRA 訓練時就綁定這條軌跡:改任一項都會脫離訓練分佈(與「生成」頁對應工作流卡同配方)。":
      "The distilled LoRA was trained on exactly this trajectory — changing any item leaves the training distribution (same recipe as the matching workflow card on the Generate tab).",
    "(按「命令預覽」查看完整指令)": "(press Preview command to see the full CLI)",
    " 已入列(單 GPU 串行,前面有任務會先等待)…": " queued (single-GPU serial; waits for earlier tasks)…",
    "✅ 完成 — 輸出在「作品庫」": "✅ Done — output is in the Library",
    "任務結束:": "Task ended: ", "已請求取消…": "Cancellation requested…",
    "請輸入提示詞": "Please enter a prompt",
    "測試台:生成完成": "Test Bench: generation done", "測試台任務失敗,見日誌": "Test Bench task failed — see log",
    "⚠ 檢查:": "⚠ Checks:",
    /* 個人倉庫(RefMod + 自訂工作流) */
    "🎒 個人倉庫": "🎒 My Repo",
    "🗂 自訂工作流": "🗂 Custom Workflows",
    "➕ 編譯新 RefMod": "➕ Compile a new RefMod",
    "➕ 從測試台新增": "➕ Add from Test Bench",
    "RefMod 用於 REF2VA 多參考生成(角色一致性):按右上「➕ 編譯新 RefMod」打開編譯器(GPU 任務),縮圖取自編譯時的第一張參考圖;可在「生成」頁多參考模式或「測試台」REF2VA 使用。":
      "RefMods power REF2VA multi-reference generation (character consistency): press \"➕ Compile a new RefMod\" (top-right) to open the compiler (GPU task); the thumbnail is the first reference image used at compile time. Use it on the Generate tab (multi-reference) or the Test Bench (REF2VA).",
    "自訂工作流 = 「測試台」儲存的參數快照(家族/模式/LoRA/取樣/進階參數/提示詞三欄/參考媒體/RefMod 含 👔👄 開關與順序;不含輸出規格與 Seed,它們獨立自動記憶);導入時疊加覆蓋測試台當前參數。":
      "Custom workflows = parameter snapshots saved from the Test Bench (family/mode/LoRA/sampling/advanced params/the three prompt fields/reference media/RefMods incl. 👔👄 switches and order; output spec and Seed excluded — they are remembered independently); importing overlays them onto the current Test Bench parameters.",
    "尚無 RefMod — 按右上「➕ 編譯新 RefMod」打開編譯器": "No RefMods yet — press \"➕ Compile a new RefMod\" (top-right) to open the compiler",
    "尚無自訂工作流 — 到「測試台」按「💾 儲存為工作流」": "No custom workflows yet — press \"💾 Save as Workflow\" on the Test Bench",
    "🎞 媒體": "🎞 Media", "媒體": "Media", "資料夾": "Folders", "媒體檔案": "Media files",
    "點擊回到根目錄": "Click to go to root", "過濾檔名…": "Filter file names…",
    "全部類型": "All types", "🖼 圖片": "🖼 Images", "🎬 影片": "🎬 Videos", "🎵 音訊": "🎵 Audio", "📄 其他": "📄 Other",
    "時間 新→舊": "Time new→old", "時間 舊→新": "Time old→new", "名稱 A→Z": "Name A→Z", "大小 大→小": "Size large→small",
    "網格顯示": "Grid view", "清單顯示": "List view", "⬆ 上傳": "⬆ Upload",
    "📂 移動到…": "📂 Move to…", "🧬 複製到…": "🧬 Copy to…", "☑ 全選": "☑ Select all", "➕ 新建資料夾": "➕ New folder",
    "在此新建子資料夾": "New subfolder here", "重新命名": "Rename", "刪除資料夾": "Delete folder", "下載": "Download",
    "媒體庫 = 每用戶檔案管理庫:左欄資料夾(新建/改名/刪除),右欄檔案(拖拉上傳、多選移動/複製/刪除、過濾/排序/網格清單);雙擊可預覽。":
      "Media library = a per-user file manager: folders on the left (create / rename / delete), files on the right (drag-and-drop upload, multi-select move / copy / delete, filter / sort / grid-list); double-click to preview.",
    "尚無檔案 — 把檔案拖曳到此處,或按右上「⬆ 上傳」": "No files yet — drag files here or press \"⬆ Upload\" (top-right)",
    "無符合項目 — 調整過濾/搜尋條件": "No matches — adjust the filter/search",
    "媒體載入失敗:": "Media load failed: ", "已建立資料夾": "Folder created", "建立失敗:": "Create failed: ",
    "改名失敗:": "Rename failed: ", "刪除失敗:": "Delete failed: ",
    "新資料夾名稱:": "New folder name:", "資料夾新名稱:": "New folder name:", "檔案新名稱(含副檔名):": "New file name (with extension):",
    "上傳中…": "Uploading…", "⬆ 已上傳 ": "⬆ Uploaded ", "上傳失敗:": "Upload failed: ",
    "已選 ": "Selected ", "無法預覽此類型 —": "No preview for this type —",
    "項?此操作不可復原。": " item(s)? This cannot be undone.",
    "→ 到生成頁使用": "→ Use on Generate",
    "📥 導入測試台(疊加)": "📥 Import to Test Bench (overlay)",
    "✏️ 改名": "✏️ Rename",
    "💾 儲存為工作流": "💾 Save as Workflow",
    "拖曳調整欄寬": "Drag to resize column width",
    "💾 保存工作流": "💾 Save to Workflow",
    "將當前參數快照覆蓋保存到已選中的自訂工作流": "Overwrite the currently selected custom workflow with a snapshot of the current parameters",
    "目前未選中自訂工作流": "No custom workflow is currently selected",
    "💾 已覆蓋保存到工作流": "💾 Overwritten into workflow",
    "工作流名稱(存入「🎒 個人倉庫」):": "Workflow name (saved to \"🎒 My Repo\"):",
    "💾 已儲存到個人倉庫並選中(F5 後仍會還原)": "💾 Saved to My Repo and selected (restored after F5)",
    "請先選擇一個自訂工作流": "Select a custom workflow first",
    "工作流不存在,請按 ↻ 更新": "Workflow not found — press ↻ Refresh",
    "🎒 我的工作流": "🎒 My workflows",
    "⚙ 打開 RefMod 編譯器": "⚙ Open RefMod Compiler",
    "↻ 刷新清單": "↻ Refresh list",
    "在「測試台」調好參數 → 按「💾 儲存為工作流」": "Tune parameters on the Test Bench → press \"💾 Save as Workflow\"",
    "生成頁未找到該 RefMod": "That RefMod was not found on the Generate tab",
    "已改名": "Renamed", "已刪除": "Deleted",
    "導入失敗:": "Import failed: ", "刪除失敗:": "Delete failed: ",
    /* RefMod 編譯器彈窗 */
    "編譯可複用 RefMod 潛空間模組": "Compile a Reusable RefMod (Latent-Space Module)",
    "關閉 ✕": "Close ✕",
    "將圖片 / 影片 / 音訊預編碼一次存入 ": "Pre-encode images / videos / audio once into ",
    ",換人與換鏡跨工程秒掛、免重複編碼(編譯為 GPU 任務)": ", so characters and shots attach instantly across projects without re-encoding (compiling is a GPU task)",
    "模組名稱(英文/數字/底線)": "Module name (letters/digits/underscore)",
    "例如 hero_role_v1": "e.g. hero_role_v1",
    "概念類型 (--concept)": "Concept type (--concept)",
    "identity(角色身份)": "identity (character)", "background(場地/背景)": "background (location)", "style(畫風)": "style (art style)", "motion(動作)": "motion (movement)", "audio(音色)": "audio (voice timbre)", "general(綜合)": "general (mixed)",
    "🏞 場景參考 — 鎖定場景佈局與光線,無服裝/聲線開關": "🏞 Scene reference — locks scene layout and lighting; no outfit/voice switches",
    "概念為非角色身份 — 無服裝/聲線開關(在庫裡把概念改為 identity 可啟用)": "Concept is not a character identity — no outfit/voice switches (set the concept to identity in the library to enable them)",
    "保留程度 (--retention)": "Retention (--retention)",
    "(引擎默認)": "(engine default)",
    "fully_preserved(100% 鎖死)": "fully_preserved (100% locked)",
    "partially_preserved(保留主要特徵)": "partially_preserved (keep main features)",
    "attribute_transfer(僅遷移屬性)": "attribute_transfer (transfer attributes only)",
    "weak_reference(弱參考)": "weak_reference (weak reference)",
    "完全保留": "Fully preserved", "部分保留": "Partially preserved", "屬性遷移": "Attribute transfer", "弱參考": "Weak reference",
    "鎖死五官/髮際/珠寶/服裝(強度 1.00)": "Locks face, hairline, jewelry and wardrobe (strength 1.00)",
    "柔化細紋理,光線/角度/表情更自由(0.70)": "Softens fine texture; freer lighting, angle and expression (0.70)",
    "只取色板/服裝線索/氛圍,不鎖臉(0.40)": "Borrows palette, costume cues and mood without a face lock (0.40)",
    "僅色調與構圖暗示(0.15)": "Chromatic and compositional hint only (0.15)",
    "自動(不指定)": "Auto (unspecified)", "由提示詞優化器依描述自行判定": "Left to the prompt optimizer's judgment",
    "點擊播放": "Click to play",
    "左移(順序=<Picture/Video/Audio N> 編號)": "Move left (order = <Picture/Video/Audio N> tags)",
    "右移(順序=<Picture/Video/Audio N> 編號)": "Move right (order = <Picture/Video/Audio N> tags)",
    "左移(順序=<Subject N> 編號)": "Move left (order = <Subject N> numbering)",
    "右移(順序=<Subject N> 編號)": "Move right (order = <Subject N> numbering)",
    "未選擇 — 按「🧬 選擇 RefMod…」開啟彈窗;選好後可直接在卡片上調強度/COPIES,用 ◀▶ 或拖曳卡片可排序(順序=六段式 <Subject N> 編號)":
      "None selected — click \"🧬 Select RefMod…\" to open the picker; once selected you can adjust strength/COPIES right on the card, and use ◀▶ or drag to reorder (order = six-section <Subject N> numbering)",
    "參考解析度(:size,單位 MP):引擎把此參考重採樣到該百萬像素再編碼。0/留空=自動(原檔解析度);0.23=只借動作/鏡頭(官方指南用法);0.92=完整外貌+服裝;值越低參考細節越少、生成越快)":
      "Reference resolution (:size, in MP): the engine resamples this reference to that megapixel value before encoding. 0/empty = auto (source resolution); 0.23 borrows motion/camera only (the official guide-video recipe); 0.92 keeps full appearance + clothing; lower = less reference detail and faster generation",
    "fully_preserved 完全保留": "fully_preserved", "partially_preserved 部分保留": "partially_preserved", "attribute_transfer 屬性遷移": "attribute_transfer", "weak_reference 弱參考": "weak_reference",
    "完全沿用": "Fully copied", "部分沿用": "Partially copied", "音色借鑑": "Voice style reference",
    "音色/語調與參考完全一致(官方 fully_copy)": "Voice and delivery identical to the reference (official fully_copy)",
    "音色高度相似,允許細微差異(官方 partially_copy)": "Highly similar voice, minor differences allowed (official partially_copy)",
    "只借語調/節奏/風格,不要求音色相似(官方 reference)": "Borrows delivery, pacing and style only; voice similarity not required (official reference)",
    "音色弱暗示(官方 weak_reference)": "Faint voice hint only (official weak_reference)",
    "音色/語調細節完整鎖定(強度 1.00)": "Locks voice and delivery detail completely (strength 1.00)",
    "音色保持,細微語調更自由(0.70)": "Voice kept; freer subtle delivery (0.70)",
    "只取音色輪廓與風格,不鎖細節(0.40)": "Takes voice outline and style only, no detail lock (0.40)",
    "僅音色氛圍暗示(0.15)": "Voice atmosphere hint only (0.15)",
    "儲存精度 (--dtype)": "Storage dtype (--dtype)",
    "f32(最高精度)": "f32 (highest precision)", "bf16(緊湊推薦)": "bf16 (compact, recommended)",
    "來源參考素材": "Source reference media",
    "(支援多選圖片 / 視頻 / 音訊,可拖曳排序)": "(multi-select images / videos / audio; drag to reorder)",
    "+ 選擇素材": "+ Choose media",
    "描述備註 (--description,可選)": "Description note (--description, optional)",
    "可選:記錄角色/服裝特徵": "optional: record character/costume traits",
    "進階(標籤 / 取樣上限 / 遮罩 — 留空 = 引擎默認)": "Advanced (label / sampling caps / mask — blank = engine default)",
    "size(WxH 或 Xmp)": "size (WxH or Xmp)",
    "儲存至 ": "Saved to ",
    "開始編譯 RefMod": "Compile RefMod",
    "尚無 RefMod": "No RefMods",
    /* 音訊軌模式(生成頁/測試台) */
    "音訊軌模式": "Audio Track Mode",
    "AI 生成 32kHz 立體聲": "AI-generated 32kHz stereo",
    "繼承參考影片原聲": "Inherit reference video audio",
    "上傳外部音軌驅動": "External audio track (drive)",
    "靜音輸出": "Silent output",
    "🎵 選擇音軌檔": "🎵 Choose audio file", "🎵 音軌檔": "🎵 Audio file",
    "未選擇 — 未選檔時按「AI 生成」送出": "none selected — sent as AI generation until a file is chosen",
    "未選擇": "none selected",
    /* 測試台超分(接力) */
    /* 測試台:潛空間二采 SelfLift(--latent-upscaler) */
    "二采與超分(可選)": "2nd pass & super-resolution (optional)",
    "潛空間二采 SelfLift": "Latent 2nd-pass (SelfLift)",
    "解碼前在 latent 層放大(默認×2)並做第二遍採樣,讓模型「長出」新細節(紋理/髮絲/布料),3D-Conv 對整個 latent 體積操作、動態連貫。需引擎 v0.5.20+;與故事板連拍互斥。實測建議(同種子 A/B):refine=同模型精修(默認:畫質最佳、零身份漂移,~9 分);upscale_only=純直放不重採樣(最快 ~3 分、零漂移、畫質略遜);split=換模型兩段去噪(σ0.5:會飄臉,不建議)。":
      "Before decoding, upscales the video in latent space (default ×2) and runs a second pass so the model grows new detail (texture, hair, fabric); the 3D-Conv model works on the whole latent volume, keeping motion coherent. Requires engine v0.5.20+; mutually exclusive with storyboard shots. Measured recommendation (same-seed A/B): refine = same-model polish (default: best quality, zero identity drift, ~9 min); upscale_only = pure upscale, no resampling (fastest ~3 min, zero drift, slightly lower quality); split = two-stage denoise with the upscaler model (σ0.5: the face drifts — not recommended).",
    "二采模型": "Latent upscaler model",
    "3D-Conv v1=官方原版(自然通用);LMS v0.1=銳度增強微調版;二選一": "3D-Conv v1 = official (natural, general-purpose); LMS v0.1 = sharpened fine-tune; pick one",
    "實測排名(同種子、同 prompt、GPU 空閒):refine(默認)=畫質冠軍,織紋/皮膚真再生最清晰、零身份漂移,564s;upscale_only=速度冠軍,184s、零漂移、邊緣同為頂尖但真再生略遜;split σ0.5=會飄臉(MAE21)不建議。":
      "Measured ranking (same seed, same prompt, idle GPU): refine (default) = quality champion — sharpest true regeneration of fabric/skin, zero identity drift, 564s; upscale_only = speed champion — 184s, zero drift, edge sharpness equally top-tier but slightly less true regeneration; split σ0.5 = the face drifts (MAE 21) — not recommended.",
    "refine(同模型精修 · 默認)": "refine (same-model polish · default)",
    "upscale_only(純放大 · 最快)": "upscale_only (pure upscale · fastest)",
    "split(換模型二采)": "split (2nd-pass model)",
    "實測建議留空 = 自動拆分(25步→17+8)。": "Measured recommendation: leave blank = auto-split (25 steps → 17+8).",
    "實測建議 0.5(僅 split 生效)。留空=引擎默認≈0.05 會美肌化;0.3 不足;0.7 無額外收益。": "Measured recommendation: 0.5 (only applies to split). Blank = engine default ≈0.05 → skin gets airbrushed; 0.3 is not enough; 0.7 adds nothing.",
    "實測建議 0.45(默認):畫質最佳且零身份漂移。調高更激進但可能偏離原圖,調低接近純放大。": "Measured recommendation: 0.45 (default) — best quality with zero identity drift. Higher is more aggressive but may deviate from the first pass; lower approaches a pure upscale.",
    "實測建議 2×;3×/4× 逼近 4K,VRAM/時間成本急升。": "Measured recommendation: 2×; 3×/4× approach 4K — VRAM and time costs jump sharply.",
    "↺ 還原默認": "↺ Restore defaults",
    "把二采所有欄位還原為實測默認值": "Restore all 2nd-pass fields to the measured defaults",
    "已還原二采默認(refine · denoise 0.45 · ×2)": "Restored 2nd-pass defaults (refine · denoise 0.45 · ×2)",
    "一段步數 S1": "Stage-1 steps S1", "二段步數 S2": "Stage-2 steps S2",
    "分界噪訊 σ": "Split noise σ", "精修強度 denoise": "Refine strength (denoise)",
    "留空 = 自動拆分": "blank = auto-split",
    "目標解析度 WxH": "Target resolution WxH",
    "如 1920x1088(寬高須為 32 倍數)": "e.g. 1920x1088 (both dimensions multiples of 32)",
    "2×(默認)": "2× (default)", "指定目標解析度…": "Custom target resolution…",
    "3D-Conv v1(默認)": "3D-Conv v1 (default)",
    "啟用生成後置出超分(完成後自動 Hard Reload,零疊加顯存)": "Enable post-generation super-resolution (auto Hard Reload after finish — zero overlapping VRAM)",
    "超分引擎": "Upscaler engine",
    "RelayVSR ×2(~3s)": "RelayVSR ×2 (~3s)", "RelayVSR ×4": "RelayVSR ×4",
    "放大倍率": "Scale factor", "權重精度": "Weight precision",
    "自動(ConvRot)": "Auto (ConvRot)",
    "關鍵影格間隔(影格)": "Keyframe interval (frames)",
    "留空 = 引擎默認": "blank = engine default",
    "未啟用 — 生成完成即結束,不跑超分。": "Disabled — generation ends without super-resolution.",
    "超分接力:提交中…": "Super-resolution chain: submitting…",
    "已發起超分接力任務": "Chained super-resolution task started",
    "找不到生成輸出檔,已跳過超分": "Generated output file not found — super-resolution skipped",
    "測試台超分": "Test Bench Super-Resolution",
    /* 系統設置 › 更新(系統/引擎) */
    "🔄 更新": "🔄 Updates",
    "系統更新(KIETELA WEBUI)": "System Updates (KIETELA WEBUI)",
    "檢查你的 KIETELA 倉庫最新 Release,當前面板版本 ": "Check your KIETELA repo's latest Release. Current panel version ",
    "。取得新版:依 Release 頁下載或 ": ". To update: download from the Release page or ",
    ",再經「🔄 重啟服務」重載。": ", then reload via \"🔄 Restart Service\".",
    "倉庫 URL": "Repository URL",
    "檢查更新": "Check for Updates",
    "走 api.github.com,不佔 GPU": "via api.github.com, no GPU",
    "引擎更新(tela)": "Engine Updates (tela)",
    "檢查 sfumato-ai/tela 最新 Release,本機引擎版本 ": "Check sfumato-ai/tela's latest Release. Local engine version ",
    "(以 ": "(read via ",
    " 讀取)。取得新版:到 Release 頁下載新引擎,於「系統模型」改 engine_path。": "). To update: download the new engine from the Release page and set engine_path under System & Models.",
    "新引擎常解鎖 --upscaler 等新功能": "newer engines often unlock --upscaler and other features",
    "檢查中…(GitHub API)": "Checking… (GitHub API)",
    "(未取到)": "(not detected)",
    "目前 ": "current ", " → 最新 ": " → latest ",
    "(預發布)": "(pre-release)",
    "⬆ 有新版本": "⬆ Update available", "✅ 已是最新": "✅ Up to date",
    "開啟 Release 頁 ↗": "Open Release page ↗", "開啟倉庫 ↗": "Open repository ↗",
    "Release 說明": "Release notes",
    "無法從 URL 解析 GitHub 倉庫(例:https://github.com/owner/repo)": "Cannot parse a GitHub repo from this URL (e.g. https://github.com/owner/repo)",
    "找不到 Releases/Tags(倉庫可能私有,或尚未發布版本)": "No Releases/Tags found (the repo may be private, or has no published version yet)",
    /* 引擎直接更新(下載安裝) */
    "⬇ 直接更新引擎(下載安裝)": "⬇ Update engine now (download & install)",
    "查詢最新版本…": "Querying latest version…", "校驗 SHA256…": "Verifying SHA256…", "解壓安裝中…": "Extracting…",
    "已有引擎更新進行中,請等待完成": "An engine update is already in progress — please wait",
    "佇列有任務執行中(引擎占用),請完成後再更新": "A task is running (engine busy) — please update after it finishes",
    "該 Release 沒有版本標籤": "This release has no version tag",
    "該 Release 沒有 Windows zip 資產(僅含 DLL/SO?)": "This release has no Windows zip asset (DLL/SO only?)",
    "SHA256 校驗不符(下載可能損壞),已中止": "SHA256 mismatch (download may be corrupted) — aborted",
    "解壓後找不到 bin/tela.exe,已中止(engine_path 未動)": "bin/tela.exe not found after extraction — aborted (engine_path unchanged)",
    "✅ 引擎已更新到 ": "✅ Engine updated to ",
    " — engine_path 已自動切換,新任務即刻生效(舊版保留在原目錄,可回滾)": " — engine_path switched automatically; new tasks use it immediately (the old version stays on disk for rollback)",
    "⚠ 引擎更新失敗:": "⚠ Engine update failed: ", "⚠ 檢查失敗:": "⚠ Check failed: ", "檢查失敗": "Check failed",
    /* settings tab (LLM 多設定檔) */
    "⚙ 系統設置": "⚙ System Settings",
    "🧠 LLM 設置": "🧠 LLM Settings",
    "LLM 設定檔(支援多個 + 默認)": "LLM profiles (multiple + default)",
    "默認設定檔提供給「AI 寫提示詞 / 潤飾 / 影像分析」。可接 LM Studio、Ollama、DeepSeek 或任何 OpenAI 兼容 API(要直接掛 GGUF 模型,用 LM Studio/Ollama 載入後指到這裡)。":
      "The default profile powers AI Write Prompt / Polish / Analyze. Works with LM Studio, Ollama, DeepSeek or any OpenAI-compatible API (to run GGUF models, load them in LM Studio/Ollama and point this there).",
    "尚無設定檔。未新增前,仍沿用「系統模型」頁的舊版單一 LLM 設定(llm_api_base)。":
      "No profiles yet — until you add one, the legacy single LLM settings (llm_api_base) on the System tab still apply.",
    "+ 新增 LLM": "+ Add LLM",
    "API Base URL": "API Base URL", "API Key": "API Key", "模型名稱": "Model name",
    "輸出上限 tokens": "Output token cap",
    "0 = 默認(單段8000 / 多段16000-24000)": "0 = default (single-beat 8000 / multi-beat 16000-24000)",
    "提示詞優化默認已提高到 8000/16000/24000;推理模型(deepseek-r1 類)思考會吃掉輸出額度,被截斷時把這裡調大(例 32768)。0 = 用默認值。":
      "Prompt-optimization defaults are now 8000/16000/24000. Reasoning models (deepseek-r1 class) spend output budget on thinking — raise this (e.g. 32768) if results get truncated. 0 = use defaults.",
    "例:本地 LM Studio": "e.g. Local LM Studio", "(本地服務通常不需要)": "(usually not needed locally)",
    "測試連接": "Test connection", "取得模型": "Fetch models",
    "儲存": "Save", "編輯": "Edit", "刪除": "Delete",
    "設為默認": "Set as default", "(未填模型)": "(model not set)",
    "請先填 API Base URL": "Fill in the API Base URL first", "測試中…": "Testing…",
    "測試中…(外部 API 可能需要十幾秒)": "Testing… (external APIs may take 10+ s)",
    "取得模型中…(外部 API 可能需要十幾秒)": "Fetching models… (external APIs may take 10+ s)",
    "此 API 沒有回傳模型清單 — 請手動填寫模型名稱": "This API returned no model list — type the model name manually",
    "取得的模型": "Fetched models", "— 請選擇 —": "— select —",
    "API Base URL 是必填": "API Base URL is required", "連線失敗": "connection failed",
    "儲存失敗:": "Save failed: ",
    "LLM 測試": "LLM Test", "送出": "Send", "🧪 LLM 測試": "🧪 LLM Test",
    "使用設定檔": "Profile", "(默認設定檔)": "(default profile)",
    "輸入測試訊息,驗證這個 LLM 能不能通、回覆品質如何…":
      "Type a test message to check this LLM works and how it replies…",
    "AI Reply": "AI Reply",
    "請輸入測試訊息": "Please enter a test message",
    "等待回覆…(外部 API 可能需要十幾秒)": "Waiting for reply… (external APIs may take 10+ s)",
    "回覆完成": "reply done", "(空回覆)": "(empty reply)",
    /* settings tab (服務控制) */
    "🔄 重啟服務": "🔄 Restart Service", "服務控制": "Service control",
    "🔄 重啟 WEBUI": "🔄 Restart WEBUI",
    "重啟只重啟 KIETELA 後端(WebUI 本進程,同一視窗與 port),tela 引擎與模型不受影響;佇列中/進行中的任務會被中斷。改了 kietela/*.py 後端代碼後用這裡重啟。":
      "Restarts only the KIETELA backend process (same window and port); the tela engine and models are untouched. Queued/running tasks are interrupted. Use this after editing kietela/*.py backend code.",
    "確定要重啟 WEBUI 後端嗎?": "Restart the WEBUI backend?",
    "重啟中,等待服務回來…": "Restarting, waiting for the service…",
    "✅ 已重啟,重新整理頁面…": "✅ Restarted — reloading page…",
    "逾時:服務未回來,請檢查終端視窗或手動啟動": "Timed out: the service did not come back — check the terminal window or start it manually",
    /* settings sub-panels (系統設置子面板) */
    "📜 系統日誌": "📜 System Log", "🖥 系統模型": "🖥 System & Models", "🖧 Serve": "🖧 Serve",
    "系統日誌(所有使用者操作 · 可搜尋/過濾/排序)": "System Log (all user activity · search / filter / sort)",
    "關鍵字": "Keyword",
    "搜尋動作/詳情/用戶/類別…(如 login、失敗、任務 id)": "Search action / detail / user / category… (e.g. login, failed, task id)",
    "類別": "Category", "全部類別": "All categories", "級別": "Level", "全部級別": "All levels",
    "用戶": "User", "全部用戶": "All users", "排序": "Sort", "最新在前": "Newest first", "最早在前": "Oldest first",
    "筆數": "Rows", "🔍 查詢": "🔍 Query", "↻ 刷新": "↻ Refresh", "🧹 清空日誌": "🧹 Clear log",
    "時間": "Time", "動作": "Action", "詳情": "Detail", "查無日誌": "No log entries",
    "確定要清空所有系統日誌嗎?此操作不可復原。": "Clear all system log entries? This cannot be undone.",
    "登入/帳號": "Login/Account", "任務": "Task", "設定": "Settings", "服務": "Service",
    "作品": "Works", "佇列": "Queue", "系統": "System",
    "登入成功": "signed in", "登出": "signed out",
    "更改密碼失敗(當前密碼錯誤)": "password change failed (wrong current password)",
    "登入密碼已更改": "login password changed",
    "請求重啟 WEBUI 後端": "WEBUI backend restart requested",
    "服務重啟中斷": "interrupted by service restart",
    /* queue split (未完成/已完成) */
    "⏳ 未完成": "⏳ Active", "✅ 已完成": "✅ Completed", "✅ 近期完成": "✅ Recently Done",
    "目前沒有排隊或執行中的任務。": "No queued or running tasks.",
    "尚無已完成任務(歷史跨重啟保留,可用「清除歷史」清空)。": "No completed tasks yet (history survives restarts; use Clear history to wipe).",
  };
  const EN_PATTERNS = [
    [/^🖼️ 圖片轉文字 — (.*)$/, "🖼️ Image to text — $1"],
    [/^優化失敗[:：](.*)$/, "Optimize failed: $1"],
    [/^預覽失敗[:：](.*)$/, "Preview failed: $1"],
    [/^生成失敗[:：](.*)$/, "Generation failed: $1"],
    [/^模板載入失敗[:：](.*)$/, "Template load failed: $1"],
    [/^恢復失敗[:：](.*)$/, "Restore failed: $1"],
    [/^成品載入失敗[:：](.*)$/, "Result load failed: $1"],
    [/^任務失敗[:：](.*)$/, "Task failed: $1"],
    [/^目前引擎不支援超分\(-i\/--upscaler 為 v0\.5\.19\+ 新功能\)：請到「系統設置 › 🔄 更新」執行「⬇ 直接更新引擎」後重試(.*)$/,
      "Current engine does not support upscaling (-i/--upscaler requires v0.5.19+): run \"⬇ Update engine now\" under Settings › 🔄 Update, then retry$1"],
    [/^無法取得最新 Release[:：](.*)$/, "Cannot fetch latest Release: $1"],
    [/^準備更新 (.+)$/, "Preparing update $1"],
    [/^下載 (.+)…$/, "Downloading $1…"],
    [/^下載 (\d+) \/ (\d+) MB$/, "Downloaded $1 / $2 MB"],
    [/^引擎更新完成 (.*)$/, "Engine update complete $1"],
    [/^開始更新引擎 (.*)$/, "Starting engine update $1"],
    [/^啟動失敗[:：](.*)$/, "Start failed: $1"],
    [/^無法連線 GitHub[:：](.*)$/, "Cannot reach GitHub: $1"],
    [/^GitHub API (\d+)\(倉庫不存在或私有\?\)$/, "GitHub API $1 (repo not found or private?)"],
    [/^(.*) · 來源:(Tags\(無 Release\)|Releases)$/, "$1 · source: $2"],
    [/^檢查失敗[:：](.*)$/, "Check failed: $1"],
    [/^已選擇 (.+) — 拖動進度條到要修的影格,直接塗遮罩$/, "Selected $1 — drag the seek bar to the frame to fix, then paint the mask"],
    [/^已提交任務 (.+) — 成片完成後自動顯示在右側$/, "Task $1 submitted — the result appears on the right when done"],
    [/^⏳ 生成中\(任務 (.+)\)…完成後自動顯示$/, "⏳ Generating (task $1)… shown here automatically when done"],
    [/^已上傳遮罩[:：](.*)$/, "Mask uploaded: $1"],
    [/^已選擇角色參考圖[:：](.*)$/, "Character reference set: $1"],/* 必須排在下方通用「已選擇:」之前(具體先於泛型) */
    [/^已加入臉部特寫[:：](.*)$/, "Face close-up added: $1"],
    [/^已選擇[:：](.*)$/, "Selected: $1"],
    [/^音軌上傳失敗[:：](.*)$/, "Audio track upload failed: $1"],
    [/^遮罩上傳失敗[:：](.*)$/, "Mask upload failed: $1"],
    [/^輸入:(.*)\(主任務完成後自動接力,輸出到 outputs\/upscale\/ 進作品庫\)$/, (m, mid) => "Input: " + mid.split("二采後 ").join("after 2nd pass ") + " (auto-chained after the main task; output to outputs/upscale/ → Library)"],
    [/^二采後:(\d+×\d+)\((split .*|refine denoise=.*|純直放)\)(.*)$/, (m, res, mode, rest) => {
      const mm = mode.indexOf("split") === 0 ? mode.split("(自動)").join("(auto)") : (mode === "純直放" ? "pure upscale" : mode);
      let s = "After 2nd pass: " + res + " (" + mm + ")";
      if (rest) s += rest.split(" → 像素超分×").join(" → pixel upscale ×").split(" ⚠ 超過 4K,接力超分可能爆顯存").join(" ⚠ above 4K — chained upscale may exceed VRAM");
      return s}],
    [/^(.*)\(自然通用 · 官方原版\)(.*)$/, (m, a, t) => a + " (natural · official)" + t.split("缺檔").join("file missing")],
    [/^(.*)\(銳度增強 · 社區微調\)(.*)$/, (m, a, t) => a + " (sharpened · community tune)" + t.split("缺檔").join("file missing")],
    [/^(.*)\(銳度增強\)(.*)$/, (m, a, t) => a + " (sharpened)" + t.split("缺檔").join("file missing")],
    [/^(.*) · 缺檔$/, "$1 · file missing"],
    [/^(.*) · 不支持$/, "$1 · unsupported"],
    [/^✅ 生成完成;超分任務 (.*) 已入列\(獨立執行,完成後進作品庫\)$/, "✅ Generation done; super-resolution task $1 queued (runs independently → Library)"],
    [/^超分提交失敗[:：](.*)$/, "Super-resolution submit failed: $1"],
    [/^超分接力失敗[:：](.*)$/, "Super-resolution chain failed: $1"],
    [/^已套用「(.+)」配方:模型\/採樣參數已重置為該模式預設\(輸出規格不受影響\)$/, "Applied \"$1\" recipe — model/sampling parameters reset to this mode's defaults (output spec untouched)"],
    [/^已切換到「(.+)」:模型\/採樣參數已重置為該配方預設\(輸出規格保留\)$/, "Switched to \"$1\" — model/sampling parameters reset to the recipe defaults (output spec kept)"],
    [/^(.+) \(配方\)$/, "$1 (recipe)"],
    [/^已疊加導入「(.+)」\(提示詞\/參考媒體\/RefMod 一起套用,F5 後仍會還原\)$/, "Imported \"$1\" over the current parameters (prompt/reference media/RefMods applied too; restored after F5)"],
    [/^LLM 優化中…\(含參考媒體\/RefMod 脈絡 · (\d+) 段 \|\|\)$/, "Optimizing with LLM… (reference media / RefMod context · $1 beats)"],
    [/^✅ 優化完成\(EN \+ 中文譯本\) — (\d+) 段 \|\|\(實際 (\d+) 段\)$/, "✅ Optimized (EN + Chinese translation) — $2 of $1 || beats"],
    [/^✅ 優化完成\(模板未含 ===ZH=== 譯本,僅英文\) — (\d+) 段 \|\|\(實際 (\d+) 段\)$/, "✅ Optimized (no ===ZH=== section — English only) — $2 of $1 || beats"],
    [/^已套用工作流「(.+)」\(F5 後仍會還原\)$/, "Applied workflow \"$1\" (restored after F5)"],
    [/^已勾選 RefMod「(.+)」— 請在多參考區確認$/, "RefMod \"$1\" selected — confirm it in the multi-reference area"],
    [/^載入詳情失敗[:：](.+)/, "Failed to load details: $1"],
    [/^✅ 連線成功,取得 (\d+) 個模型/, "✅ Connected — $1 model(s) found"],
    [/^已上傳 (\d+) 個$/, "Uploaded $1 file(s)"],
    [/^已上傳 (\d+) 個參考媒體/, "Uploaded $1 reference file(s)"],
    [/^已加入參考媒體[:：](.*)$/, "Added to reference media: $1"],
    [/^≈(\d+)幀/, "≈$1 frames"],
    [/^目前: (\d+:\d+ · .*)$/, "Current: $1"],
    [/^已入列 x(\d+)$/, "Queued x$1"],
    [/^已入列[:：](.+)$/, "Queued: $1"],
    [/^刪除 (.+) \?$/, "Delete $1?"],
    [/^✓ (\d+) 個鏡頭合法$/, "✓ $1 shots valid"],
    [/^✓ 已存 → (.+)$/, "✓ Saved → $1"],
    [/^下載任務已入列 x(\d+).*$/, "Download job(s) queued x$1 (non-GPU, runs in parallel)"],
    [/^\(等待 (\d+) · 執行 (\d+)(?: · 已暫停)?\)$/, (m, a, b, p) => `(waiting ${a} · running ${b}${m.includes("已暫停") ? " · paused" : ""})`],
    [/^\(未完成 (\d+) · 已完成 (\d+)(?: · 已暫停)?\)$/, (m, a, b) => `(active ${a} · completed ${b}${m.includes("已暫停") ? " · paused" : ""})`],
    [/^共 (\d+) 筆 · 顯示 (\d+) 筆$/, "total $1 · showing $2"],
    [/^已清空 (\d+) 筆日誌$/, "Cleared $1 log entries"],
    [/^清空系統日誌 (\d+) 筆$/, "cleared $1 log entries"],
    [/^清除已完成任務歷史 (\d+) 筆$/, "cleared $1 finished task history rows"],
    [/^批次刪除 (\d+) 個作品$/, "batch-deleted $1 work(s)"],
    [/^用時 /, "elapsed "],
    [/^第 (\d+) 位$/, "Position $1"],
    [/^已反推:窗幀 (\d+) \/ 重疊 (\d+)\((\d+) 窗,與分段對齊\)$/, "Reverse-derived: window-frames $1 / overlap $2 ($3 windows, aligned with beats)"],
    [/^該時長最多 (\d+) 窗,已按 (\d+) 窗設定\(窗幀 (\d+)\)$/, "This duration fits at most $2 windows — set to $2 windows (window-frames $3)"],
    [/^目前時長無法切 (\d+) 窗,請加長時長或減少段數$/, "Cannot split into $1 windows at this duration — lengthen the video or reduce beats"],
    [/^自動 = 依分窗\(自訂 (\d+)\)計算 (\d+) 段;要不分段請把分窗改回引擎默認,或分段選 1$/, "Auto = $2 beats derived from windowing (Custom $1); to disable beats, set windowing back to engine default or choose 1"],
    [/^自動 = 依分窗\(自訂 (\d+)\)計算 1 段\(不分\);要分段請加大時長或選 N$/, "Auto = 1 beat (off) from windowing (Custom $1); to split beats, increase the duration or choose N"],
    [/^LLM 思考過程耗盡輸出額度\(推理模型正文為空\),請減少 \|\| 分段數或改用非推理模型$/, "LLM spent its whole output budget on reasoning (empty answer) — reduce || beats or use a non-reasoning model"],
    [/^已清空\(已自動保存,含 RefMod (\d+) 項掛載\)$/, "Cleared (auto-saved, incl. $1 RefMod mount(s))"],
    [/^保存失敗,未清空[:：](.*)$/, "Save failed — nothing cleared: $1"],
    [/^「(.+)」提交失敗[:：](.*)$/, "\"$1\" failed to submit: $2"],
    [/^已提交 (\d+) 個任務\(單 GPU 串行,佇列頁可看進度\)$/, "Submitted $1 task(s) (serial on one GPU — see the Queue tab for progress)"],
    [/^🌊 多流生成:(\d+) 個任務已入列\(串行執行\)$/, "🌊 Multi-flow: $1 task(s) queued (serial execution)"],
    [/^🌊 多流生成結束:(\d+)\/(\d+) 完成 — 成品欄按「⚖ 比較」同步播放$/, "🌊 Multi-flow finished: $1/$2 done — press ⚖ Compare in the output panel to play them in sync"],
    [/^多流生成完成 (\d+)\/(\d+) — 可按「⚖ 比較」$/, "Multi-flow complete $1/$2 — press ⚖ Compare"],
    [/^ — (\d+) 個成品$/, " — $1 output(s)"],
    [/^🧬 RefMod (\d+)$/, "🧬 RefMod $1"],
    [/^需要[:：] /, "Requires: "],
    [/^缺[:：](.*)$/, "missing: $1"],
    [/^✓ 關鍵模型齊全\((.*)\)$/, "✓ All key models present ($1)"],
    [/^(\d[\d.]*)GB 空閒/, "$1GB free"],
    [/^已套用工作流卡[:：](.*)$/, "Applied workflow card: $1"],
    [/^模板已載入。欄位[:：](.*)$/, "Template loaded. Fields: $1"],
    [/^serve 啟動中\(載入權重需時\)→ (.*)$/, "Starting serve (loading weights…) → $1"],
    [/^匯入結果[:：]([\s\S]*)$/, "Import result: $1"],
    [/^v([\d.]+) /, "v$1 "],
    [/^\[已入列\] (.+) — 即時日誌如下\(佇列頁亦可見\)$/, "[queued] $1 — live log below (also on Queue tab)"],
    [/^\[已請求取消\] (.+)$/, "[cancel requested] $1"],
    [/^已更新 RefMod 清單\((\d+) 個\)$/, "RefMod list updated ($1 entries)"],
    [/^已導入 RefMod — 其中 (\d+) 個無外貌描述,點列右 🤖 提取$/, "RefMods imported — $1 lack an appearance; press 🤖 on their rows"],
    [/^正生成六段式 Ref2VA 提示詞\(依 (\d+) 個 RefMod 的外貌描述\)…$/, "Generating a six-section Ref2VA prompt (from $1 RefMod appearance descriptions)…"],
    [/^這些 RefMod 還無外貌描述:(.*) — 請點列右 🤖 提取或手填$/, "These RefMods have no appearance yet: $1 — press 🤖 on their rows or fill one in"],
    [/^就緒 — 可提交\(Ref2VA 再生成換人 · RefMod ×(\d+)\)$/, "Ready — submit (Ref2VA regenerate-swap · RefMod ×$1)"],
    [/^就緒 — 可提交\(純文字生視頻 · RefMod ×(\d+)\)$/, "Ready — submit (text-to-video · RefMod ×$1)"],
    /* 保留/音色級別徽章提示(渲染時組合,EN_EXACT 不可達;級別以官方英文 key 呈現) */
    [/^(?:保留|音色)級別:未設定\(優化器自判\) — 點擊選擇,提示詞優化會跟從$/, "Level: not set (the optimizer decides) — click to choose; the prompt optimizer follows it"],
    [/^(?:保留|音色)級別:[^()]*\((fully_preserved|partially_preserved|attribute_transfer)(?:,強度 [\d.]+)?\) — 點擊選擇,提示詞(?:優化)?會跟從$/, "Retention level: $1 — click to choose; the prompt follows it"],
    [/^順序 (\d+) — 六段式優化按此順序編號 <Subject \d+>,用 ◀▶ 或拖曳卡片可調整$/, "Position $1 — the six-section optimizer numbers this as <Subject $1>; use ◀▶ or drag the card to reorder"],
    [/^(?:保留|音色)級別:[^()]*\((weak_reference)(?:,強度 [\d.]+)?\) — 點擊選擇,提示詞(?:優化)?會跟從$/, "Reference level: $1 — click to choose; the prompt follows it"],
    [/^(?:保留|音色)級別:[^()]*\((fully_copy|partially_copy|reference)(?:,強度 [\d.]+)?\) — 點擊選擇,提示詞(?:優化)?會跟從$/, "Voice level: $1 — click to choose; the prompt optimizer follows it"],
  ];
  /* 短語貪婪替換(後端警告/複合字串的部分翻譯;依長度降序套) */
  const EN_PHRASES = [
    ["較新引擎功能", "newer engine feature"], ["會被引擎拒絕", "is rejected by the engine"],
    ["⚠需Plato", "⚠ needs Plato"],
    ["潛空間二采", "latent 2nd pass"], ["Split 兩段去噪", "Split two-pass denoise"],
    ["Refine 精修", "Refine denoise"], ["純放大直放", "upscale only"],
    ["實際輸出", "actual output"], ["一採畫布", "first-pass canvas"], ["二采→", "2nd pass→"],
    ["不可與", "cannot combine with"], ["不能與", "cannot combine with"], ["需要明示", "requires explicit"],
    ["併用", "combined with"], ["且", " and "], ["併", "combine"],
    ["不相容", "incompatible"], ["請改用", "please use"], ["請先", "please first"], ["請用", "please use"],
    ["單次直出", "single-pass"], ["裁剪重繪", "crop repaint"], ["局部重繪", "inpainting"],
    ["關鍵幀", "keyframe"], ["首尾幀", "first/last frame"], ["首幀", "first frame"], ["尾幀", "last frame"],
    ["參考圖", "ref image"], ["參考影片", "ref video"], ["設定圖", "character sheet"], ["角色替換", "character swap"],
    ["提示詞庫", "prompt library"], ["提示詞", "prompt"], ["負向提示詞", "negative prompt"],
    ["工作流卡", "workflow card"], ["作品庫", "library"], ["任務佇列", "task queue"], ["佇列", "queue"],
    ["資料夾", "folder"], ["目錄", "directory"], ["檔名", "filename"], ["檔案", "file"], ["路徑", "path"],
    ["參數", "parameters"], ["旗標", "flag"], ["模式", "mode"], ["預設", "default"], ["自訂", "custom"],
    ["選填", "optional"], ["必填", "required"], ["必須", "must be"], ["只能", "only supports"],
    ["建議", "recommended"], ["需要", "requires"], ["支援", "supports"], ["不支援", "unsupported"],
    ["不存在", "not available"], ["缺少", "missing"], ["缺", "missing "], ["齊全", "all present"],
    ["升級", "upgrade"], ["引擎", "engine"], ["模型", "model"], ["權重", "weights"], ["檢查點", "checkpoint"],
    ["版本", "version"], ["生成", "generate"], ["渲染", "render"], ["輸出", "output"], ["輸入", "input"],
    ["上傳", "upload"], ["下載", "download"], ["刪除", "delete"], ["新增", "add"], ["儲存", "save"],
    ["載入", "load"], ["驗證", "validate"], ["檢查", "check"], ["編譯", "compile"], ["量化", "quantize"],
    ["警告", "warning"], ["錯誤", "error"], ["失敗", "failed"], ["成功", "ok"], ["完成", "done"],
    ["任務", "job"], ["歷史", "history"], ["清單", "list"], ["列表", "list"], ["狀態", "status"],
    ["日誌", "log"], ["預覽", "preview"], ["命令", "command"], ["指令", "command"], ["分鏡", "storyboard"],
    ["鏡頭", "shot"], ["分窗", "windowing"], ["視窗", "window"], ["窗", "window"], ["幀", "frame"],
    ["尺寸", "size"], ["長寬比", "aspect ratio"], ["時長", "duration"], ["音訊", "audio"], ["音軌", "audio track"],
    ["影片", "video"], ["視頻", "video"], ["圖片", "image"], ["圖像", "image"], ["人臉", "face"],
    ["主體", "subject"], ["背景", "background"], ["遮罩", "mask"], ["蒙版", "mask"], ["畫布", "canvas"],
    ["重繪", "repaint"], ["取樣", "sampling"], ["步", " steps"], ["記憶體", "memory"], ["內存", "memory"],
    ["空閒", "free"], ["佔用", "occupied"], ["溢出", "spill"], ["快取", "cache"], ["常駐", "resident"],
    ["啟動", "start"], ["停止", "stop"], ["重新", "re-"], ["取消", "cancel"], ["確定", "OK"], ["確認", "confirm"],
    ["開啟", "open"], ["關閉", "close"], ["展開", "expand"], ["收合", "collapse"], ["顯示", "show"], ["隱藏", "hide"],
    ["複製", "copy"], ["貼上", "paste"], ["拖放", "drag & drop"], ["點擊", "click"], ["使用", "use"],
    ["套用", "apply"], ["帶入", "load"], ["帶回", "restore"], ["入列", "queued"], ["提交", "submit"],
    ["更新", "update"], ["刷新", "refresh"], ["測試", "test"], ["連線", "connection"], ["探測", "probe"],
    ["端點", "endpoint"], ["伺服器", "server"], ["客戶端", "client"], ["請求", "request"], ["回應", "response"],
    ["工具", "tool"], ["說明", "description"], ["範例", "example"], ["例子", "example"], ["用法", "usage"],
    ["功能", "feature"], ["設定", "settings"], ["儲存", "save"], ["合併", "merge"], ["拆分", "split"],
    ["覆蓋", "override"], ["取代", "replace"], ["附加", "extra"], ["啟用", "enable"], ["停用", "disable"],
    ["有效", "valid"], ["無效", "invalid"], ["合法", "valid"], ["非法", "invalid"], ["通過", "pass"],
    ["衝突", "conflict"], ["重複", "duplicate"], ["遺漏", "missing"], ["限制", "limits"], ["約束", "constraints"],
    ["規則", "rules"], ["矩陣", "matrix"], ["表格", "table"], ["標題", "title"], ["分頁", "tab"],
    ["標籤", "label"], ["按鈕", "button"], ["下拉", "dropdown"], ["選單", "menu"], ["面板", "panel"],
    ["卡片", "card"], ["縮圖", "thumbnail"], ["進度", "progress"], ["訊息", "message"], ["通知", "notification"],
    ["提示", "hint"], ["對話框", "dialog"], ["分析", "analyze"], ["描述", "description"], ["概念", "concept"],
    ["名稱", "name"], ["大小", "size"], ["格式", "format"], ["來源", "source"], ["目標", "target"],
    ["上限", "cap"], ["最低", "min"], ["最高", "max"], ["自動", "auto"], ["手動", "manual"],
    ["全部", "all"], ["部分", "partial"], ["目前", "current"], ["當前", "current"], ["已經", "already"],
    ["尚未", "not yet"], ["正在", "currently"], ["立即", "immediately"], ["可能", "may"], ["不可", "cannot"],
    ["無法", "cannot"], ["不要", "do not"], ["請", "please "], ["的", " "], ["了", " "], ["是", " is "],
    ["在", " in "], ["和", " and "], ["與", " and "], ["或", " or "], ["及", " and "], ["到", " to "],
    ["從", " from "], ["用", " use "], ["為", " = "], ["至", " to "], ["如", "e.g. "], ["需", "needs "],
    ["無", "no "], ["有", "has "], ["不", "not "], ["要", "want "], ["會", " will "], ["能", " can "],
    ["可", " can "], ["個", " "], ["張", " "], ["條", " "], ["支", " "], ["部", " "], ["次", " times"],
    ["每", "each "], ["各", "each "], ["任", "any "], ["何", ""], ["一", "one "], ["二", "two "],
    ["三", "three "], ["四", "four "], ["五", "five "], ["六", "six "], ["七", "seven "], ["八", "eight "],
    ["九", "nine "], ["十", "ten "], ["百", "hundred "], ["千", "thousand "], ["萬", "10k "],
  ];
  const EN_PHRASES_SORTED = EN_PHRASES.slice().sort((a, b) => b[0].length - a[0].length);
  function toEn(s) {
    if (EN_EXACT[s]) return EN_EXACT[s];
    const w = s.match(/^(\s*)([\s\S]+?)(\s*)$/);/* 標籤文本節點常帶尾隨空格(如「超分引擎 <select>」):去空白再查字典,保留原空白回填 */
    if (w && w[2] !== s && EN_EXACT[w[2]]) return w[1] + EN_EXACT[w[2]] + w[3];
    for (const [re, out] of EN_PATTERNS) if (re.test(s)) return s.replace(re, out);
    let t = s;
    for (const [a, b] of EN_PHRASES_SORTED) if (t.indexOf(a) >= 0) t = t.split(a).join(b);
    return t.replace(/[ \t]{2,}/g, " ").trim() || s;
  }

  /* ---------- 引擎 ---------- */
  const HAS_CJK = /[㐀-鿿]/;
  let LANG = localStorage.ktLang || "zh-Hant";
  const origText = new WeakMap(), origAttr = new WeakMap();
  const ATTRS = ["placeholder", "title", "aria-label"];
  const SKIP_SEL = ".cmdbox,pre,code,script,style,#langSel";
  function convert(s) {
    if (!s || !HAS_CJK.test(s)) return s;
    if (LANG === "zh-Hans") return toSimp(s);
    if (LANG === "en") return toEn(s);
    return s;
  }
  function inSkip(node) {
    let el = node.parentElement;
    while (el && el !== document.documentElement) {
      try { if (el.matches && el.matches(SKIP_SEL)) return true; } catch (e) { }
      el = el.parentElement;
    }
    return false;
  }
  function translateText(node) {
    if (inSkip(node)) return;
    if (!origText.has(node)) origText.set(node, node.data);
    const out = convert(origText.get(node));
    if (out !== node.data) node.data = out;
  }
  function translateEl(el) {
    if (el.nodeType !== 1) return;
    if (el.matches && el.matches(SKIP_SEL)) return;
    for (const a of ATTRS) {
      const v = el.getAttribute && el.getAttribute(a);
      if (v && HAS_CJK.test(v)) {
        let m = origAttr.get(el); if (!m) { m = {}; origAttr.set(el, m); }
        if (!(a in m)) m[a] = v;
        const out = convert(m[a]);
        if (out !== v) el.setAttribute(a, out);
      }
    }
    const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT,
      { acceptNode: n => (n.nodeType === 1 && n.matches && n.matches(SKIP_SEL)) ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT });
    if (el !== document.body && el.nodeType === 1 && el.matches && el.matches(SKIP_SEL)) return;
    let n; while ((n = w.nextNode())) translateText(n);
  }
  let applying = false;
  function applyLang(l) {
    LANG = l; localStorage.ktLang = l; applying = true;
    try {
      translateEl(document.body);
      document.documentElement.lang = (l === "en" ? "en" : l);
      if (document.title) document.title = convert(TITLE0);
    } finally { applying = false; }
    const sel = document.getElementById("langSel"); if (sel) sel.value = l;
  }
  let TITLE0 = "";
  function init() {
    TITLE0 = document.title;
    const mo = new MutationObserver(ms => {
      if (applying) return; applying = true;
      try {
        for (const m of ms) {
          if (m.type === "childList") m.addedNodes.forEach(n => {
            if (n.nodeType === 1) translateEl(n);
            else if (n.nodeType === 3) translateText(n);
          });
          else if (m.type === "characterData") translateText(m.target);
        }
      } finally { applying = false; }
    });
    mo.observe(document.body, { childList: true, subtree: true, characterData: true });
    // prompt()/confirm() 對話框即時翻譯
    const _p = window.prompt, _c = window.confirm;
    window.prompt = (m, d) => _p(m == null ? m : convert(String(m)), d);
    window.confirm = m => _c(m == null ? m : convert(String(m)));
    applyLang(LANG);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();

  window.KT_I18N = {
    set: applyLang,
    get: () => LANG,
    tr: convert,
  };
})();
