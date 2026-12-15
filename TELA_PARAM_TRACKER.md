# TELA 官方參數 × KIETELA WEBUI 逐項追蹤表

> **用途**:把官方說明書(`official_docs/cli.md` Core Flags + refmod.md + serve 章節)的**每一個參數**逐項加入/驗證 WEBUI。
> **工作方式(一個個來)**:依 ID 順序進行 → 我說明該參數 → 你在 UI 操作並看命令預覽 → 你回報「完成」→ 我更新【確認】欄並記進記憶。
> **來源**:官方 Core Flags 表(cli.md L809–872)、serve 章節(L648–716)、refmod.md、CLI Recipes。本機引擎 v0.5.18。

## 狀態圖例

| 符號 | 意義 |
|---|---|
| ✅ | 已整合:UI 控件 + 命令組建器 + 即時預覽全通 |
| 🔶 | 組建器已支援,但 **UI 缺輸入控件**(待補,一個個來的目標) |
| ⚠ | 新引擎功能 — 本機 v0.5.18 無此旗標,預覽會警告但不阻擋(升級引擎後生效) |
| 【確認】⬜ / ✅ | **你**是否已逐項確認完成(由我維護) |

## 進度總覽

| 統計 | 數量 |
|---|---|
| 追蹤項目總數 | 98(含 2026-12-14 新增 E12/E13 ControlNet 結構控制) |
| ✅ 已整合(UI+組建器+預覽) | 95 |
| 🔶 UI 缺控件(待補) | **3**(B3 `:w` scope、B5 `--audio` 修剪、K6–K10 環境變數未暴露) |
| ⚠ 需新引擎才能實際執行 | 12 項標記(E12/E13 在 0.5.20+ 實測可用) |
| 你已確認完成 | **0 / 98**(尚未開始逐項確認) |

---

## A. 模型與權重(12)

| ID | 參數 | 功能 | 可填選項 | 例子 | UI 位置 | 整合 | 確認 |
|---|---|---|---|---|---|---|---|
| A1 | `--models <dir>` | 嚴格單根模型目錄(禁 ComfyUI 回退) | 資料夾路徑 | `D:\ComfyUI...\models` | 系統→設定 `s-models`;doctor `d-models`(render 走 `TELA_MODELS` 環境變數) | ✅ | ⬜ |
| A2 | `--preset <name\|path>` | 官方預設檔 | `anyflow2-ref2va` `anyflow2-t2va` `viggle-remake` / 自訂 key=value 路徑 | `--preset anyflow2-t2va` | 生成→模型區 `f-preset` + 明確覆蓋 `f-preset-ovr` + 預覽卡 | ✅ | ⬜ |
| A3 | `--checkpoint <file>` | DiT 主權重 | 掃描到的 `.safetensors`(INT4/NVFP4/INT8) | `minimax_h3_fl2va_pruned_int8_convrot.safetensors` | 生成 `f-ckpt`;各模式預設 `s-vckpt/s-ickpt/s-rckpt/s-srvckpt` | ✅ | ⬜ |
| A4 | `--text-encoder <path>` | 覆蓋 Qwen3-VL 編碼器 | `.safetensors` 或 HF 分片目錄(2B/4B/8B/32B 自動) | `qwen3vl_32b_int4.safetensors` | 生成→進階 `f-tencoder`(下拉選單:自動=不發旗標 / 本機掃描清單+GB+需Plato標記,參考 17862 UI) | ✅ | ⬜ |
| A5 | `--plato-key <path>` ⚠ | 小編碼器→H3 5120 維投影 | `plato_keys/` 內 `.safetensors` | `--plato-key qwen8b_to_h3.safetensors` | 生成→進階 `f-plato` | ✅⚠ | ⬜ |
| A6 | `--lora <f[:s][:mode]>` | LoRA 堆疊(可重複) | 路徑 + strength 0–2 + mode `fold/branch/ref`;`none` 清空 | `turbo_8step.safetensors:1:branch` | 生成→LoRA 多列編輯器(路徑/強度/模式) | ✅ | ⬜ |
| A7 | `--quant <part>=<type>` | 各部位量化(可重複) | `dit=bf16\|int8\|w4a4\|w4a8\|nvfp4\|nvfp4a8`、`attn=fp4\|fp8\|int8`、`attn-dense=f16\|fp4\|fp8\|int8`、`attn-sparse=fp4\|fp8\|int8`、`vae-video-enc=int8\|fp16`、`vae-video-dec=int8\|int8:bf16\|int4`、`text=auto\|int8\|int4\|w4a8\|nvfp4\|nvfp4a8` | `--quant dit=w4a8 --quant vae-video-dec=int8` | 生成→量化區 7 下拉 `f-ditq/f-attnq/f-attnqd/f-attnsq/f-vaeencq/f-vaeq/f-textq` | ✅ | ⬜ |
| A8 | `--act-scales <path>` | 量化激活標度檔 | `.safetensors`(預設內建) | `h3-act-scales.safetensors` | 系統→量化 `q-act` | ✅ | ⬜ |
| A9 | `--hessians <dir>` | Full-Hessian GPTQ 目錄 | 含 `block_00.bin..49.bin+manifest.json` 的目錄 | `D:\hess\h3` | 系統→量化 `q-hes` | ✅ | ⬜ |
| A10 | `--capture-hessians <dir>` | render 時順帶收集 Hessian | 輸出目錄 | `D:\hess\capture` | 生成→進階 `f-caphes` | ✅ | ⬜ |
| A11 | `--dwd-adapter <path>` | pi-H3 1.5 完整 adapter(繞過 Video VAE) | `.safetensors` | `pi-H3_dwd.safetensors` | 生成→進階 `f-dwd` | ✅ | ⬜ |
| A12 | `--image-vae <mode\|path>` | 生圖專用 2D FP16 VAE(僅 `--frames 1`) | `auto` / `off` / 路徑 | `--image-vae auto` | 生成(靜圖模式)→ `i-vaemod` | ✅ | ⬜ |

## B. 提示詞與參考素材(5)

| ID | 參數 | 功能 | 可填選項 | 例子 | UI 位置 | 整合 | 確認 |
|---|---|---|---|---|---|---|---|
| B1 | `--prompt <text\|@file>` | **必填**正向提示詞 | 文字或 @檔(UI 自動寫 @UTF-8 檔) | `A cat surfing, <Picture 1> rides the wave` | 生成→提示詞 `f-prompt` + `||` 分段 + AI 寫/潤飾 | ✅ | ⬜ |
| B2 | `--prompt-neg <text\|@file>` | 負向提示詞(`--cfg>1` 生效) | 文字或 @檔 | `blurry, watermark` | 生成→ `f-neg` | ✅ | ⬜ |
| B3 | `--ref <path[:size][:w<scope>]>` | 參考圖/影片/音軌(可重複) | `:WxH` 或 `:Xmp` 尺寸;`:w0` `:w0-2` `:w0,2` 限定視窗 | `sheet.png:0.92mp:w0-2` | 生成→多參考槽 `slot-vid_refs/img_refs` + chip 上 `:size` 輸入 | 🔶 **`:w<scope>` 無 UI 輸入**(組建器 `extra` 已支援) | ⬜ |
| B4 | `--refmod <name[:str[:copies]]>` | 掛載預編譯 RefMod(可重複) | 名稱 + strength 0–1 + copies 1–10;`none` 清空 | `--refmod mychar:1.0:2` | 生成→RefMod 多選 `f-refmods` + 後綴 `f-refmod-extra` | ✅ | ⬜ |
| B5 | `--audio <mode\|path[:s-e]>` | 音訊策略 | `generate` `forced` `none` / 外部音檔;`:0.4s-2.8s` 鎖定區間 ⚠ | `voice.wav:400ms-2800ms` | 生成→ `f-audio` + `slot-audio_file` | 🔶 **`:start-end` 修剪無 UI 輸入**(⚠ 新引擎) | ⬜ |

## C. 尺寸 / 幀數 / 種子(4)

| ID | 參數 | 功能 | 可填選項 | 例子 | UI 位置 | 整合 | 確認 |
|---|---|---|---|---|---|---|---|
| C1 | `--size <WxH\|Xmp>` | 輸出解析度 | `0.4/0.6/0.92/0.98/1.5/2.0mp` 階梯 × 5 長寬比(自動對齊 16 倍數) | `1312x736` | 生成→ `f-mp` + `f-aspect` | ✅ | ⬜ |
| C2 | `--width/--height <px>` | 明確寬高(32 倍數) | 整數 | `--width 1280 --height 704` | 生成→進階 `f-width/f-height`(填了覆蓋 MP) | ✅ | ⬜ |
| C3 | `--frames <N>` | 幀數(影片 `17k+5`) | UI 以秒數換算對齊(5s→124) | `--frames 124` | 生成→ `f-seconds`(顯示對齊後幀數) | ✅ | ⬜ |
| C4 | `--seed <N>` | 隨機種子 | 整數;`-1` 密碼學隨機;批次「seed 遞增固定」 | `--seed 42` | 生成→ `f-seed` + `f-batchseed` | ✅ | ⬜ |

## D. 取樣器與步數(5)

| ID | 參數 | 功能 | 可填選項 | 例子 | UI 位置 | 整合 | 確認 |
|---|---|---|---|---|---|---|---|
| D1 | `--sampler <name>` | Flow-Matching 取樣器 | `lcm euler piflow res_2s⚠ euler_ancestral res_multistep dpmpp_2m dpmpp_2m_sde er_sde dpmpp_3m_sde`(後 4 僅單程/pin) | `--sampler euler` | 生成→ `f-sampler`(含 multistep 標註) | ✅ | ⬜ |
| D2 | `--steps <N>` | 步數(自動生成 sigma 排程) | 整數(base 25 / turbo 4–8 / 生圖 6) | `--steps 8` | 生成→ `f-steps` / 生圖 `i-steps` | ✅ | ⬜ |
| D3 | `--knots <csv>` | 自訂 sigma 梯(結尾 0.0,覆蓋 --shift 視頻段) | 逗號數值;6 組官方速查 | `--knots 115,57.6,28.8,10,4.2,0` | 生成→ `f-knots` + 一鍵按鈕 `knots-btns`(pika6/fl2v8/anyflow2×2/viggle×2) | ✅ | ⬜ |
| D4 | `--cfg <float>` | CFG 引導 | `1.0`(預設);>1.0 啟用負向(分窗時引擎拒絕 >1) | `--cfg 1.0` | 生成→ `f-cfg` | ✅ | ⬜ |
| D5 | `--shift <V/A>` | 視頻/音訊雙時鐘 shift | `12/3`(default/pi-H3) `6/3`(LightX2V) `3/3` 等 | `--shift 6/3` | 生成→ `f-shift` | ✅ | ⬜ |

## E. 關鍵幀 / 角色替換 / 分鏡 / 局部重繪(11)

| ID | 參數 | 功能 | 可填選項 | 例子 | UI 位置 | 整合 | 確認 |
|---|---|---|---|---|---|---|---|
| E1 | `--first-frame <path>` | 首幀(FL2VA,中心裁切) | 圖片檔 | `frame0.png` | 生成(首尾幀模式)→ `slot-first` | ✅ | ⬜ |
| E2 | `--last-frame <path>` | 尾幀(同首幀=無縫循環) | 圖片檔 | `frameN.png` | 生成(首尾幀模式)→ `slot-last` | ✅ | ⬜ |
| E3 | `--remake <on\|off>` | Viggle Remake 流水線(需明示 ckpt) | on/off(preset 自動) | `--preset viggle-remake` | 生成(角色替換)→ `f-variant` 選 Remake/Remake-Edit | ✅ | ⬜ |
| E4 | `--pins <csv>` | 把 --ref 圖釘在指定幀 | 每圖一項:幀號或 `none`;如 `none,0` | `--pins 0,184` | 生成→進階 `f-pins` | ✅ | ⬜ |
| E5 | `--keyframe-until <float>` | sigma 低於值時釋放釘選 | `0.0`–`1.0`(viggle preset 0.9) | `--keyframe-until 0.9` | 生成→進階 `f-kfuntil` | ✅ | ⬜ |
| E6 | `--shots <@json>` | 多分鏡連拍(單熱引擎)→串接 | storyboard JSON(prompt/frames/seconds/seed/cfg/ref/refmod/chain…) | `--shots @storyboard.json` | 生成→ `slot-shots` + 庫頁分鏡編輯器(模板/驗證/儲存) | ✅ | ⬜ |
| E7 | `--canvas <path\|off>` | 局部重繪底圖/底影片 | 圖/影片檔 | `base.mp4` | 生成(局部重繪)→ `slot-canvas` | ✅ | ⬜ |
| E8 | `--mask <path>[:invert\|:grow=N\|:feather=N]` | 蒙版(白改黑留灰軟邊) | PNG/MP4 + 修飾 | `mask.png:grow=8:feather=12` | 生成→ `slot-mask` + `f-maskinv/f-maskgrow/f-maskfeather` | ✅ | ⬜ |
| E9 | `--denoise <0..1>` | 重繪強度(<1 需 canvas) | `0<d<=1` | `--denoise 0.65` | 生成→ `f-denoise` | ✅ | ⬜ |
| E10 | `--diff-diffusion <auto\|on\|off>` | 軟蒙版逐 token 排程 | `auto/on/off` | `--diff-diffusion auto` | 生成→ `f-dd` | ✅ | ⬜ |
| E11 | `--facefix [on\|off]` | 蒙版框高細節重渲貼回(需 canvas+mask) | on/off | `--facefix` | 生成→ `f-facefix` | ✅ | ⬜ |
| E12 | `--controlnet <file>[:strength[:start[:end]]]` 🆕 | 結構控制權重(ControlNet-Union;Depth/Pose/Canny) | model_patches 內 `*_pruned_*`;bare 名或路徑;後綴 `1.0:0:1` | `--controlnet minimax_h3_fun_controlnet_union_pruned_bf16.safetensors` | 生成→進階「結構控制」`f-cn-model` + `f-cn-strength/start/end`;模型掃描 `controlnets`;下載目錄 2 張卡 | ✅ | ⬜ |
| E13 | `--control <image\|video>` 🆕 | 控制圖/影片(Depth 用近白遠黑灰階) | 圖/影片檔 | `--control depth.mp4` | 生成→ `slot-control`;工具台「🕳 視頻轉深度」一鍵帶回 | ✅ | ⬜ |

## F. 長片分窗(4)

| ID | 參數 | 功能 | 可填選項 | 例子 | UI 位置 | 整合 | 確認 |
|---|---|---|---|---|---|---|---|
| F1 | `--window-frames <N>` | 時序窗長度(0=單程) | 整數(如 141) | `--window-frames 141` | 生成→分窗區 `f-winmode`(auto/off/custom)+ `f-winframes` | ✅ | ⬜ |
| F2 | `--window-overlap <N>` | 窗重疊幀 | 整數(如 39) | `--window-overlap 39` | 生成→ `f-winoverlap` | ✅ | ⬜ |
| F3 | `--window-blend <mode>` | 重疊混合 | `auto` `pin[:carry]` `average` `warmup[:steps[:carry]]` | `--window-blend warmup:4:5` | 生成→ `f-winblend`(multistep+blend 警告) | ✅ | ⬜ |
| F4 | `--window-rope <mode>` | 窗 RoPE | `local`(預設) `global` | `--window-rope global` | 生成→ `f-winrope` | ✅ | ⬜ |

## G. 效能 / VRAM / 快取(14)

| ID | 參數 | 功能 | 可填選項 | 例子 | UI 位置 | 整合 | 確認 |
|---|---|---|---|---|---|---|---|
| G1 | `--spark <on\|off>` | Spark-H3 區塊稀疏注意力 | on/off | `--spark on` | 生成→效能 `f-spark` | ✅ | ⬜ |
| G2 | `--spark-topk/-warmup/-min-rows/-tau` ⚠ | Spark 微調 | 數值(新引擎) | `--spark-topk 8` | 生成→效能 `f-spark-topk/f-spark-warmup/f-spark-minrows/f-spark-tau` | ✅⚠ | ⬜ |
| G3 | `--ref-tokens <spec>` | 參考 token 剪枝 | `full` `codec[:drop]`(需 CodecOPSD LoRA) `pcrg[:drop[:sigma]]` | `--ref-tokens codec:0.7` | 生成→參考系統 `f-rtok` | ✅ | ⬜ |
| G4 | `--ref-mask <path>` | 剪枝前景保留蒙版 | 圖/影片或 off | `fg.png` | 生成→ `f-rmask` | ✅ | ⬜ |
| G5 | `--ref-vlm-drop <on\|off>` | codec 模式 VLM 側剪枝 | on(預設)/off | `--ref-vlm-drop off` | 生成→ `f-rvlm` | ✅ | ⬜ |
| G6 | `--ref-cache <mode>` | DnA 來源 KV 快取 | `off` `auto` `dna` `dna:0,3` | `--ref-cache auto` | 生成→ `f-rcache` | ✅ | ⬜ |
| G7 | `--step-cache <mode>` | 步間快取 | `off` `reuse` `tea` `taylor` | `--step-cache tea` | 生成→ `f-sc` | ✅ | ⬜ |
| G8 | `--step-cache-thresh <f>` ⚠ | 快取閾值(25步Euler 0.30) | 浮點 | `--step-cache-thresh 0.30` | 生成→ `f-sct` | ✅⚠ | ⬜ |
| G9 | `--vram-budget <tier>` | 硬 VRAM 上限 | `auto` `Ngb/gib` `Nmb/mib`(≤1024GiB) | `--vram-budget 6gb` | 生成→ `f-vram` + 設定預設 `s-vram` | ✅ | ⬜ |
| G10 | `--gpu-limit <10..100%\|off\|auto>` | GPU 佔空比節流 | 10–100 / off / auto | `--gpu-limit 70` | 生成→ `f-gpulimit` + `s-gpulimit` | ✅ | ⬜ |
| G11 | `--swiglu-quant <on\|off>` ⚠ | 融合 SwiGLU 核(off=更細質感) | on(預設)/off | `--swiglu-quant off` | 生成→ `f-swiglu` | ✅⚠ | ⬜ |
| G12 | `--qkv-chunk <mode>` | 分塊 QKV 產生器 | `auto` `off` / 64 倍數 | `--qkv-chunk 4096` | 生成→ `f-qkv` | ✅ | ⬜ |
| G13 | `--cuda-graph <mode>` | 靜態形狀 CUDA Graph | `off` `on` `auto`(≤16384 tokens) | `--cuda-graph auto` | 生成→ `f-cg` | ✅ | ⬜ |
| G14 | `--ram-budget/--spill-dir/--encode-cache`(補充,非 Core Flags 表) | RAM 上限/溢出目錄/編碼快取 | 值同名字 | `--spill-dir E:\tela-spill` | 生成→ `f-ram/f-spill/f-ec` | ✅ | ⬜ |

## H. 輸出與介面(7)

| ID | 參數 | 功能 | 可填選項 | 例子 | UI 位置 | 整合 | 確認 |
|---|---|---|---|---|---|---|---|
| H1 | `-o <path>` | 輸出檔/資料夾 | `.mp4/.png/.jpg/.webp` 或目錄 | `-o out\cat.mp4` | 自動(UI 輸出到 `outputs\` 分類資料夾;預設根 `s-odir`) | ✅ | ⬜ |
| H2 | `--name <template>` | 檔名模板(`-o` 省略/目錄時) | `%date:% %time:% %counter% %prompt% %guide% %ref% %seed% %model% %quant% %w% %h% %frames%` `/`子資料夾 | `%date:yyyy-MM-dd%_%counter%` | 生成→進階 `f-nametpl` + 設定 `s-oname`;guides 批次用 | ✅ | ⬜ |
| H3 | `--crf <0..51>` | H.264 品質(0=無損) | 0–51(預設 16) | `--crf 14` | 生成→ `f-crf` + `s-crf` | ✅ | ⬜ |
| H4 | `--pix-fmt <fmt>` | 像素格式 | `yuv420p` `yuv444p` | `--pix-fmt yuv420p` | 生成→ `f-pixfmt` + `s-pixfmt` | ✅ | ⬜ |
| H5 | `--preview <mode>` | 終端 HUD | `auto` `on` `off`(UI 任務走 off 保 log 乾淨) | `--preview off` | 生成→ `f-pv` + `s-pv` | ✅ | ⬜ |
| H6 | `--preview-scale <f>` | HUD 縮放 | `0.5`–`4` | `--preview-scale 2` | 生成→ `f-pvs` | ✅ | ⬜ |
| H7 | `--device <idx>` | CUDA GPU 序號 | 整數 | `--device 0` | 設定 `s-gpu`(gpu_device) + doctor `d-device` | ✅ | ⬜ |

## I. 官方食譜其他生成旗標(3)

| ID | 參數 | 功能 | 可填選項 | 例子 | UI 位置 | 整合 | 確認 |
|---|---|---|---|---|---|---|---|
| I1 | `--guides <list.txt>` | 每行一條 guide → 各出一支 | 文字檔(每行 guide 影片路徑) | `--guides list.txt -o out\ --name %counter%` | 生成(guides 批次)→ `slot-guides` | ✅ | ⬜ |
| I2 | `--upscaler <spec[:mods]>` ⚠ | RelayVSR/SeedVR2 放大 | `relayvsr` `seedvr2-7b` + `:x2 :vae= :quant=auto\|int8\|bf16 :seed= :detail= :interval= :color-fix=lab\|wavelet\|adain\|off :batch= :overlap= :tile= :tile-overlap= :noise=` | `--upscaler seedvr2-7b:quant=bf16` | 生成(放大模式)→ `u-model/u-mods/u-vram` | ✅⚠ | ⬜ |
| I3 | `--request <file>` ⚠ | 潜空間請求→latent 輸出 | `request.safetensors` | `--request req.safetensors -o lat.safetensors` | 生成(request 模式)→ `slot-req_file/r-outname/r-ditq/r-textq` | ✅⚠ | ⬜ |

## J. 子命令參數(4 組)

| ID | 命令/參數 | 功能 | 可填選項 | 例子 | UI 位置 | 整合 | 確認 |
|---|---|---|---|---|---|---|---|
| J1 | `tela refmod --ref[:size] -o name` + `--label --concept --description --retention --dtype --max-seconds --frames --size --mask` | 編譯 RefMod 模組 | retention `high/balanced/…`;dtype;max-seconds;frames;size | `tela refmod --ref a.png:0.92mp -o mychar --retention high` | 素材頁(編譯表單 `rm-*` + `slot-rm_refs/rm_mask`)+ 命令預覽 | ✅ | ⬜ |
| J2 | `tela quantize --in -o --format` + `--act-scales --hessians --hadamard --lora-bake` | 權重量化 | format `int4/nvfp4`;hadamard on/off | `tela quantize --in bf16.safetensors -o int4.safetensors --format int4` | 系統頁量化卡(`q-*`)+ 命令預覽 | ✅ | ⬜ |
| J3 | `tela serve --listen/--port --checkpoint --preset --quant --lora --crf --pix-fmt --api-key/--api-key-file/TELA_API_KEY` | 常駐 OpenAI 兼容伺服器 | `--listen 127.0.0.1:8765`;`--api-key-file` ⚠(v0.5.18 走環境變數) | `tela serve --checkpoint x.safetensors --listen 127.0.0.1:8765` | serve 頁(`sv-*`)+ 命令預覽 + 啟停/日誌 | ✅ | ⬜ |
| J4 | `tela doctor --json [--device] [--models]` | 環境體檢 | device 序號;models 目錄 | `tela doctor --json` | 系統頁 doctor 卡(`d-device/d-models`) | ✅ | ⬜ |

## K. 環境變數(10 個影響生成)

| ID | 變數 | 功能 | 選項/例子 | UI 位置 | 整合 | 確認 |
|---|---|---|---|---|---|---|
| K1 | `TELA_MODELS` | 模型主根 | 路徑 | 設定 `s-models`(啟動時注入) | ✅ | ⬜ |
| K2 | `COMFYUI_MODELS` | ComfyUI 唯讀回退根 | 路徑 / `off` | 同上(雙根注入) | ✅ | ⬜ |
| K3 | `TELA_OUTPUT_DIR` | 預設輸出資料夾 | 路徑 | 設定 `s-odir` | ✅ | ⬜ |
| K4 | `TELA_OUTPUT_NAME` | 預設檔名模板 | 模板字串 | 設定 `s-oname` | ✅ | ⬜ |
| K5 | `TELA_CRF` / `TELA_OVERWRITE` | 預設 CRF / 覆蓋行為 | 0–51 / `1` | 設定 `s-crf/s-ow` | ✅ | ⬜ |
| K6 | `TELA_VRAM_BUDGET` / `TELA_GPU_LIMIT` | 預設 VRAM 上限 / GPU 節流 | `6gb` / `70` | 設定 `s-vram/s-gpulimit` | ✅ | ⬜ |
| K7 | `TELA_PRELOAD_CODECS` | 常駐編碼器到 RAM | `1/true/on` | 生成 `f-pc`(旗標級) | 🔶 設定頁無全域預設欄 | ⬜ |
| K8 | `TELA_API_KEY` | serve API key | 字串 | serve 頁 `sv-key`(注入環境) | ✅ | ⬜ |
| K9 | `TELA_CACHE` / `TELA_PREVIEW_PROTO` | 量化快取根 / 強制預覽協定 | 路徑 / `auto\|kitty\|ansi` | 未暴露(低需求) | 🔶 | ⬜ |
| K10 | `H3_HOST_RAM_MB` / `H3_HOST_PIN_LIMIT_MB` / `H3_CODEC_FFMPEG` / `H3_DATA` | 測試用覆蓋 | MiB / 路徑 | 未暴露(測試用,低需求) | 🔶 | ⬜ |

---

## 待補清單(一個個來的執行隊列)

| 順序 | ID | 缺口 | 動作 |
|---|---|---|---|
| 1 | **B3** | `--ref :w<scope>` 無 UI 輸入 | 在參考 chip 加 `:w` 輸入框(組建器 `extra` 已支援,只改前端) |
| 2 | **B5** | `--audio :start-end` 修剪無 UI 輸入 | 音檔槽加 start/end 欄(⚠ 新引擎,先做 UI+預覽) |
| 3 | K7 | `TELA_PRELOAD_CODECS` 設定頁全域欄 | 小改 config+settings |
| 4 | K9/K10 | 低需求環境變數 | 可選,或只做文件說明 |

## 更新紀錄

- **2026-12-10 v1.0**:建立追蹤表;盤點結果 93/96 已整合,3 項 UI 缺口列入隊列;你已確認 0/96。
- **2026-12-14 v1.1**:引擎升級 0.5.20,讀出官方 flags 補 **E12 `--controlnet` / E13 `--control`**(結構控制 ControlNet-Union,支援 Depth/Pose/Canny)。整合:engine.py `_controlnet_flags` 接在 `_mask_flags` 後(video/image/swap 三個 builder)+ `validate_params` 守衛 + `scan_models` 掃 `model_patches`(`controlnets`)+ 生成頁「結構控制」group(`f-cn-model`/`slot-control`/`f-cn-strength|start|end`)+ 下載目錄兩張 ControlNet-Union 卡 + MCP `GEN_VIDEO_SCHEMA` 四欄。另新增工具台 **🕳 視頻轉深度**(`kietela/depth.py`,純 CPU Depth-Anything → 近白遠黑灰階 mp4 → 輸出可直接 `--control`;kind=`depth`、`tests/_smoke_depth.py` 28 斷言通過)。實測:官方 depth 素材 243 幀 1312×736 dit=int8 出片成功(135s / peak 17.5GB)。
