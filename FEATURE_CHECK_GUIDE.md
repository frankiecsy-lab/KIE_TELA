# KIETELA WEBUI v0.3.1 — 模型檢查功能使用指南

**更新日期**:2026-12-10  
**新功能**:功能完整性檢查(確保所有功能可用)

---

## ✅ 新增功能

### 1. 後端 API(`/api/check-features`)

**函數**:`engine.check_feature_requirements()`

**檢查 14 個功能**:
1. 文生視頻(T2V)
2. 首尾幀生成
3. 多參考生成(Ref2VA)
4. 靜態圖(H3-Image)
5. 角色替換(Ref2VA 經典)
6. Viggle Remake
7. AnyFlow2 4步加速
8. RefMod 編譯
9. Checkpoint 量化
10. RelayVSR/SeedVR2 放大 ⚠
11. 潜空间 Request 模式 ⚠
12. Tela Serve 常駐伺服器
13. 分鏡模式(--shots)
14. 批次模式(--guides)

**回傳資料**:
```json
{
  "total_features": 14,
  "available_features": 10,
  "unavailable_features": 4,
  "coverage_percent": 71.4,
  "features": {
    "text_to_video": {
      "name": "文生視頻(T2V)",
      "required": ["FL2VA checkpoint", "Video VAE", "Text encoder"],
      "available": true,
      "details": {...}
    },
    ...
  },
  "models_summary": {
    "checkpoints": 8,
    "loras": 50,
    "vaes": 8,
    "text_encoders": 8,
    "refmods": 0,
    "presets": 4
  },
  "missing": ["remake_checkpoint(Viggle Remake): ..."]
}
```

### 2. 前端界面(系統頁)

**位置**:系統分頁 → 「功能完整性檢查」卡片

**使用方式**:
1. 點擊「🔍 檢查所有功能」按鈕
2. 等待檢查完成(約 1-2 秒)
3. 查看結果:
   - **功能覆蓋率**:百分比 + 顏色(綠 ≥80% / 黃 ≥60% / 紅 <60%)
   - **模型統計**:checkpoint/lora/vae/encoder/refmod/preset 數量
   - **缺少模型**:列出所有缺少的模型檔案
   - **功能清單**:每個功能的可用性(✓/✗)+ 需要條件 + 备注

---

## 📊 檢查邏輯

### 功能可用性判定

| 功能 | 判定條件 |
|---|---|
| **文生視頻** | FL2VA checkpoint + Video VAE + Text encoder |
| **首尾幀** | FL2VA checkpoint |
| **多參考** | Ref2VA checkpoint |
| **靜態圖** | Image checkpoint + Image VAE(Ostris 或官方) |
| **角色替換** | Ref2VA checkpoint |
| **Viggle Remake** | Viggle Remake Swap checkpoint + Edit checkpoint + preset |
| **AnyFlow2** | AnyFlow2 Ref2VA LoRA + T2VA LoRA + presets |
| **RefMod 編譯** | 永遠可用(只需上傳參考) |
| **量化** | 至少一個 checkpoint |
| **放大** | ⚠ 永遠不可用(v0.5.18 無 --upscaler) |
| **Request** | ⚠ 永遠不可用(v0.5.18 無 --request) |
| **Serve** | checkpoint 或 preset |
| **分鏡** | FL2VA checkpoint |
| **批次** | FL2VA checkpoint |

### 模型掃描範圍

- **diffusion_models/**:checkpoint(FL2VA/Ref2VA/Image/Viggle/AnyFlow2)
- **loras/**:LoRA(Pika/AnyFlow2/CodecOPSD/TaoMate/DWD)
- **vae/**:VAE(Video/Audio/Image/Ostris)
- **text_encoders/**:Text encoder(Qwen3-VL/Plato)
- **refmods/**:RefMod 檔案
- **presets/**:Preset 檔案

---

## 🎯 使用場景

### 場景 1:首次安裝後檢查

```
1. 下載基礎模型(系統頁 → 模型下載 → 基礎堆疊)
2. 點擊「檢查所有功能」
3. 查看缺少哪些模型
4. 下載缺少的模型
5. 再次檢查,確認覆蓋率提升
```

### 場景 2:準備特定功能

```
1. 想使用 Viggle Remake?
   → 下載「Viggle-Remake INT4」(系統頁 → 模型下載)
   → 檢查功能,確認 ✓ Viggle Remake

2. 想使用 AnyFlow2 加速?
   → 下載「AnyFlow 2.0」(系統頁 → 模型下載)
   → 檢查功能,確認 ✓ AnyFlow2
```

### 場景 3:疑難排解

```
1. 某個功能無法使用?
   → 檢查功能完整性
   → 查看該功能的「需要」條件
   → 下載缺少的模型

2. 覆蓋率低於 80%?
   → 查看「缺少模型」清單
   → 下載所有缺少的模型
   → 重新檢查
```

---

## 🔧 技術實作

### 後端(engine.py)

```python
def check_feature_requirements() -> dict[str, Any]:
    """檢查所有功能所需的模型是否齊全"""
    scan = scan_models()  # 掃描所有模型
    
    # 建立快速查詢集合
    ckpt_names = {c["name"].lower() for c in scan["checkpoints"]}
    lora_names = {l["name"].lower() for l in scan["loras"]}
    # ...
    
    # 檢查每個功能
    features["text_to_video"] = {
        "name": "文生視頻(T2V)",
        "required": [...],
        "available": fl2va and len(scan["vaes"]) > 0,
        "details": {...}
    }
    # ...
    
    return {
        "total_features": 14,
        "available_features": available,
        "coverage_percent": round(available * 100 / total, 1),
        "features": features,
        "models_summary": {...},
        "missing": scan["missing"],
    }
```

### 前端(index.html)

```javascript
async function checkFeatures(){
  const d = await api("/api/check-features");
  
  // 顯示覆蓋率
  const cov = d.coverage_percent;
  const covColor = cov >= 80 ? "ok" : cov >= 60 ? "mid" : "bad";
  
  // 顯示每個功能的可用性
  Object.entries(d.features).forEach(([key, f]) => {
    const icon = f.available ? '✓' : '✗';
    // 渲染功能卡片
  });
}
```

---

## 📈 當前狀態(2026-12-10)

**覆蓋率**:71.4%(10/14 功能可用)

**可用功能**:
- ✓ 文生視頻(T2V)
- ✓ 首尾幀生成
- ✓ 多參考生成(Ref2VA)
- ✓ 靜態圖(H3-Image)
- ✓ 角色替換(Ref2VA 經典)
- ✓ RefMod 編譯
- ✓ Checkpoint 量化
- ✓ Tela Serve 常駐伺服器
- ✓ 分鏡模式(--shots)
- ✓ 批次模式(--guides)

**不可用功能**:
- ✗ Viggle Remake(缺少 checkpoint)
- ✗ AnyFlow2 4步加速(缺少 LoRA)
- ✗ RelayVSR/SeedVR2 放大(新引擎功能,v0.5.18 無)
- ✗ 潜空间 Request 模式(新引擎功能,v0.5.18 無)

**提升覆蓋率的方法**:
1. 下載「Viggle-Remake INT4」→ +1 功能(78.6%)
2. 下載「AnyFlow 2.0」→ +1 功能(85.7%)
3. 升級引擎至較新版本 → +2 功能(100%)

---

## 🚀 未來改進方向

1. **自動下載缺少的模型**:一鍵下載所有缺少的模型
2. **模型版本檢查**:檢查模型是否為最新版本
3. **GPU 相容性檢查**:檢查 GPU 是否支援特定模型(如 NVFP4 需要 Blackwell)
4. **磁碟空間檢查**:檢查是否有足夠空間下載模型
5. **模型完整性驗證**:檢查模型檔案是否損毀( SHA256 checksum)

---

**狀態**:✅ **模型檢查功能已完成並整合至系統頁**
