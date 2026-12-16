# KIETELA 更新日誌(CHANGELOG)

版本規則:功能 = 次版本,修復 = 修訂號。每次 GitHub Release 同步更新本檔。

## v0.7.3(2026-12-16)

來源影片全鏈路測試(probe API / 命令構造 / 後端守衛 / 前端跟隨邏輯 / 對抗審查,48 項斷言)後的修正:

### 修正
- **換人面板音軌探測失靈**:選原影片後「⚠ 此原影片沒有音軌」每次都誤報(前端讀 `/api/vid2txt/probe` 回應的頂層 `has_audio`,實際結構在 `video.has_audio` 巢狀)→ 音軌模式被恆壓成 silent、嘴型同步條款被誤關。現正確讀取,有音軌的影片不再誤報
- **非影片檔「假成功」**:ffprobe 解析失敗時 probe 仍回 200 + 捏造規格(w/h=0、fps=24.8、aspect 誤判 16:9),跟隨/轉文字功能會靜默填入錯值。現改為回 400「無法解析影片規格(檔案可能不是影片或已損壞)」,與缺檔行為一致
- **續拍鎖格對稱性**:`src_mode=extend` 但前段清單為空(直接 API/工作流快照可達)時,普通生成曾被無聲改成 39+51k 格點(5s→141 幀≈5.7s)且無說明;現在無 `--extend` 就不鎖格,維持 17k+5 並僅保留「尚未選擇前段影片」提示

## v0.7.2(2026-12-16)

### 新增
- **選來源影片即自動跟隨規格**:上傳/媒體庫選檔/「⏭ 續拍此片」讀取來源影片後,長寬比、解析度(MP)、時長自動跟隨變換(只對第一段前段觸發;「↦ 跟隨前段規格」按鈕保留作手動重跑)
- **版本號即時顯示**:`git pull` 更新代碼後,頂欄 WEBUI 版本膠囊與「系統設置 › 更新」的當前版本即時讀 config 顯示新版本號,**不必重啟服務**(運行中進程行為不變,僅顯示層)

## v0.7.1(2026-12-16)

### 修正(無縫續拍實測必 FAIL 的根因)
- **續拍音畫鎖定幀格自動對齊**:引擎 0.5.22 硬性要求 `--extend` 音畫鎖定時時長落在 **39+51k 幀格**(39/90/141/192… 幀 ≈ 1.6/3.6/5.7/7.7/9.8 秒),原 17k+5 對齊(如 5 秒=124 幀)會被引擎直接拒絕(`locked audio+video span requires length 39 + 51k`)。現在提交時自動對齊最近格點並在預覽警告實際幀數/秒數;開「不接續(:no-audio)」或「軟掩碼(:soft)」則不受此限(維持原對齊)
- **「續拍秒數」欄語義修正 →「錨定尾幀(秒)」**:引擎 `:N` 是「取前段末尾多少秒作強錨點」(官方 Studio 同義),不是續拍長度(續拍長度=輸出規格「時長」);「↦ 跟隨前段規格」改為把前段時長寫入輸出「時長」(原誤寫錨定欄)
- **模式提交安全網**:無參考媒體且無 RefMod 時按「▶ 生成」自動切回 FL2VA(反向自動進 REF2VA)——界面錯位/工作流快照還原後不再帶著 REF2VA+零參考提交(RefMod 卡仍有檔時維持 REF2VA 是正確行為:RefMod 必須 ref2va 底座)

### 新增(佇列終端紀錄)
- 佇列頁每個任務的日誌按鈕改為明確的「**🖥 終端**」(完整引擎輸出,失敗原因在最後幾行)
- 頂部「⚙️ 佇列」快速檢視:近期完成/失敗項直接顯示**紅色錯誤原因** + 🖥 一鍵跳佇列頁展開該任務終端
- 測試台任務失敗時自動拉取任務記錄的 error 欄顯示具體原因(原本只有「任務失敗:failed」空殼)+ 🖥 終端入口

## v0.7.0(2026-12-16)

### 新增(引擎 0.5.22 取樣控制三件套,語義逐條對齊官方 Studio)
- 測試台「採樣參數」新增 **組合引導 --guidance**(文本欄+常用組合下拉建議:zero-star / zero-star:zero-init / zero-star,tcfg,norm=1.0 / apg / tcfg;留空=不使用)
- **跳層引導 --slg**(層索引:scale:range:rescale,例 `7,8,9:scale=2.5:range=0.1..0.5`;抑制過飽和/紋理偽影)
- **輸出元數據 --metadata**(embed 默認不傳 / sidecar 另寫 .json / none 不寫;提示 none 會失去「詳細/重跑」能力)
- 守衛:guidance 需 CFG>1(否則引擎即拒)、guidance/slg 僅單次直出(自訂分窗或時長超過 1 窗 141 幀都會警告)、slg×ControlNet 互斥、三者引擎能力探測;全控件 ? hover hints;納入工作流快照(BF_IDS),切家族配方自動歸零
- 修正:來源影片「模式」下拉選項縮短為「🎬 無縫續拍 / 🔊 無損配音」(原被截斷)

### 引擎 flag 覆蓋現況(0.5.22 help 90 項權威 diff)
- 未接僅剩 `--dial`(Steering Vector,需調研)、`--from`(現行媒體庫重跑更強,不做)、`--offline`/quantize 校準參數(附加參數可達);serve 旗標已經 build_serve_cmd 實作(API key 走 TELA_API_KEY 環境變數)、`-i` 已用於超分

## v0.6.0(2026-12-16)

### 新增(引擎 0.5.22 `--extend` / `--dub` 完整接入)
- 測試台新增「🎬 來源影片」卡片(單槽模式選擇器,續拍/配音天然互斥):
  - **無縫續拍(--extend)**:引擎直接從前段最後一幀接下去生成(畫面+聲音),取代手工接片;支援多段接龍(上限 4,順序即 `:at=0,1…`);續拍秒數自動換算 24.8fps 幀數;`接續音軌`(:no-audio 切換)、`軟掩碼`(:soft,開二采時自動鎖定並標註引擎硬性要求)
  - **無損配音(--dub)**:影片流原樣直拷貝(-c:v copy,畫質零損失),只按提示詞重生成音軌;與重繪/二采/ControlNet/DWD 互斥守衛
  - **↦ 跟隨前段規格**:ffprobe 讀前段解析度/比例/時長,一鍵對齊輸出規格與續拍秒數
- 媒體庫作品卡新增「⏭ 續拍此片」:一鍵帶入前段並跳測試台
- 全部新控件帶 ? hover hints(語法、互斥規則、何時該改);後端守衛:引擎能力探測、缺檔/空檔、自訂分窗衝突、首/尾幀衝突、配音音軌模式提示

## v0.5.3(2026-12-16)

### 變更(用戶指示:主入口=測試台)
- **生成頁停用**:導航移除「⚡ 生成」,啟動/舊記憶(#gen、上次分頁)一律落到測試台;生成頁 DOM 保留(深流程「媒體庫重跑/提示詞带入/故事板带回」仍可用,函數照常工作)
- **測試台不再全寬**:與其他頁面同寬(1380px 上限),移除 main.wide

## v0.5.2(2026-12-16)

### 新增
- `--spark-reblock-reuse`(引擎 0.5.22 功能,逐項 flag diff 新發現):相鄰步複用 Spark 分塊結果提速,默認 on 不傳;測試台「高級」與系統設置新增控件(漂移/偽影除錯時才關)
- 引擎能力探測 `_engine_has_flag()`(官方 Studio `_probe_tela_cli_capabilities` 等價):跑一次 `render --help` 緩存,新 flag 守衛不再依賴版本號猜測(後續 extend/dub/guidance 守衛共用)

### 核對結論(引擎 0.5.22 全 flag × KIETELA diff)
- 已接 82 flag;未接仅剩:`--extend --dub --guidance --slg --metadata --from --dial`(需 UI,排第二/三波)、`--offline`/quantize 進階(附加參數/終端模式可用)

## v0.5.1(2026-12-16)

### 新增(測試台為主戰場)
- 測試台「模型進階」新增 3 控件:**text 量化**(w4a16/bf16 等)、**refiner 駐留**(host 省 VRAM)、**preview 預覽**(linear/taeh3 12/24fps);默認「跟隨設置默認」,切家族自動按配方重置
- 系統設置 › 生成默認新增:**refiner 駐留默認** 與 **默認量化**(dit/attn/vae-enc/vae-dec/text)——各頁量化下拉按此預填,未帶量化欄位的請求回退至此值
- 官方 Studio 二采家族(studio2p)默認 **refiner 駐留=host**:LoRA 渲染省 ~1.5GiB VRAM,24GB 機二采更穩
- 測試台「模型進階」「採樣參數」全部參數加 **hover hints**(用法、引擎語法、硬體需求、何時該改)
- 測試台量化下拉按設置默認預選(原恆為 auto);studio2p 家族配方帶 rr:"host"

### 調整
- 生成頁的 refiner 駐留 / preview 控件先隱藏(後端能力保留,經設置默認與測試台控制)
- refiner 駐留的引擎版本/RAM 守衛改讀設置默認(原只讀本次表單值)

## v0.5.0(2026-12-16)

### 新增(引擎升級到 v0.5.22 後解鎖)
- refiner 駐留 host(`--refiner-residency host`):text-refiner 常駐系統 RAM,LoRA 渲染省約 1.5GiB VRAM(引擎 v0.5.21+;生成頁進階 › refiner 駐留)
- `--quant vae-video-dec=fp16` 原生無損 VAE 解碼(需 minimax_h3_video_vae_fp16.safetensors 4.8GB;缺檔會提示)
- `--quant text=w4a16 / bf16`:w4a16 為 CPU 即時重排,沿用既有 INT8 權重、免下載預量化檔;text=int4 在 v0.5.22 嚴格要求 qwen3vl_32b_minimax_h3_int4.safetensors,缺檔時提示改 w4a16
- TAEH3 即時預覽:preview 下拉新增 linear / taeh3 12fps / taeh3 24fps(映射 `--preview on:fps=N`;引擎缺 9.9MB 解碼器時自動下載),長片生成中途可看構圖
- 系統設置 › 更新 › 下方新增「更新日誌(CHANGELOG)」卡片(讀本檔)

### 對齊官方 Tela-H3-Studio v0.5.3(前一日審計,見 v0.4.0)
- 量化 × GPU 架構硬守衛(nvfp4/fp4 需 sm_120+、attn=fp8 需 sm_89+、w4a4/vae-dec=int4 在 sm_90+ 崩潰、:tile 已移除)
- 步數推斷對齊:lightx2v+4step→4、piflow→4、remake→6、baked-fast 蒸餾底座名偵測

### 待辦(已審計、尚未移植)
- `--extend` 無縫續拍、`--dub` 無損配音、`--guidance/--slg`、`--metadata/--from`
- unpruned Comfy-Org 底座標註、0.1MP 草稿、佇列完成自動關機、媒體庫收藏

## v0.4.0(2026-12-16)

### 新增
- 官方 Studio 二采系統工作流 `studio2p`:BENCH_FAMILIES 第 7 個家族(INT4+Pika+refine@0.45,含複雜場景 sweet spot 實測註記)
- Comfy 工作流通用參數預設(param_presets):一鍵切換「畫質 25 步 / 快速 4 步」等組合
- 區網連入:綁定 0.0.0.0 並顯示區網 IP

### 修正
- 媒體庫全屏播放豎屏視頻被裁切(`:fullscreen` object-fit:contain 豁免)
- 移除過時 `repair__old_photo_native_upscale` 工作流
- 步數推斷修正 + 量化 × GPU 架構守衛(見上)

## v0.3.0 之前
- 初始版本:TELA WEBUI(MiniMax-H3)——生成/換人/重繪/故事板/媒體庫/佇列/LLM 提示詞助手/Comfy 工作流
