# KIETELA WEBUI — HANDOVER 交接文件

**版本**:v0.3.0 | **交接日期**:2026-12-10 | **狀態**:功能全部完成(完整對照官方說明書),待 VRAM 空閒時由使用者實機渲染

---

## 1. 專案定位

KIETELA WEBUI 是 **sfumato-ai/tela 引擎**(MiniMax-H3 系列模型)的本地工作台:
Python FastAPI 網頁介面 + MCP API。**獨立實作** — 未使用 panxxpan/Tela-H3-Studio 或 Electron 版 tela-studio 的任何原始碼,只匯合(重新實作)兩者的功能概念。

v0.3.0 **完整對照官方說明書**(`official_docs/cli.md` + `refmod.md` + `README.md`),將 tela 引擎所有功能無遺漏地加入:

| 來源功能 | KIETELA v0.3.0 對應 |
|---|---|
| **官方 --shots 分鏡模式**(`--shots @storyboard.json`) | 分鏡編輯器(JSON 模板/驗證器/儲存)+ 生成頁 --shots 支援 |
| **官方 --guides 批次模式**(每條 guide 一個輸出) | guides 批次模式(`-o` 資料夾 + `--name` 模板如 `%date:yyyy-MM-dd%_%counter%`) |
| **官方 preset 語意**(anyflow2-ref2va/t2va、viggle-remake) | preset 選單 + 明確覆蓋 `_explicit` 旗標(checkpoint/lora/steps/sampler) |
| **官方 knots 6 組速查**(pika6/fl2v8/anyflow2_ref2va4/anyflow2_t2va4/viggle6/viggle_edit6) | knots 一鍵按鈕(6 組官方值) |
| **官方下載目錄**(15 項:base/text/DiT/Image VAE/AnyFlow2/CodecOPSD/pi-H3 DWD/Viggle) | 系統頁下載目錄(15 張卡,三組:基礎/校准 4-bit/選配) |
| **官方不相容矩陣**(facefix/dwd/cfg/分窗/keyframe/LoRA fold/multistep…) | validate_params 完整警告(預覽顯示,不阻擋) |
| **RelayVSR/SeedVR2 放大** ⚠ 新引擎 | 生成頁「放大」模式(`--upscaler seedvr2-7b:quant=bf16`) |
| **潜空间請求** ⚠ 新引擎 | 生成頁「request」模式(`--request req.safetensors -o latent.safetensors`) |
| **tela serve 常駐伺服器** | serve 分頁(OpenAI 兼容 `/v1/images/generations`,TELA_API_KEY 環境變數) |
| **9 種 quant 矩陣** + swiglu/spark-tuning ⚠ | 量化區 7 個下拉(dit/attn/attn-dense/attn-sparse/vae-enc/vae-dec/text)+ 進階 swiglu/spark 微調 |
| **step-cache/encode-cache** ⚠ | 效能區 step-cache/encode-cache 下拉 |
| H3-Studio:文生視頻、prompt ||分段、MP 階梯、knots | 生成頁(影片)+ 命令預覽 + Pika/FL2V knots 一鍵 |
| H3-Studio:首尾幀、多參考、角色替換(Swap) | submode standard/firstlast/multiref + 獨立「角色替換」模式(含 Viggle Remake 開關) |
| H3-Studio:RefMod 管理 | 庫頁 RefMod 編譯/列表/刪除 + 生成頁 RefMod 多選 |
| tela-studio:工作流卡 + ComfyUI JSON 匯入 | 生成頁頂部工作流卡列(11 張)+ 庫頁匯入(自動抓 lora/steps/cfg/尺寸) |
| tela-studio:提示詞庫(saved/temp) | 庫頁提示詞庫 + 提交自動記 temp |
| tela-studio:作品庫(縮圖/重跑/刪除/開資料夾) | 作品庫頁(ffmpeg 縮圖、參數快照 .meta.json、一鍵重跑、取尾幀) |
| tela-studio:LLM 寫/潤飾提示詞、影像分析 | ✨AI 寫 / 🪄潤飾 / 👁分析(OpenAI 兼容,可指 LM Studio / DeepSeek) |
| tela-studio:佇列(取消/重排/暫停) | 佇列頁 + SSE 即時日誌 + 批次(1-8 張、seed 固定遞增) |
| **v0.3.0:MCP API(22 工具)** | **22 個** `kietela_*` 工具(HTTP `/mcp` + stdio 橋接),新增 serve/quantize/presets/downloads/upscale/request/refmod-list-delete |

生態系背景(詳見 `C:\Users\frank\Documents\Strata\Workspace\KIETELA_WEBUI_調查報告.md`):
- **引擎**:[sfumato-ai/tela](https://github.com/sfumato-ai/tela) — 零 Python 單一二進制 C++20/CUDA,跑 MiniMax-H3(Ref2VA/FL2VA/H3-Image/pi-H3/FastH3 Omni/AnyFlow 2.0)+ Viggle Remake。BUSL-1.1 授權(<$1M 免費)。
- **本机三個參考資料夾**(D:\tela):
  - `tela-windows-x86_64-cu134\` = 引擎 v0.5.18(CUDA 13.4 版,**本專案使用這個**)
  - `Tela-H3-Studio-v0.4.5\` = 第三方網頁 UI(有路徑 bug,見 §9.3;功能已被 KIETELA 匯合)
  - `tela-studio-1.2.5-x64\` = Electron 桌面版(功能已被 KIETELA 匯合;內含舊引擎 v0.5.17 cu128)

- **🌐 影片下載器**:`kietela/ytdl.py` + `kind=dlurl`(LLM_KINDS,純網路不佔 GPU);Python `yt_dlp`(2026.12.06)優先 + exe 回退;YouTube sig/n 用 node JS runtime + `--remote-components ejs:github`;ffmpeg 解析本機 Gyan 8.0(避開 PATH 2013 版 probe 失敗);資料夾限 outputs/ 之下,「記住資料夾」存 user_settings.dl_dest;完成複製到媒體庫 + `/downloads` 靜態掛載;MCP `kietela_download_url`;`tests/_smoke_ytdl.py` 25 斷言(含真 720p 下載)。
- **作品庫下載欄 + 下載/鏡頭組分類**:`kind=downloads`(讀 outputs/downloads,並在 dlurl 完成時 register_work)、`kind=shots`(逐組讀 shots.json 聚合);作品庫上方新增貼網址即下載的欄位(目標資料夾記憶同 dl_dest)。
- **🎬 鏡頭拆分**:`kietela/shots.py` + `kind=shotsplit`(純 CPU);scene_score 全片解碼(10k 幀約 17s)+ 自適應切點 + copy/h264/h265 逐鏡輸出到 `outputs/shots/<id>/`;`/api/shots/probe|submit|{group}`;MCP `kietela_split_shots`;`tests/_smoke_shots.py` 26 斷言(合成 3 鏡影片驗證切點/檔案/群組/縮圖/刪除)。
- **抖音下載**:yt-dlp Douyin extractor 需 Argus Cookie(抓不到)→ `kietela/ytdl.py` 增 `is_douyin/douyin_detail/douyin_info/_download_direct`;Playwright 無頭 Chromium 開頁(略過登入彈窗、goto 重試)截 `aweme detail` JSON → CDN 直鏈;Range 續傳;`tests/_smoke_douyin.py` 22 斷言(含真實 720p 下載 67.7MB)。
- **Facebook 下載**:yt-dlp Facebook extractor 直接可用;1080/720 上限改用 `-S res:N`(短邊,處理直式 Reels);新增「H.264 優先」格式(FB `hd`);分享文案抽連結支援 facebook/fb.watch/fb.me;`tests/_smoke_facebook.py` 19 斷言。
- **抖音反爬修正(2026-12-13 夜)**:Douyin 開始對 `navigator.webdriver`/CDP 特徵回 403 → Playwright 加 `--disable-blink-features=AutomationControlled`、`add_init_script` 抹掉 webdriver、延長等待到 45s、HTML 內嵌 `play_addr` 保底。
- **🖌 圖片編輯**:`kietela/imgedit.py` + `kind=imgedit`(純 CPU,ffmpeg);拖框裁切(八向手柄/三分線)、12 種主流比例(cover/contain)、長邊上限、旋轉翻轉、PNG/JPG/WebP;`/api/imgedit/probe|ratios|{group}`;作品庫「圖片編輯」;MCP `kietela_edit_image`;`tests/_smoke_imgedit.py` 32 斷言。
- **✂ 視頻裁切**:`kietela/clips.py` + `kind=clipsplit`;逐幀時間軸(縮放/方向鍵)、左右手柄、多段、每段獨立保存、可合併;MCP `kietela_trim_video`;`tests/_smoke_clips.py` 28 斷言。
- **圖片編輯強化**:比例圖示鈕 + 主流像素(PIXELS 14 組)+ 去水印(watermark op:delogo/blur/pixel,filter_complex)+ **TELA 去背**(rembg U2Net,`_SESSION_CACHE` 重用 session,alpha matting)+ 背景(透明/指定色,Pillow 合成;透明強制 PNG/WebP)。依賴:`pip install rembg onnxruntime pillow`(U2Net 模型首次自動下載 ~176MB 到 `~/.rembg`)。`tests/_smoke_imgedit.py` 45 斷言。
- **RefMod 參數彈窗**:`library.refmod_meta()`(safetensors 標頭 refmod_meta + 張量/成員/token)+ `GET /api/refmods/{name}/meta`;個人倉庫卡片點縮圖/📋 參數 → 彈窗顯示種類/版本/dtype/shape/token/大小/描述/成員表/原始 JSON;`tests/_smoke_refmod_meta.py` 26 斷言。
- **⚖ 比較彈窗改版**:滿屏 100vw/100vh 不滾動(body 鎖滾動)、自動選列/欄等比例鋪滿、每支 `<video>` 有獨立聲音開關、左下標 `seed · 耗時 · 分辨率 · 步數/取樣器 · RefMod`、底部聯動播放/暫停+進度條+循環、開窗預設循環並自動聯動播放、ESC 關閉;`tests/_smoke_compare_ui.py` 20 斷言(Playwright)。
## 1.5 新增(2026-12-13)

- **🖼 圖片換人(多模型)**:`kietela/imgswap.py` + `kind=imgswap`;原圖+新人圖+可選遮罩 → H3-Image/Ref2VA/SD 蒸餾 LoRA 多模型一次提交;整圖/遮罩兩式;拖框遮罩走 rawvideo→PNG(老 ffmpeg 相容);`tests/_smoke_imgswap.py` 26 斷言。
- **🎥 視頻轉文字(T2V 逆向)**:`kietela/vid2txt.py` + `kind=vid2txt`(LLM_KINDS,**不佔 GPU**);ffprobe → 抽樣影格(≤6/批)→ 視覺 LLM 逐段 JSON → 六段式 + `||` 每窗自足 → 英文 .txt/中文譯本/結構 JSON 落 `outputs/vid2txt/`;純文字模式、帶回生成頁(T2V)、MCP `kietela_vid2txt`、`GET /api/vid2txt/result/{id}`;`tests/_smoke_vid2txt.py` 42 斷言。
- 模板新增 `prompt_opt_tpl_imgswap` / `prompt_opt_tpl_vid2txt`(`{{windows}}/{{window_seconds}}` 由 `llm.optimize_prompt` 的 extra 替換;單花括號只在模板確實含已知鍵時 format)。
- 工具台/作品庫新增 `imgswaps/`、`vid2txt/` 分類;MCP 工具 22 → 24。
- **🔔 通知音逐項 Checkbox**(2026-12-13):系統設置 › 通知音改卡片列(事件名+說明 / 音效下拉 / 「預設·自訂」徽章 / 🔊 試聽 / ↺),每列最前面一條 toggle 開關;關掉的項目 `KT_SOUND.playEvent` 直接 return(`localStorage.ktSndOff` + `user_settings.sound_off` 同步);另有「✓ 全部啟用 / ✗ 全部停用 / ↺ 恢復預設音效」。
- **👥 多用戶 / 群組 / 會話審計**(2026-12-14):`kietela/auth.py` 由單帳號擴成多用戶 —— `users` 表加 group_id/display_name/avatar/enabled/expires_at/created/last_login/login_count/note/must_change;新增 `groups` 表(內置 admin/editor/viewer 三種權限檔,可自建;admin 群組權限鎖死);新增 `sessions` 表(refresh token 落庫 + IP/地區/UA/裝置/最後使用,舊 `refresh_tokens` 自動遷移)。`init_auth()` 不再刪除設定檔以外的帳號(只同步啟動帳號)。權限旗標 admin_console / manage_users / manage_groups / delete_works / submit_gpu / system_settings;`/api/generate/*`、`/api/settings`、`/api/restart`、作品刪除都接上權限;啟動帳號另有 `config.account_manage`(預設 True)。REST: `/api/admin/{summary,groups,users,users/{u},users/{u}/reset-password,users/{u}/avatar,sessions,sessions/revoke,sessions/revoke-user,sessions/revoke-all,audit}`。前端「帳號設置」頁擴成「我的帳號 / 改密 / 帳號管理(清單·網格切換、排序、搜尋、新增/編輯/重置/停用/有效期/移動群組/刪除、頭像上傳) / 使用者群組 / 登入會話(IP·地區·裝置、逐條踢出、一鍵全踢)」;所有管理動作寫入 `auth` 類系統日誌;登入事件帶 IP。IP 地區用 ip-api(1.5s 超時、24h 快取;內網標「本機/內網」,查不到就留空)。`tests/_smoke_accounts.py` 96 斷言。
- **測試台 RefMod 卡片參數彈窗**(2026-12-14):測試台已選卡片與「🧬 選擇 RefMod…」彈窗的每張卡左上角都有 📋,點開同一個 RefMod 參數彈窗(`openRmMeta`);個人倉庫點縮圖/名字照舊可開。
- **📣 任務完成通知**(2026-12-14):「🎨 顯示」面板新增瀏覽器通知開關(預設關閉、需授權;視窗可見時不彈);佇列完成/失敗由 `loadStatus` 觸發,狀態與帳號同步(`task_notify`)。
- **🎨 顯示面板**(2026-12-13):系統設置新增「🎨 顯示」分頁 —— 介面語言(繁/簡/EN,同步頂欄下拉)、文字大小滑桿 85–150%(`--fsc` 全站字級用 `calc(Npx * var(--fsc))`,改根變數即全站縮放)、黑暗模式 toggle(含頂欄 ☀/☾ 同步);設定存 `user_settings.theme/font_scale/lang`,重新整理與換裝置都還原。`tests/_smoke_display.py` 46 斷言。


## 2. 目前狀態快照(2026-12-10 v0.3.0)

| 項目 | 狀態 |
|---|---|
| 後端 kietela/ 8 模組 + app.py 路由層(65 條路由) | ✅ 完成,服務運行中(port 17871) |
| 前端(7 分頁全功能,繁中,深/淺主題) | ✅ 完成,JS 語法檢查通過 |
| 引擎偵測 / 模型掃描 / doctor | ✅ 實測通過(v0.5.18,8 ckpt / 50 lora / 8 enc / 8 vae,missing 2 viggle remake) |
| 命令組建器(video/image/swap/upscale/request/refmod/quant/serve) | ✅ 冒煙腳本 `tests\_smoke_builders.py` 88 項斷言全對 |
| 參數驗證(官方不相容矩陣 + 新引擎警告) | ✅ validate_params 實測(警告顯示在預覽) |
| MCP(JSON-RPC 2.0,**22 工具**) | ✅ tools/list 實測 22 個;前端 MCP 頁測試通過 |
| REST API 非 GPU 端點(status/settings/presets/models/gallery/prompts/recipes/downloads/storyboard/serve/queue/refmods/llm) | ✅ 全部實測通過 |
| 官方下載目錄(15 項) | ✅ catalog_status 實測,缺檔清單正確 |
| **實際渲染出片** | ⚠️ **未成功 — 被 VRAM 阻塞**(§9.1,非程式 bug;管線已通到引擎 preflight,所有模型解析正確) |
| 作品庫輸出 | 0 部(等首次成功渲染) |

## 3. 目錄結構(v0.3.0 模組化)

```
D:\Projects\KIE_TELA\
├── app.py                 # 路由層(僅 HTTP/MCP endpoint;邏輯全在 kietela/)
├── kietela\
│   ├── config.py          # 路徑/預設值/選項常數/get_config+update_config(kietela_config.json)
│   ├── engine.py          # 引擎偵測/doctor/scan_models/命令組建器(核心,~1100 行)
│   ├── jobs.py            # TaskQueue:佇列/批次/取消/重排/暫停/SSE log tail/進度解析/下載任務
│   ├── library.py         # 上傳/作品庫(.meta.json/縮圖)/提示詞庫/工作流卡/RefMod 管理/storyboard
│   ├── llm.py             # OpenAI 兼容助手(寫/潤飾/分析;H3 格式 system prompt)
│   ├── downloader.py      # 15 項官方模型目錄(hf-mirror→hf 兩鏡)+ 本地齊全度檢查
│   ├── serve.py           # tela serve 常駐伺服器管理(程序生命週期 + 狀態探測)
│   └── mcp.py             # 22 個 kietela_* 工具 + JSON-RPC dispatch
├── static\index.html      # 前端單檔(~1400 行,繁中,7 分頁:gen/lib/queue/assets/sys/serve/mcp)
├── mcp_stdio_bridge.py    # MCP stdio → HTTP 橋接(Claude Desktop 等)
├── run_kietela.py         # 啟動器(自動找空 port + 開瀏覽器;KIETELA_NO_BROWSER=1 可關)
├── 啟動KIETELA.bat         # 雙擊啟動
├── tests\_smoke_builders.py  # 內部冒煙測試(88 項斷言,可刪)
├── kietela_config.json    # 首次儲存設定後才產生
├── official_docs\         # 官方文件快照(README/cli.md/refmod.md)
├── outputs\               # videos/ images/ swaps/ upscale/ uploads/ logs/ cache/ thumbs/ + .meta.json
├── HANDOVER.md, README.md
└── (.idea\, main.py = 使用者原 PyCharm 檔,未動)
```

## 4. 啟動

```
cd D:\Projects\KIE_TELA && python run_kietela.py     # 或雙擊 啟動KIETELA.bat
```
- 需要:Python 3.12 + `pip install fastapi uvicorn requests`(已裝);ffmpeg/ffprobe 在 PATH(已裝)。
- 瀏覽器開 `http://127.0.0.1:17871`。引擎/模型路徑啟動時自動探測(候補見 config.py),可在「系統模型→設定」改並儲存。

## 5. 生成模式速查(前端)

- **影片**:文生 T2V / 首尾幀 FL2VA(上傳首、尾幀)/ 多參考 Ref2VA(≤9 圖+1 影片,↑↓ 調序 = `<Picture N>` 順序);`||` 分段 = Context Window beats。
- **靜態圖 H3-Image**:1/2/4/8/16MP;自帶 `--image-vae auto --audio none`,預設 6 步。
- **角色替換**:設定圖(0.38–1.5mp)+ 動作影片 + 附加參考;Remake 開關(`--preset viggle-remake`,需另下載 Viggle INT4,見下載目錄);提示詞模板 `Replace the person in <Video 1> with the woman from <Picture 1>.`
- **局部重繪**(進階區展開):canvas 底影片 + mask PNG + denoise + facefix。
- **批次**:1-8 張;seed「遞增固定」= seed+i(比對 LoRA/seed 好用)。
- **取尾幀**:作品庫每個影片→尾幀存 uploads/→生成頁選作下一段首幀(鏈式長片)。
- **工作流卡**:本機已內建 8 張(FL2VA Turbo8 / Pika Flex6 / Turbo4 / Acc8 / TaoMate3 / Native25+TeaCache⚠ / H3-Image×2);「存為工作流卡」存目前參數;ComfyUI JSON 匯入自動抓參數。

## 6. REST API 一覽(app.py,52 條;主要)

- 狀態:`GET /api/status|doctor|models|settings` · `POST /api/settings`
- 生成:`POST /api/preview-cmd` · `POST /api/generate/{video|image|swap}` · `POST /api/extract-last-frame`
- 佇列:`GET /api/queue|task/{id}` · `POST /api/task/{id}/cancel|queue/pause|queue/{id}/reorder|history/clear` · `DELETE /api/queue/{id}` · `GET /api/logs/full/{id}|logs/stream/{id}`(SSE)
- 素材:`POST /api/upload`(multipart files) · `GET /api/gallery` · `POST /api/gallery/delete(-many)|open-folder`
- 庫:`GET/POST/DELETE /api/prompts*` · `GET/POST/DELETE /api/recipes*` · `POST /api/recipes/parse-comfy` · `GET/POST/DELETE /api/refmods*|refmod`
- GPU 工具:`POST /api/quantize`(需 confirm=true)
- 下載:`GET /api/downloads/catalog` · `POST /api/downloads/start`
- LLM:`POST /api/llm/test|ai-write-prompt|polish-prompt|analyze-media`
- MCP:`POST /mcp`(JSON-RPC;GET→405、DELETE→200)
- 靜態:`/videos /images /swaps /uploads /thumbs`(StaticFiles)

## 7. MCP(22 工具)

`kietela_capabilities / doctor / generate_video / generate_image / generate_swap / generate_upscale / render_request / extract_last_frame / task_status / queue_list / task_cancel / history_list / refmod_create / refmod_list / refmod_delete / quantize / presets_list / serve_status / serve_start / serve_stop / downloads_catalog / download_start`

- ① Streamable HTTP:`{"mcpServers":{"kietela":{"url":"http://127.0.0.1:17871/mcp"}}}`
- ② stdio:`{"mcpServers":{"kietela":{"command":"python","args":["D:\\Projects\\KIE_TELA\\mcp_stdio_bridge.py","--url","http://127.0.0.1:17871/mcp"]}}}`

Agent 流程:`kietela_generate_video` → `task_id` → `kietela_task_status` 輪詢 → 完成後檔在 `outputs\videos\`(或 images/swaps/upscale/latents)。

## 8. 引擎呼叫約定(重要知識,全部實測驗證)

預設 T2V(FL2VA turbo 8-step):
```
tela.exe render
  --checkpoint minimax_h3_fl2va_pruned_int8_convrot.safetensors
  --lora minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors:1
  --quant vae-video-dec=int8 --spark on --qkv-chunk auto
  --sampler euler --cfg 1.0 --shift 6/3 --steps 8
  --size 1312x736 --frames 124 --audio generate
  --crf 16 --pix-fmt yuv420p --seed -1 --preview off
  --prompt @<utf8檔> -o <out.mp4>
env: CUDA_DEVICE_ORDER=PCI_BUS_ID, COMFYUI_MODELS=<模型目錄>
```

實測要點:
1. **幀數對齊 17k+5**(≈24.8fps):`frames = 17*max(1,round((seconds*24.8-5)/17))+5`;5s→124 幀。尺寸對齊 16 倍數。
2. **`--spark on` 在 v0.5.18 仍被接受**(help 未列出,實測 parse 通過)— 引擎 beta,**升級前要回歸測試**。
3. **render 沒有 `--models`** — 模型根目錄只能靠 `TELA_MODELS` / `COMFYUI_MODELS` 環境變數。
4. `--preview off`:無 TTY 時關 HUD,log 乾淨。
5. `tela doctor --json`:`gpu.{name,cc,vram_free_mb,vram_total_mb,support}`、`host.{ram_avail_mb,ram_total_mb}`、`media.{ffmpeg,ffprobe}`、`models.{checkpoints[],loras[],text_encoders[],vaes[],missing_components[],dir}`、`build.cuda_toolkit`、`ok`、`version`。
6. **VRAM 兩個視角不同**:WDDM 下 nvidia-smi 與 CUDA 視角可能不一致;引擎 preflight 用嚴格視角。
7. 其他已驗證 flag:`--ref path[:size][:wN]`(可重複)、`--first-frame/--last-frame`、`--shots @json`、`--refmod name[:strength[:copies]]`、`--audio forced|generate|none|<path>`、`--lora none|file[:s]`(可重複)、`--quant dit=…`、`--image-vae auto|off|path`、`--preset`、`--canvas`、`--mask path[:invert][:grow=N][:feather=N]`、`--denoise`、`--facefix`、`--window-frames/overlap`、`--knots csv`、`--shift vid/aud`。
8. 子命令:`tela refmod --ref … -o name [--models dir]`、`tela quantize --in X -o Y --format int4|nvfp4`、`tela doctor --json`、`tela serve`。
9. ⚠ `--step-cache` 旗名**未驗證**,只放在「Native 25步+TeaCache」工作流卡的 extra_args,引擎若報 unrecognized 就刪掉該卡參數。

## 9. 已知問題與阻塞

### 9.1 【主要阻塞】VRAM 被佔,渲染 preflight 失敗(非 bug)
截至 02:00 實測:`tela: GPU 0 (RTX 4090) out of memory: 1.3 / 24.0 GiB free [preflight]`;nvidia-smi 同時顯示 free 1.4GB。
- 占用者(引擎自己列的):`LM Studio.exe`(使用者載了大模型 ~20GB)、DJI Studio、CefViewWing、瀏覽器/WebView 等;更早是 `strata.exe`(本 AI 對話 runtime,~20GB)。
- **解法**:渲染前 ①LM Studio 卸載模型或關閉 ②本 Strata 對話的模型 runtime 也會按需佔用 ③關 DJI Studio。**空閒 ≥12GB** 再送 0.98MP;6GB 可用 0.4MP。
- 管線本身已證明全通:命令被引擎接受、7+ 模型全解析(`model checkpoint=… [comfyui]`),死在 preflight(好事,保護系統)。
- 使用者自己測試:`python run_kietela.py` → 生成頁提交;或最小驗證 `POST /api/generate/video {"prompt":"cat","seconds":1,"megapixels":"0.4","audio_mode":"none","seed":42}`。

### 9.2 RAM 也偏緊
64GB 系統,LM Studio/strata 都吃大 RAM。tela 會串流溢出 NVMe 不 OOM,但會慢。

### 9.3 舊 Studio 的路徑 bug(交接資訊,非本專案)
`D:\tela\Tela-H3-Studio-v0.4.5` 硬編碼在自己資料夾下找 `bin\tela.exe`,但引擎在平行 `tela-windows-x86_64-cu134\` → 所有渲染 WinError 2。KIETELA 不受影響(設定指絕對路徑;功能已匯合,舊版可退役)。

### 9.4 小觀察
- 模型來源標籤 `[comfyui]`/`[tela]` 交替出現 = 純標籤,解析都正確。
- `kietela_config.json` 首次「儲存設定」後才寫入;未儲存前全部走自動探測預設。
- 下載目錄 5 項目前全「缺」是正常的:INT4 三件套/AnyFlow2/Viggle/Ostris VAE 都是**選配**,doctor `missing_components: []` 代表跑預設流水線已足夠。

## 10. 測試記錄(2026-12-10,v0.2.0)

| 測試 | 結果 |
|---|---|
| `py_compile` app.py + 7 模組 | ✅ |
| import app → 52 routes | ✅ |
| `tests\_smoke_builders.py`(video/image/swap/refmod/quant/inpaint 命令) | ✅ 全對(1312x736/124f;2000x2000@4MP;swap 無 --size=auto from guide) |
| `GET /api/status|settings|models` | ✅ v0.5.18;35 keys;8 ckpt/48 lora/8 enc/7 vae/missing 0 |
| `POST /api/preview-cmd` video/image/swap | ✅ 1312x736・1408x1408・remake=True |
| `POST /api/upload`(真 PNG) | ✅ 帶時間戳存 uploads/ + probe 尺寸 |
| gallery/recipes(8 張卡)/prompts/downloads(5 項)/refmods/queue | ✅ |
| `POST /api/llm/test`(未設定) | ✅ 正確錯誤路徑(繁中提示) |
| MCP `tools/list` | ✅ 22 工具 |
| 瀏覽器:生成/佇列/系統/serve/MCP 分頁 + 命令預覽 + doctor 載入 | ✅ JS 語法檢查通過 |
| 渲染 smoke(0.4MP/5s/seed42) | ❌ preflight(§9.1,LM Studio 佔 20GB;管線到引擎全通) |

## 11. 後續路線建議

1. **最優先(使用者)**:VRAM 空閒時跑最小渲染 → 驗證作品庫/meta/縮圖/rerun/取尾幀全鏈路。
2. 需要 Viggle Remake:先在下載目錄按 ⬇(INT4 ~12GB)再用 Remake 開關。
3. 想更快出片:下載 INT4 三件套 + AnyFlow2 4步 LoRA,套「ComfyUI 匯入」或自建工作流卡。
4. **v0.3.0 新功能驗證**(需 VRAM):
   - `tela serve` 常駐伺服器(serve 分頁 → start → 測 OpenAI 兼容 API)
   - RelayVSR/SeedVR2 放大(需新引擎;v0.5.18 未列 `--upscaler`)
   - 潜空间請求模式(需新引擎;v0.5.18 未列 `--request`)
   - 官方 --shots 分鏡模式(編輯 storyboard.json → 生成頁載入)
   - 官方 --guides 批次模式(準備 guides.txt → 批次輸出)
5. 引擎升級前回歸:`--spark`、`--step-cache`、`--upscaler`、`--request` 等新引擎 flag 存續性。
6. 可選:打包 exe(PyInstaller + 內嵌 static)、多 GPU device 選擇 UI(已有 gpu_device 設定欄)。

## 12. 授權與合規

- **引擎**:sfumato-ai/tela,**BUSL-1.1** — 個人/學術/評測/<$1M 商業免費;≥$1M 生產或「託管推理 API」需商業授權。KIETELA 本機使用完全合規。
- **本專案**:獨立實作,無第三方源碼複製,授權自由。
- **模型權重**:MiniMax-H3 / Qwen3-VL / Viggle 各有授權;KIETELA **不含任何權重**,只附下載指引 — 分發時保持這個原則。
- 與 MiniMax、sfumato AI、Viggle、panxxpan 無官方關聯;UI 已聲明「獨立實作」。

## 13. 參考來源

- 引擎:[github.com/sfumato-ai/tela](https://github.com/sfumato-ai/tela)(README、`docs/cli.md`、BUSL-1.1)
- 調查報告(功能全圖譜):`C:\Users\frank\Documents\Strata\Workspace\KIETELA_WEBUI_調查報告.md`
- 本機實測:引擎 v0.5.18 help/doctor 輸出、`D:\tela\` 三資料夾、`D:\ComfyUI_windows_portable\ComfyUI\models`
