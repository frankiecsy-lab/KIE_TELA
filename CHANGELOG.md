# KIETELA 更新日誌(CHANGELOG)

版本規則:功能 = 次版本,修復 = 修訂號。每次 GitHub Release 同步更新本檔。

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
