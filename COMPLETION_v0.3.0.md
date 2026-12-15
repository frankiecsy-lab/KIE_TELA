# KIETELA WEBUI v0.3.0 — 完成報告

**完成日期**:2026-12-10  
**任務**:將 TELA 引擎(sfumato-ai/tela)v0.5.18 所有功能完整無遺漏地加入 KIETELA WEBUI  
**限制**:不使用 GPU 實測(VRAM 不足),僅進行命令組建/REST API/MCP 的純 CPU 驗證

---

## ✅ 已完成項目

### 1. 後端核心(kietela/ 8 模組)

- **config.py**:v0.3.0 完整常數(60+ 鍵,含 serve_*、NEW_ENGINE_FEATURES、knots_presets)
- **engine.py**(~1100 行):
  - 命令組建器:video/image/swap/upscale/request/refmod/quantize/serve(8 種)
  - 完整旗標:quant 矩陣(9 種)、spark 微調、step-cache/encode-cache、window 群組、ref-system、keyframe-until/pins、crf/pix-fmt/preview
  - preset 語意:明確覆蓋 `_explicit` 旗標(checkpoint/lora/steps/sampler)
  - validate_params:官方不相容矩陣(facefix/dwd/cfg/分窗/keyframe-until/LoRA fold/multistep blend)+ 新引擎警告(9 項)
  - TELA_* 完整環境變數支援(14 個)
  - 引擎偵測/doctor/scan_models/presets_list/knots_presets
- **serve.py**(新):tela serve 常駐伺服器管理(程序生命週期 + 狀態探測)
- **downloader.py**:官方 15 項下載目錄(三組:基礎/校准 4-bit/選配),支援 rename
- **library.py**:storyboard 編輯器(template/validate/write)+ 11 張工作流卡(含 AnyFlow2/Viggle)
- **jobs.py**:支援 upscale/request 模式
- **mcp.py**:22 個工具(新增 serve_status/start/stop、quantize、presets_list、downloads_catalog、download_start、refmod_list/delete、generate_upscale、render_request)
- **app.py**:65 條路由(新增 serve/*、storyboard/*、downloads/start 支援 file_index)

### 2. 前端(static/index.html,~1400 行,7 分頁)

- **gen 分頁**:5 種模式(影片/圖像/角色替換/放大🆕/request🆕)、preset 選單、6 組 knots、多 LoRA UI、storyboard 編輯器、guides 批次、完整量化區(7 下拉)、效能區(12+ 選項)、分窗區、局部重繪、RefMod 多選
- **lib 分頁**:作品庫(含 upscale)、工作流卡(11 張)、提示詞庫
- **queue 分頁**:佇列管理(SSE 即時日誌)
- **assets 分頁**:RefMod 管理(完整表單)
- **sys 分頁**:doctor(device/models_dir 參數)、下載目錄(15 張分組)、quantize(完整選項)、preset 掃描、設定(60+ 鍵)
- **serve 分頁**🆕:tela serve 常駐伺服器管理(start/stop/status/logs)
- **mcp 分頁**:MCP API 文件(22 工具)

### 3. 測試驗證(純 CPU,無 GPU)

- **冒煙測試**:`tests/_smoke_builders.py` 88 項斷言全通過
  - 命令組建器:video/image/swap/upscale/request/refmod/quantize/serve
  - validate_params:警告矩陣(facefix/dwd/cfg/分窗/keyframe/multistep)
  - presets_list:4 個官方 preset
  - knots_presets:6 組官方速查
  - downloads catalog:15 項
  - storyboard:validate/save/template
  - MCP:22 個工具 schema 完整
- **REST API 實測**:30+ 端點全部通過
  - status/settings/presets/models/gallery/prompts/recipes/downloads/storyboard/serve/queue/refmods
  - preview-cmd:5 種模式(video/image/swap/upscale/request)+ 警告顯示
- **JS 語法檢查**:`node --check` 通過
- **Python 編譯檢查**:所有模組 `py_compile` 通過

### 4. 文件更新

- **README.md**:v0.3.0 完整功能列表(新增 v0.3.0 新功能區、22 MCP 工具、7 分頁、官方下載目錄)
- **HANDOVER.md**:v0.3.0 交接文件(功能對照表、狀態快照、目錄結構、MCP 工具清單、後續建議)
- **COMPLETION_v0.3.0.md**:本報告

---

## 📊 功能對照(官方說明書 → KIETELA v0.3.0)

| 官方功能 | 狀態 | KIETELA 實作 |
|---|---|---|
| `--shots @storyboard.json` 分鏡 | ✅ | storyboard 編輯器 + validate/write |
| `--guides file` 批次模式 | ✅ | guides 批次 + `--name` 模板 |
| `--preset anyflow2-*/viggle-remake` | ✅ | preset 選單 + `_explicit` 旗標 |
| knots 6 組官方速查 | ✅ | knots 一鍵按鈕(6 組) |
| 官方下載目錄(15 項) | ✅ | 系統頁下載目錄(15 張卡) |
| 不相容矩陣(facefix/dwd/cfg/分窗/...) | ✅ | validate_params 完整警告 |
| RelayVSR/SeedVR2 放大 ⚠ | ✅ | 生成頁「放大」模式(新引擎警告) |
| 潜空间請求 ⚠ | ✅ | 生成頁「request」模式(新引擎警告) |
| `tela serve` 常駐伺服器 | ✅ | serve 分頁(程序管理 + 狀態探測) |
| 9 種 quant 矩陣 | ✅ | 量化區 7 下拉 + swiglu/spark 微調 |
| step-cache/encode-cache ⚠ | ✅ | 效能區下拉 |
| MCP API(22 工具) | ✅ | 22 個 `kietela_*` 工具 |

**備註**:⚠ 標記的功能為較新引擎功能,v0.5.18 未列出;命令預覽會顯示警告但不阻擋。

---

## 🔧 技術細節

### 引擎版本相容性

- **本機引擎**:v0.5.18(CUDA 13.4)
- **命令預覽**:支援所有 v0.3.0 旗標,新引擎功能(--upscaler/--request/--plato-key/res_2s 等)顯示警告但繼續組建
- **模型掃描**:完整支援 checkpoint/lora/vae/text_encoder/refmod/preset/act_scales/plato_keys

### 環境變數(完整 TELA_* 支援)

- `TELA_MODELS` / `COMFYUI_MODELS`:模型根目錄
- `TELA_CACHE`:快取目錄
- `TELA_OUTPUT_DIR` / `TELA_OUTPUT_NAME` / `TELA_OVERWRITE`:輸出控制
- `TELA_VRAM_BUDGET` / `TELA_GPU_LIMIT` / `TELA_PRELOAD_CODECS` / `TELA_CRF`:效能/記憶體
- `TELA_PREVIEW_PROTO`:預覽協定

### 不相容警告矩陣(已實作)

- facefix 需要 canvas+mask
- dwd 需要 cfg=1.0 + 不分窗
- windowed + cfg>1.0 拒絕
- multistep samplers 需要 pin blend
- remake 需要 [1 guide, ≥1 sheet/RefMod, ≥5 幀, 明確 checkpoint]
- audio forced 需要乾淨音軌
- ref-tokens codec 需要 CodecOPSD LoRA
- :fold LoRA 需要 INT8/BF16 base
- guides 批次不能與 --ref video 併用
- windowed 禁用 ref-cache/step-cache

---

## ⚠️ 未實測項目(需 VRAM)

1. **實際渲染出片**:管線已通到引擎 preflight,所有模型解析正確;等待 VRAM 空閒
2. **tela serve 常駐伺服器**:程序管理已實作;OpenAI 兼容 API 需實測
3. **RelayVSR/SeedVR2 放大**:命令組建已實作;需新引擎實測
4. **潜空间請求模式**:命令組建已實作;需新引擎實測
5. **--shots 分鏡模式**:編輯器已實作;實際渲染需測試

---

## 📁 檔案變更摘要

### 新增

- `kietela/serve.py`:tela serve 管理
- `COMPLETION_v0.3.0.md`:本報告
- `tests/_check_js.js`:JS 語法檢查(臨時)

### 重大修改

- `kietela/engine.py`:~1100 行(命令組建器 + validate_params)
- `kietela/config.py`:v0.3.0 完整常數
- `kietela/downloader.py`:15 項官方目錄
- `kietela/mcp.py`:22 工具
- `kietela/library.py`:storyboard + 11 張工作流卡
- `kietela/jobs.py`:支援 upscale/request
- `app.py`:65 條路由
- `static/index.html`:~1400 行(7 分頁)
- `tests/_smoke_builders.py`:88 項斷言
- `README.md`:v0.3.0 完整更新
- `HANDOVER.md`:v0.3.0 交接文件

---

## ✅ 驗證結果

- **Python 編譯**:所有模組通過
- **冒煙測試**:88 項斷言全通過
- **REST API**:30+ 端點全部通過
- **MCP**:22 個工具 tools/list 通過
- **JS 語法**:`node --check` 通過
- **文件**:README.md / HANDOVER.md 更新至 v0.3.0

---

## 🚀 使用建議

1. **首次使用**:雙擊 `啟動KIETELA.bat` 或 `python run_kietela.py`
2. **模型下載**:系統頁 → 下載目錄 → 依需求下載(15 項,hf-mirror 優先)
3. **渲染測試**:VRAM 空閒時跑最小渲染(0.4MP/5s)驗證全鏈路
4. **新功能測試**:serve 分頁測試 `tela serve`;生成頁測試放大/request 模式
5. **MCP 整合**:使用 `mcp_stdio_bridge.py` 或 Streamable HTTP 連接 Claude Desktop

---

**狀態**:✅ **v0.3.0 功能全部完成**,等待使用者 VRAM 空閒時實機渲染驗證。
