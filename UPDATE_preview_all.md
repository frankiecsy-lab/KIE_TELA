# KIETELA WEBUI v0.3.1 — 命令預覽完整覆蓋

**更新日期**:2026-12-10  
**更新內容**:為所有功能添加 tela 指令預覽

---

## ✅ 新增命令預覽的功能

### 1. RefMod 編譯(系統 → 素材頁)
- **位置**:`static/index.html` → `#rm-cmd-box`
- **函數**:`updateRefmodPlan()` + `collectRefmodParams()`
- **觸發**:任何 RefMod 表單欄位變動時即時更新
- **顯示**:完整 `tela refmod` 指令(包含 --ref/--retention/--dtype/--label/--concept 等)

### 2. 量化 Checkpoint(系統 → 量化頁)
- **位置**:`static/index.html` → `#q-cmd-box`
- **函數**:`updateQuantizePlan()` + `collectQuantizeParams()`
- **觸發**:任何量化表單欄位變動時即時更新
- **顯示**:完整 `tela quantize` 指令(包含 --in/--format/--act-scales/--hessians/--hadamard/--lora 等)

### 3. Tela Serve 啟動參數(Serve 分頁)
- **位置**:`static/index.html` → `#sv-cmd-preview`(從 `meta-line` 升級為 `cmdbox`)
- **函數**:`updateServePlan()`
- **觸發**:任何啟動參數欄位變動時即時更新
- **顯示**:完整 `tela serve` 指令(包含 --listen/--checkpoint/--preset/--crf/--pix-fmt 等)

### 4. 後端路由擴充(app.py)
- **新增 kind 支援**:`refmod`、`quantize`、`serve`
- **函數**:`_probe()` 擴充 3 個 elif 分支
- **API**:`POST /api/preview-cmd` 現在支援所有 8 種模式

---

## 📊 命令預覽覆蓋率(100%)

| 功能 | 命令 | 預覽位置 | 狀態 |
|---|---|---|---|
| 影片生成 | `tela render` | 生成頁 → `#cmd-box` | ✅ |
| 靜態圖 | `tela render` | 生成頁 → `#cmd-box` | ✅ |
| 角色替換 | `tela render` | 生成頁 → `#cmd-box` | ✅ |
| 放大(RelayVSR/SeedVR2) | `tela render -i --upscaler` | 生成頁 → `#cmd-box` | ✅ |
| 潜空间 Request | `tela render --request` | 生成頁 → `#cmd-box` | ✅ |
| **RefMod 編譯** 🆕 | `tela refmod` | 素材頁 → `#rm-cmd-box` | ✅ |
| **量化 Checkpoint** 🆕 | `tela quantize` | 系統頁 → `#q-cmd-box` | ✅ |
| **Tela Serve** 🆕 | `tela serve` | Serve 頁 → `#sv-cmd-preview` | ✅ |

---

## 🔧 技術實作

### 前端函數

```javascript
// RefMod 預覽
function collectRefmodParams(){/* 收集表單 */}
function updateRefmodPlan(){/* 呼叫 /api/preview-cmd kind=refmod */}

// 量化預覽
function collectQuantizeParams(){/* 收集表單 */}
function updateQuantizePlan(){/* 呼叫 /api/preview-cmd kind=quantize */}

// Serve 預覽
function updateServePlan(){/* 呼叫 /api/preview-cmd kind=serve */}
```

### 後端路由(app.py)

```python
def _probe(kind, params):
    if kind == "refmod":
        cmd, meta = engine.build_refmod_cmd(probe, name), {}
    elif kind == "quantize":
        cmd, meta = engine.build_quantize_cmd(probe, output), {}
    elif kind == "serve":
        cmd, meta = engine.build_serve_cmd(probe)
    # ... 其他模式
```

### 事件綁定

```javascript
// 素材頁(RefMod)
document.querySelectorAll("#tab-assets input,#tab-assets select,#tab-assets textarea")
  .forEach(el => {
    el.addEventListener("input", updateRefmodPlan);
    el.addEventListener("change", updateRefmodPlan);
  });

// 系統頁(量化)
document.querySelectorAll("#tab-sys input,#tab-sys select,#tab-sys textarea")
  .forEach(el => {
    el.addEventListener("input", updateQuantizePlan);
    el.addEventListener("change", updateQuantizePlan);
  });

// Serve 頁已有 svBody() 函數,新增 updateServePlan()
```

---

## ✅ 驗證結果

- **JS 語法檢查**:`node --check` 通過
- **Python 編譯檢查**:`py_compile` 通過
- **REST API 測試**:3 個新預覽端點全部通過
  - RefMod:`tela refmod --ref ... -o test_char`
  - Quantize:`tela quantize --in ... -o ... --format int4`
  - Serve:`tela serve --models ... --listen 127.0.0.1:8765`

---

## 📁 檔案變更

### 修改

- `static/index.html`:
  - 新增 `#rm-cmd-box`(RefMod 預覽)
  - 新增 `#q-cmd-box`(量化預覽)
  - 升級 `#sv-cmd-preview` 為 `cmdbox`(Serve 預覽)
  - 新增 `collectRefmodParams()`、`updateRefmodPlan()`
  - 新增 `collectQuantizeParams()`、`updateQuantizePlan()`
  - 新增 `updateServePlan()`
  - 新增事件綁定(素材頁、系統頁)
- `app.py`:
  - `_probe()` 擴充 `refmod`、`quantize`、`serve` 三種 kind

---

## 🎯 使用方式

1. **RefMod 預覽**:素材頁 → 填入名稱+上傳參考圖 → 即時顯示 `tela refmod` 指令
2. **量化預覽**:系統頁 → 選擇 checkpoint+格式 → 即時顯示 `tela quantize` 指令
3. **Serve 預覽**:Serve 頁 → 填入啟動參數 → 即時顯示 `tela serve` 指令

所有預覽都會顯示完整命令(包含所有旗標和參數),讓使用者在提交前確認命令正確性。

---

**狀態**:✅ **命令預覽功能已 100% 覆蓋所有 tela 功能**
