
const $=id=>document.getElementById(id);
let S=null,MODELS=null,currentTab="gen",mode="video",submode="standard",libKind="all",promptKind="saved",activeRecipe="";
const SLOTS={};
let sseSources={};
let LOAROWS=[];
if(localStorage.ktTheme==="light")document.body.classList.add("light");

function toast(m,e){const t=document.createElement("div");t.className="t"+(e?" err":"");t.textContent=m;$("toast").appendChild(t);setTimeout(()=>t.remove(),4200);}
function copyText(s){navigator.clipboard.writeText(s).then(()=>toast("已複製"))}
async function api(p,o){const r=await fetch(p,o);const j=await r.json().catch(()=>({}));if(!r.ok)throw new Error(j.error||("HTTP "+r.status));return j}
function post(p,b){return api(p,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b)})}
function esc(s){return String(s==null?"":s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;")}
function snapFrames(s){const t=Math.max(1,s)*24.8;const k=Math.max(1,Math.round((t-5)/17));return 17*k+5}
function fmtE(s){if(s==null)return"—";return s<60?s+"s":Math.floor(s/60)+"m"+Math.round(s%60)+"s"}
function newBadge(key){const t=(S&&S.new_engine_features||{})[key]||"較新引擎功能";return `<span class="newbadge" title="${esc(t)}">🆕新引擎</span>`}

/* ---------- tabs ---------- */
document.querySelectorAll("nav button").forEach(b=>b.onclick=()=>{
  currentTab=b.dataset.tab;
  document.querySelectorAll("nav button").forEach(x=>x.classList.toggle("on",x===b));
  document.querySelectorAll(".tab").forEach(s=>s.classList.remove("on"));
  $("tab-"+currentTab).classList.add("on");
  if(currentTab==="lib")loadGallery();
  if(currentTab==="queue")loadQueue();
  if(currentTab==="assets"){loadRecipesTable();loadPrompts();loadRefmods()}
  if(currentTab==="sys"){loadDoctor(false);loadModelCheck();loadDownloads();fillQuantCkpt();loadPresetCard()}
  if(currentTab==="serve")loadServeStatus();
  if(currentTab==="mcp")loadMcpTools();
});

/* ---------- mode ---------- */
document.querySelectorAll("#modeSeg button").forEach(b=>b.onclick=()=>{
  mode=b.dataset.mode;
  document.querySelectorAll("#modeSeg button").forEach(x=>x.classList.toggle("on",x===b));
  $("videoFields").style.display=mode==="video"?"":"none";
  $("swapFields").style.display=mode==="swap"?"":"none";
  $("imageFields").style.display=mode==="image"?"":"none";
  $("upscaleFields").style.display=mode==="upscale"?"":"none";
  $("requestFields").style.display=mode==="request"?"":"none";
  $("submodeWrap").style.display=mode==="video"?"":"none";
  $("promptWrap").style.display=(mode==="upscale"||mode==="request")?"none":"";
  $("sizeWrap").style.display=(mode==="upscale")?"none":"";
  $("genTitle").textContent={video:"文生視頻",image:"靜態圖 H3-Image",swap:"角色替換",upscale:"2D/3D 放大",request:"潜空间 Request"}[mode];
  $("btn-submit").textContent=mode==="upscale"?"▶ 提交放大":mode==="request"?"▶ 提交 Render":"▶ 提交生成";
  syncSub();updatePlan();loadRecipesAll();
});
document.querySelectorAll("#subSeg button").forEach(b=>b.onclick=()=>{
  submode=b.dataset.sub;
  document.querySelectorAll("#subSeg button").forEach(x=>x.classList.toggle("on",x===b));
  syncSub();updatePlan();
});
function syncSub(){$("flFields").style.display=submode==="firstlast"?"":"none";$("mrFields").style.display=submode==="multiref"?"":"none";
  $("remakeExtra").style.display=String($("f-variant").value).startsWith("remake")?"":"none"}
$("f-variant").addEventListener("change",()=>{syncSub();updatePlan()});

/* ---------- media slots ---------- */
const SZSLOTS=["vid_refs","swap_refs","rm_refs","img_refs"];
function slot(name){if(!SLOTS[name])SLOTS[name]={items:[]};return SLOTS[name]}
let pickTarget=null;
function pick(name,max){pickTarget={name,max:max||1};$("pickFile").click()}
$("pickFile").addEventListener("change",async e=>{
  if(!pickTarget||!e.target.files.length)return;
  try{
    const fd=new FormData();
    [...e.target.files].slice(0,pickTarget.max).forEach(f=>fd.append("files",f));
    const r=await api("/api/upload",{method:"POST",body:fd});
    const sl=slot(pickTarget.name);
    if(pickTarget.max===1)sl.items=r.items.slice(0,1);else sl.items.push(...r.items);
    renderSlot(pickTarget.name);updatePlan();toast("已上傳 "+r.items.length+" 個");
  }catch(err){toast("上傳失敗:"+err.message,true)}
  e.target.value="";
});
function renderSlot(name){
  const sl=slot(name),box=$("slot-"+name);if(!box)return;
  box.innerHTML="";
  sl.items.forEach((it,idx)=>{
    const c=document.createElement("span");c.className="mchip";
    const isImg=/\.(png|jpg|jpeg|webp|gif)$/i.test(it.name);
    const icon=isImg?"":(/\.(wav|mp3|flac|ogg|m4a|aac|opus)$/i.test(it.name)?"🎵":"🎞");
    c.innerHTML=(isImg?`<img src="${it.url}">`:`<span>${icon}</span>`)+
      `<span class="nm" title="${esc(it.path)}">${esc(it.name)}${it.w?" · "+it.w+"x"+it.h:""}</span>`+
      (SZSLOTS.includes(name)?`<input class="rsz" placeholder=":size 例0.92mp" value="${esc(it.size||"")}" oninput="slot('${name}').items[${idx}].size=this.value;updatePlan()">`:"")+
      (["vid_refs","swap_refs","rm_refs","img_refs"].includes(name)?`<button onclick="moveSlot('${name}',${idx},-1)">↑</button><button onclick="moveSlot('${name}',${idx},1)">↓</button>`:"")+
      `<button onclick="delSlot('${name}',${idx})">✕</button>`;
    box.appendChild(c);
  });
}
function delSlot(n,i){slot(n).items.splice(i,1);renderSlot(n);updatePlan()}
function moveSlot(n,i,d){const s=slot(n),j=Math.max(0,Math.min(s.items.length-1,i+d));[s.items[i],s.items[j]]=[s.items[j],s.items[i]];renderSlot(n);updatePlan()}
/* ---------- LoRA rows(多條;官方 --lora 可重複) ---------- */
function addLoraRow(v){LOAROWS.push({path:(v&&v.path)||"",strength:(v&&v.strength!=null)?v.strength:1,mode:(v&&v.mode)||""});renderLoraRows();updatePlan()}
function renderLoraRows(){
  const box=$("lora-rows");if(!box)return;
  const opts=[{v:"",t:"(選擇 LoRA)"},{v:"none",t:"(none = 停用 LoRA)"}]
    .concat((MODELS&&MODELS.loras||[]).map(c=>({v:c.name,t:c.name.slice(0,54)+" ("+c.gb+"GB)"})));
  box.innerHTML=LOAROWS.map((r,i)=>`<div class="lorarow">
    <select onchange="LOAROWS[${i}].path=this.value;updatePlan()">${opts.map(o=>`<option value="${esc(o.v)}"${o.v===r.path?" selected":""}>${esc(o.t)}</option>`).join("")}</select>
    <input type="number" step="0.1" min="0" max="2" value="${r.strength}" title="strength" onchange="LOAROWS[${i}].strength=parseFloat(this.value)||1;updatePlan()">
    <select title="mode(fold 需 INT8/BF16;INT4/NVFP4 用 branch)" onchange="LOAROWS[${i}].mode=this.value;updatePlan()">
      ${["","fold","branch","ref"].map(m=>`<option value="${m}"${m===r.mode?" selected":""}>${m||"(無模式)"}</option>`).join("")}
    </select>
    <button class="btn sm danger" onclick="LOAROWS.splice(${i},1);renderLoraRows();updatePlan()">✕</button></div>`).join("");
}

/* ---------- knots 一鍵(官方 6 組) ---------- */
function renderKnotsBtns(){
  const box=$("knots-btns");if(!box||!S)return;
  const labels={pika6:"Pika 6步",fl2v8:"FL2V 8步",anyflow2_ref2va4:"AnyFlow2 R4步",anyflow2_t2va4:"AnyFlow2 T4步",viggle6:"Viggle 6步",viggle_edit6:"Viggle Edit 6步"};
  box.innerHTML=Object.entries(S.knots_presets||{}).map(([k,v])=>
    `<button class="btn sm" title="${esc(v)}" onclick="$('f-knots').value='${v}';updatePlan()">${esc(labels[k]||k)}</button>`).join("")
    +`<button class="btn sm" onclick="$('f-knots').value='';updatePlan()">清空</button>`;
}

/* ---------- presets ---------- */
let PRESETS=[];
async function loadPresets(){
  try{const r=await api("/api/presets");PRESETS=r.items||[]}catch(e){PRESETS=[]}
  const mk=(id,withBlank)=>{const sel=$(id);if(!sel)return;const cur=sel.value;
    sel.innerHTML=(withBlank===false?"":`<option value="">(不使用 preset)</option>`)+
      PRESETS.map(p=>`<option value="${esc(p.name)}">${esc(p.name)}</option>`).join("");
    sel.value=cur};
  mk("f-preset");mk("s-preset");
  syncPresetView();
}
function syncPresetView(){
  const v=$("f-preset").value,p=PRESETS.find(x=>x.name===v);
  $("preset-view").textContent=p?("preset 內容:"+Object.entries(p.values||{}).map(([k,val])=>k+"="+val).join(" · ")):(v?"—":"(不使用 preset — preset 自帶 checkpoint/LoRA/steps/sampler;選了就不發這些,除非勾「明確覆蓋」)");
  $("f-preset-ovr").disabled=!v;if(!v)$("f-preset-ovr").checked=false;
}
async function loadPresetCard(){
  try{const r=await api("/api/presets");
    $("presetList").innerHTML=(r.items||[]).map(p=>`<div class="slot" style="margin-top:6px"><b style="font-size:12.5px">${esc(p.name)}</b>
      <div class="cmdbox" style="margin-top:5px;max-height:130px">${esc(JSON.stringify(p.values,null,1))}</div>
      <div class="muted" style="font-size:11px">${esc(p.file)}</div></div>`).join("")||"無 preset(引擎 presets/ 目錄為空?)"}
  catch(e){$("presetList").textContent=String(e.message)}}

/* ---------- storyboard 編輯器 ---------- */
let sbPath="";
async function sbTemplate(){
  try{const r=await api("/api/storyboard/template");
    $("f-sbjson").value=JSON.stringify(r.template,null,1);
    $("sb-out").textContent="模板已載入。欄位:"+ (r.fields||[]).join(", ")+"(first_frame/last_frame 可用 prev/chain 串接)"}
  catch(e){toast("模板載入失敗:"+e.message,true)}}
async function sbValidate(){
  try{const r=await post("/api/storyboard/validate",{text:$("f-sbjson").value});
    $("sb-out").innerHTML=r.ok?`<span class="ok">✓ ${r.shots.length} 個鏡頭合法</span>`:`<span class="bad">${r.errors.map(esc).join("<br>")}</span>`}
  catch(e){$("sb-out").innerHTML=`<span class="bad">${esc(e.message)}</span>`}}
async function sbSave(){
  try{const r=await post("/api/storyboard/save",{text:$("f-sbjson").value});
    sbPath=r.path;
    slot("shots").items=[{name:r.file,path:r.path,url:"",size:""}];renderSlot("shots");
    $("sb-out").innerHTML=`<span class="ok">✓ 已存 → ${esc(r.file)}(${r.shots} 鏡;--shots @檔)</span>`;updatePlan()}
  catch(e){toast("存檔失敗:"+e.message,true)}}

/* ---------- collect ---------- */
function pathsOf(n){return slot(n).items.map(it=>{const o={path:it.path};if(it.size&&it.size.trim())o.size=it.size.trim();return o})}
function oneOf(n){return slot(n).items[0]?slot(n).items[0].path:""}
function selectedRefmods(){
  const sel=$("f-refmods");
  const out=Array.from(sel?sel.selectedOptions:[]).map(o=>o.value);
  const extra=$("f-refmod-extra").value.split(",").map(x=>x.trim()).filter(Boolean);
  return out.concat(extra);
}
function collect(){
  const preset=$("f-preset").value,ovr=$("f-preset-ovr").checked&&!!preset;
  const base={prompt:$("f-prompt").value,prompt_neg:$("f-neg").value,
    seed:parseInt($("f-seed").value??-1),
    aspect:(document.querySelector("#f-aspect button.on")||{}).textContent||"16:9",
    batch_count:parseInt($("f-batch").value||1),batch_seed_mode:$("f-batchseed").value,
    cfg:parseFloat($("f-cfg").value||1),shift:$("f-shift").value.trim(),knots:$("f-knots").value.trim(),
    spark:$("f-spark").value,extra_args:$("f-extra").value,
    crf:parseInt($("f-crf").value??16),pix_fmt:$("f-pixfmt").value,
    preview_mode:$("f-pv").value,preview_scale:$("f-pvs").value,
    vram_budget:$("f-vram").value,ram_budget:$("f-ram").value,gpu_limit:$("f-gpulimit").value,
    qkv_chunk:$("f-qkv").value,cuda_graph:$("f-cg").value,diff_diffusion:$("f-dd").value,
    step_cache:$("f-sc").value,step_cache_thresh:$("f-sct").value,encode_cache:$("f-ec").value,
    preload_codecs:$("f-pc").value,spill_dir:$("f-spill").value.trim(),capture_hessians:$("f-caphes").value.trim(),
    text_encoder:$("f-tencoder").value.trim(),dwd_adapter:$("f-dwd").value.trim(),plato_key:$("f-plato").value.trim(),
    swiglu_quant:$("f-swiglu").value,
    dit_quant:$("f-ditq").value,attn_quant:$("f-attnq").value,attn_dense_quant:$("f-attnqd").value,
    attn_sparse_quant:$("f-attnsq").value,vae_enc_quant:$("f-vaeencq").value,
    vae_dec_quant:$("f-vaeq").value,text_quant:$("f-textq").value,
    ref_tokens:$("f-rtok").value,ref_mask:$("f-rmask").value.trim(),ref_vlm_drop:$("f-rvlm").value,
    ref_cache:$("f-rcache").value,
    window_mode:$("f-winmode").value,window_frames:parseInt($("f-winframes").value||141),
    window_overlap:parseInt($("f-winoverlap").value||39),
    window_rope:$("f-winrope").value,window_blend:$("f-winblend").value,
    canvas_path:oneOf("canvas"),mask_path:oneOf("mask"),
    denoise:parseFloat($("f-denoise").value||0.85),facefix:$("f-facefix").value==="1",
    mask_invert:$("f-maskinv").value==="1",mask_grow:parseInt($("f-maskgrow").value||0),
    mask_feather:parseInt($("f-maskfeather").value||0),
    refmods:selectedRefmods(),
    keyframe_until:$("f-kfuntil").value.trim(),pins:$("f-pins").value.trim(),
    width:parseInt($("f-width").value||0)||null,height:parseInt($("f-height").value||0)||null,
    name_template:$("f-nametpl").value.trim()};
  const w=parseInt(base.width||0),h=parseInt(base.height||0);
  if(w>0)base.width=w;if(h>0)base.height=h;else{delete base.width;delete base.height}
  if(preset)base.preset=preset;
  // checkpoint:"" → 依模式解析設定預設;preset 且未勾覆蓋 → 不送
  const ckSel=$("f-ckpt").value;
  const ckDefault=({video:S&&S.video_checkpoint,image:S&&S.image_checkpoint,swap:S&&S.ref2va_checkpoint})[mode]||ckSel;
  if(ckSel)base.checkpoint=ckSel;else if(ckDefault)base.checkpoint=ckDefault;
  if(preset&&!ovr){delete base.checkpoint}
  else if(base.checkpoint)base.checkpoint_explicit=true;
  // steps/sampler
  const stepsV=mode==="image"?parseInt($("i-steps").value||6):parseInt($("f-steps").value||8);
  const samplerV=$("f-sampler").value;
  if(!(preset&&!ovr)){
    if(stepsV>0){base.steps=stepsV;base.steps_explicit=true}
    if(samplerV&&samplerV!=="auto"){base.sampler=samplerV;base.sampler_explicit=true}
  }
  // LoRA:多條列;無列 → 不送(引擎用設定預設);preset 且未勾覆蓋 → 清空
  const loraRows=LOAROWS.filter(r=>r.path&&r.path.trim());
  if(preset&&!ovr){/* preset 自帶 lora 語意 */}
  else if(loraRows.length){base.loras=loraRows;base.lora_explicit=true}
  if(mode==="video"){
    Object.assign(base,{video_submode:submode,seconds:parseFloat($("f-seconds").value||5),
      megapixels:$("f-mp").value,audio_mode:$("f-audio").value,
      audio_file:oneOf("audio_file"),
      ref_items:submode==="multiref"?pathsOf("vid_refs"):[],
      first_frame:oneOf("first"),last_frame:oneOf("last"),
      shots_file:oneOf("shots")||sbPath,guides_file:oneOf("guides")});
  }else if(mode==="image"){
    Object.assign(base,{megapixels:$("i-mp").value,seconds:0,audio_mode:"none",
      image_vae:$("i-vaemod").value,ref_items:pathsOf("img_refs")});
  }else if(mode==="swap"){
    Object.assign(base,{swap_variant:$("f-variant").value,
      seconds:parseFloat($("f-seconds").value||5),megapixels:$("f-mp").value,
      audio_mode:$("swap-audio").value,
      sheet_path:oneOf("swap_sheet"),sheet_mp:$("sheet-mp").value,
      guide_path:oneOf("swap_guide"),guide_mp:$("guide-mp").value.trim(),
      ref_items:pathsOf("swap_refs")});
  }else if(mode==="upscale"){
    return {input_path:oneOf("up_input"),upscaler:$("u-model").value||"relayvsr",
      upscaler_mods:$("u-mods").value.trim(),vram_budget:$("u-vram").value,
      extra_args:$("f-extra").value,title:"放大 "+(oneOf("up_input")||"")};
  }else if(mode==="request"){
    return {request_file:oneOf("req_file"),output_name:$("r-outname").value.trim(),
      dit_quant:$("r-ditq").value,text_quant:$("r-textq").value,
      extra_args:$("f-extra").value,title:"request "+(oneOf("req_file")||"")};
  }
  return base;
}

/* ---------- preview(含官方不相容矩陣警告) ---------- */
let planT=null;
function updatePlan(){clearTimeout(planT);planT=setTimeout(async()=>{
  const p=collect();
  if(mode==="upscale"&&!p.input_path){$("cmd-box").textContent="(先上傳輸入圖/影片)";$("plan-warn").style.display="none";return}
  if(mode==="request"&&!p.request_file){$("cmd-box").textContent="(先上傳 request.safetensors)";$("plan-warn").style.display="none";return}
  try{
    const r=await post("/api/preview-cmd",{kind:mode,params:p});
    if(r.error){$("cmd-box").textContent="錯誤:"+r.error;$("plan-warn").style.display="none";return}
    $("plan-line").innerHTML=(r.size?`尺寸 <b>${esc(r.size)}</b> · `:"")+(r.frames?`幀數 <b>${r.frames}</b> · `:"")+(r.seconds?`實際 <b>${r.seconds}</b>s · `:"")+(activeRecipe?("卡:"+esc(activeRecipe)):"");
    $("cmd-box").textContent=r.cmd_display;
    const wb=$("plan-warn");
    if(r.warnings&&r.warnings.length){wb.style.display="";wb.innerHTML="<b>⚠ 檢查(官方不相容矩陣/新引擎):</b><br>"+r.warnings.map(esc).join("<br>")}
    else wb.style.display="none";
  }catch(e){$("cmd-box").textContent="預覽失敗:"+e.message}
},350)}
document.querySelectorAll("#tab-gen input,#tab-gen select,#tab-gen textarea").forEach(el=>{
  el.addEventListener("input",updatePlan);el.addEventListener("change",updatePlan)});
document.querySelectorAll("#tab-assets input,#tab-assets select,#tab-assets textarea").forEach(el=>{
  el.addEventListener("input",updateRefmodPlan);el.addEventListener("change",updateRefmodPlan)});
document.querySelectorAll("#tab-sys input,#tab-sys select,#tab-sys textarea").forEach(el=>{
  el.addEventListener("input",updateQuantizePlan);el.addEventListener("change",updateQuantizePlan)});
$("f-seconds").addEventListener("input",()=>{const s=parseFloat($("f-seconds").value);const f=snapFrames(s);$("f-sec-label").textContent=s.toFixed(1)+"s";$("f-frame-label").textContent=`≈${f}幀(${(f/24.8).toFixed(2)}s)`});
document.querySelectorAll("#f-aspect button").forEach(b=>b.onclick=()=>{document.querySelectorAll("#f-aspect button").forEach(x=>x.classList.remove("on"));b.classList.add("on");updatePlan()});
$("f-winmode").addEventListener("change",()=>{const c=$("f-winmode").value==="custom";$("wf1").style.display=c?"":"none";$("wf2").style.display=c?"":"none"});
$("f-preset").addEventListener("change",()=>{syncPresetView();updatePlan()});
$("f-preset-ovr").addEventListener("change",updatePlan);

/* ---------- submit ---------- */
async function submitGen(){
  const p=collect();
  if(mode==="upscale"&&!p.input_path)return toast("請上傳輸入圖/影片",true);
  if(mode==="request"&&!p.request_file)return toast("請上傳 request.safetensors",true);
  if(!["upscale","request"].includes(mode)&&!String(p.prompt||"").trim())return toast("請輸入提示詞",true);
  $("btn-submit").disabled=true;
  try{const r=await post("/api/generate/"+mode,p);
    toast(r.tasks?("已入列 x"+r.tasks.length):("已入列:"+r.task_id));
    document.querySelector('nav button[data-tab="queue"]').click();
  }catch(e){toast("提交失敗:"+e.message,true)}
  finally{$("btn-submit").disabled=false}
}

/* ---------- recipes ---------- */
let RECIPES=[];
async function loadRecipesAll(){
  const r=await api("/api/recipes");RECIPES=r.items;
  const bar=$("recipeBar");bar.innerHTML="";
  RECIPES.filter(x=>x.kind===mode||x.kind==="any").forEach(rc=>{
    const d=document.createElement("div");d.className="rcard"+(rc.id===activeRecipe?" on":"");
    d.innerHTML=`<button class="del" onclick="event.stopPropagation();delRecipe('${rc.id}')">✕</button><b>${esc(rc.label)}</b>
      <div class="m">${rc.preset?("preset:"+esc(rc.preset)):(rc.steps||"?")+"步 · "+esc((rc.checkpoint||"").slice(0,22))+"…"}</div><div class="m">${esc((rc.note||"").slice(0,42))}</div>`;
    d.onclick=()=>applyRecipe(rc);bar.appendChild(d);
  });
}
function applyRecipe(rc){
  activeRecipe=rc.id;
  const wantMode=(["image","swap","upscale","request"].includes(rc.kind))?rc.kind:"video";
  if(wantMode!==mode)document.querySelector(`#modeSeg button[data-mode="${wantMode}"]`).click();
  const find=(id,v)=>{const s=$(id);if(!s)return;const o=[...s.options].find(x=>x.value===v);if(o)s.value=v};
  if(rc.preset){$("f-preset").value=rc.preset;syncPresetView()}
  else{
    $("f-preset").value="";syncPresetView();
    if(rc.checkpoint)find("f-ckpt",rc.checkpoint);
    if(rc.steps){$("f-steps").value=rc.steps;$("i-steps").value=rc.steps}
    if(rc.sampler)find("f-sampler",rc.sampler);
  }
  if(rc.cfg!=null)$("f-cfg").value=rc.cfg;
  if(rc.shift!=null)$("f-shift").value=rc.shift;
  if(rc.knots!=null)$("f-knots").value=rc.knots;
  if(rc.megapixels){find("f-mp",rc.megapixels);find("i-mp",rc.megapixels)}
  if(rc.seconds&&$("f-seconds").offsetParent){$("f-seconds").value=rc.seconds;$("f-seconds").dispatchEvent(new Event("input"))}
  if(rc.audio_mode)find("f-audio",rc.audio_mode);
  if(rc.video_submode){const b=document.querySelector(`#subSeg button[data-sub="${rc.video_submode}"]`);if(b)b.click()}
  if(rc.swap_variant)find("f-variant",rc.swap_variant);
  if(rc.step_cache)find("f-sc",rc.step_cache);
  if(rc.extra_args!=null)$("f-extra").value=rc.extra_args;
  LOAROWS=[];if(rc.loras)rc.loras.forEach(l=>LOAROWS.push(l));else if(rc.lora&&rc.lora!=="none"&&!rc.preset)LOAROWS.push({path:rc.lora,strength:1,mode:""});
  renderLoraRows();
  syncSub();
  toast("已套用工作流卡:"+rc.label);updatePlan();loadRecipesAll();
}
async function saveAsRecipe(){
  const label=prompt("工作流卡名稱:",$("f-prompt").value.slice(0,14)||"我的工作流");
  if(!label)return;
  const p=collect();
  await post("/api/recipes",{id:"",label,kind:mode,preset:p.preset||"",checkpoint:p.checkpoint||"",
    loras:p.loras||[],steps:p.steps,sampler:p.sampler,cfg:p.cfg,shift:p.shift,knots:p.knots,
    megapixels:p.megapixels,seconds:p.seconds,audio_mode:p.audio_mode,swap_variant:p.swap_variant||"",
    video_submode:mode==="video"?submode:"",step_cache:p.step_cache||"",extra_args:p.extra_args,note:"(手動儲存)"});
  toast("已儲存工作流卡");loadRecipesAll();loadRecipesTable();
}
async function delRecipe(id){await api("/api/recipes/"+id,{method:"DELETE"});loadRecipesAll();loadRecipesTable()}
async function loadRecipesTable(){
  const r=await api("/api/recipes");
  $("recipeTable").innerHTML="<tr><th>名稱</th><th>類型</th><th>步/preset</th><th></th></tr>"+
    r.items.map(rc=>`<tr><td>${esc(rc.label)}</td><td>${rc.kind}</td><td>${rc.preset?("📦"+esc(rc.preset)):(rc.steps||"")}</td>
    <td><button class="btn sm" onclick="navApplyRecipe('${rc.id}')">套用</button>
    <button class="btn sm danger" onclick="delRecipe('${rc.id}')">刪</button></td></tr>`).join("");
}
function navApplyRecipe(id){document.querySelector('nav button[data-tab="gen"]').click();applyRecipe(RECIPES.find(x=>x.id===id)||{})}
async function parseComfyPrompt(){
  const txt=prompt("貼上 ComfyUI workflow JSON:");
  if(!txt)return;
  try{
    const j=JSON.parse(txt);
    const r=await post("/api/recipes/parse-comfy",{workflow:j});
    if(confirm(`匯入結果:${r.note}\nLoRA:${(r.loras_found||[]).join(", ")}\n\n存為工作流卡?`)){
      const p=collect();
      await post("/api/recipes",{id:"",label:"ComfyUI "+new Date().toLocaleTimeString(),kind:mode,
        checkpoint:p.checkpoint||"",loras:(r.loras_found||[]).map(l=>({path:l,strength:1,mode:""})),
        steps:r.steps||p.steps,sampler:r.sampler||p.sampler,cfg:r.cfg||p.cfg,
        shift:p.shift,knots:"",megapixels:p.megapixels,seconds:p.seconds,
        audio_mode:p.audio_mode,video_submode:mode==="video"?submode:"",extra_args:"",note:r.note});
      loadRecipesAll();loadRecipesTable();toast("已匯入")
    }
  }catch(e){toast("JSON 解析失敗:"+e.message,true)}
}
/* ---------- prompts ---------- */
async function savePrompt(){
  const t=$("f-prompt").value.trim();if(!t)return toast("提示詞是空的",true);
  const label=prompt("標籤(可空):","")||"";
  await post("/api/prompts",{kind:"saved",text:t,label});toast("已存入提示詞庫");
  if(currentTab==="assets")loadPrompts();
}
async function aiWrite(){
  const idea=($("f-prompt").value.trim())||prompt("給我一句想法(我會寫成 H3 提示詞):");
  if(!idea)return;
  toast("AI 撰寫中…");
  try{const r=await post("/api/ai-write-prompt",{idea,mode:mode});$("f-prompt").value=r.prompt;updatePlan();toast("已生成")}
  catch(e){toast("LLM 失敗:"+e.message+"(系統模型頁設定 LLM)",true)}
}
async function aiPolish(){
  const p=$("f-prompt").value.trim();if(!p)return;
  toast("潤飾中…");
  try{const r=await post("/api/polish-prompt",{prompt:p});$("f-prompt").value=r.prompt;updatePlan();toast("已潤飾")}
  catch(e){toast("LLM 失敗:"+e.message,true)}
}
async function analyzeLast(){
  const s=slot("img_refs").items.slice(-1)[0];
  if(!s)return toast("先上傳一張參考圖",true);
  toast("AI 分析中…");
  try{const r=await post("/api/analyze-media",{image_path:s.path});$("f-prompt").value=r.text;updatePlan();toast("已分析")}
  catch(e){toast("分析失敗:"+e.message,true)}
}
let PROMPT_CACHE=null;
async function loadPrompts(){
  const d=await api("/api/prompts");PROMPT_CACHE=d;
  const list=$("promptList");list.innerHTML="";
  (d[promptKind]||[]).forEach(it=>{
    const div=document.createElement("div");div.className="mchip";div.style.maxWidth="100%";div.style.marginBottom="6px";
    div.innerHTML=`<span style="flex:1;white-space:normal" class="nm">${esc(it.text.slice(0,110))}${it.text.length>110?"…":""}</span>
      <button class="btn sm" onclick="usePrompt('${it.id}')">使用</button>
      <button class="btn sm danger" onclick="delPrompt('${promptKind}','${it.id}')">✕</button>`;
    list.appendChild(div);
  });
  if(!(d[promptKind]||[]).length)list.innerHTML='<div class="empty" style="padding:14px">空</div>';
}
function usePrompt(id){const it=(PROMPT_CACHE[promptKind]||[]).find(x=>x.id===id);if(it){$("f-prompt").value=it.text;document.querySelector('nav button[data-tab="gen"]').click();updatePlan();toast("已帶入")}}
async function delPrompt(k,id){await api(`/api/prompts/${k}/${id}`,{method:"DELETE"});loadPrompts()}
document.querySelectorAll("#promptSeg button").forEach(b=>b.onclick=()=>{promptKind=b.dataset.p;document.querySelectorAll("#promptSeg button").forEach(x=>x.classList.toggle("on",x===b));loadPrompts()});

/* ---------- gallery ---------- */
async function loadGallery(){
  const r=await api("/api/gallery?kind="+libKind);
  $("lib-count").textContent=`(${r.items.length})`;
  const g=$("lib-grid");g.innerHTML="";
  $("lib-empty").style.display=r.items.length?"none":"block";
  r.items.forEach(it=>{
    const c=it.computed||{};const d=document.createElement("div");d.className="hcard";
    const isImg=/\.(png|jpg|jpeg|webp)$/i.test(it.file);
    const media=isImg?`<img src="${it.url}" loading="lazy">`:`<video controls preload="metadata" src="${it.url}"></video>`;
    const acts=[`<button class="btn sm" onclick='rerun(${JSON.stringify(it).replace(/'/g,"&#39;")})'>↻ 重跑</button>`,
      (!isImg&&it.kind!=="upscale")?`<button class="btn sm" onclick="extractFrame('${it.dir}/${it.file}')">取尾幀</button>`:"",
      `<button class="btn sm" onclick="openFolder('outputs/${it.dir}/${it.file}')">📂</button>`,
      `<button class="btn sm danger" onclick="delItem('${it.dir}','${it.file}')">刪</button>`].filter(Boolean).join("");
    d.innerHTML=`${media}<div class="body"><div class="p">${esc(it.prompt||"(無)")}</div>
      <div class="chips"><span>${it.kind}</span>${c.seconds?`<span>${c.seconds}s</span>`:""}${c.size?`<span>${esc(c.size)}</span>`:""}
      <span>${it.size_mb}MB</span><span>${esc(it.created||"")}</span></div><div style="display:flex;gap:5px;flex-wrap:wrap">${acts}</div></div>`;
    g.appendChild(d);
  });
}
document.querySelectorAll("#libFilter button").forEach(b=>b.onclick=()=>{libKind=b.dataset.k;document.querySelectorAll("#libFilter button").forEach(x=>x.classList.toggle("on",x===b));loadGallery()});
function rerun(it){
  const p=it.params||{};
  document.querySelector('nav button[data-tab="gen"]').click();
  const m=it.kind||"video";
  const btn=document.querySelector(`#modeSeg button[data-mode="${m}"]`);
  if(btn)btn.click();
  if(it.prompt)$("f-prompt").value=it.prompt;
  if(p.prompt_neg)$("f-neg").value=p.prompt_neg;
  const set=(id,v)=>{if(v!=null&&v!==""&&$(id))$(id).value=v};
  const opt=(id,v)=>{const s=$(id);if(s&&v!=null&&v!==""){const o=[...s.options].find(x=>x.value===v);if(o)s.value=v}};
  set("f-seconds",p.seconds);set("f-mp",p.megapixels);set("i-mp",p.megapixels);
  set("f-seed",p.seed);set("f-steps",p.steps);set("i-steps",p.steps);
  set("f-cfg",p.cfg);set("f-shift",p.shift);set("f-knots",p.knots);
  set("f-extra",p.extra_args);set("f-batch",p.batch_count);set("f-crf",p.crf);
  opt("f-sampler",p.sampler);opt("f-audio",p.audio_mode);opt("swap-audio",p.audio_mode);
  opt("f-ckpt",p.checkpoint);opt("f-variant",p.swap_variant);
  opt("f-winmode",p.window_mode);opt("f-winblend",p.window_blend);opt("f-winrope",p.window_rope);
  opt("f-sc",p.step_cache);opt("f-ec",p.encode_cache);opt("f-ditq",p.dit_quant);opt("f-textq",p.text_quant);
  if(p.preset){$("f-preset").value=p.preset;syncPresetView()}
  if(p.video_submode){const b=document.querySelector(`#subSeg button[data-sub="${p.video_submode}"]`);if(b)b.click()}
  LOAROWS=(p.loras||[]).map(l=>({path:l.path,strength:l.strength??1,mode:l.mode||""}));
  renderLoraRows();
  $("f-seconds").dispatchEvent(new Event("input"));
  toast("參數已帶回(參考圖/音軌需重新上傳)");
}
async function extractFrame(rel){
  try{await post("/api/extract-last-frame",{video_path:rel});
    toast("尾幀任務已提交 → 存到 uploads/,生成頁可選作首幀")}catch(e){toast("失敗:"+e.message,true)}
}
async function delItem(dir,file){if(!confirm("刪除 "+file+" ?"))return;await post("/api/gallery/delete",{dir,file});loadGallery()}
async function openFolder(p){const win=p.replace(/\//g,"\\");const r=await post("/api/open-folder",{path:"D:\\Projects\\KIE_TELA\\"+win});if(!r.opened)toast("路徑不允許或不存在",true)}

/* ---------- queue ---------- */
async function loadQueue(){
  const q=await api("/api/queue");
  $("queue-count").textContent=`(等待 ${q.counts.queued} · 執行 ${q.counts.running}${q.counts.paused?" · 已暫停":""})`;
  $("pauseBtn").textContent=q.counts.paused?"▶ 繼續佇列":"⏸ 暫停佇列";
  $("qBadge").textContent=(q.counts.queued+q.counts.running)?`(${q.counts.queued+q.counts.running})`:"";
  const list=$("queue-list");list.innerHTML="";
  const shown=q.tasks.filter(t=>t.status!=="cleared");
  if(!shown.length){list.innerHTML='<div class="empty">目前沒有任務。</div>';return}
  shown.forEach(t=>{
    const d=document.createElement("div");d.className="task";
    const can=(t.status==="queued"||t.status==="running");
    d.innerHTML=`<div class="top"><span class="badge ${t.status}">${t.status}</span>
      <span class="muted" style="font-size:11px">[${esc(t.kind)}]</span>
      ${t.position?`<span class="chip" style="font-size:11px">#${t.position}</span>`:""}
      <span class="sub">${esc(t.created)} · 用時 ${fmtE(t.elapsed_sec)}</span>
      <div class="actions">
        ${t.status==="queued"?`<button class="btn sm" onclick="reorder('${t.id}','up')">↑</button>
        <button class="btn sm" onclick="reorder('${t.id}','down')">↓</button>`:""}
        <button class="btn sm" onclick="toggleLog('${t.id}')">📜</button>
        ${can?`<button class="btn sm danger" onclick="cancelTask('${t.id}')">取消</button>`:""}
        ${t.out_rel&&t.out_rel.indexOf("(")<0?`<a class="btn sm" href="/${t.out_rel}" target="_blank">開</a>`:""}</div></div>
      <div class="prompt">${esc(t.title)}</div>
      <div class="sub">${esc(t.params_display||"")}${t.progress_text?" · "+esc(t.progress_text):""}</div>
      ${t.error?`<div class="sub" style="color:var(--err)">${esc(t.error)}</div>`:""}
      <pre id="log-${t.id}"></pre>`;
    list.appendChild(d);
  });
  q.tasks.filter(t=>t.status==="running").forEach(async t=>{
    try{const x=await api("/api/task/"+t.id);const box=document.querySelector("#log-"+t.id);
      if(box&&x.log_tail){box.style.display="block";box.textContent=x.log_tail.slice(-30).join("\n");box.scrollTop=1e9}}catch(e){}
  });
}
async function cancelTask(id){await post("/api/task/"+id+"/cancel",{});loadQueue()}
async function reorder(id,dir){await post("/api/queue/"+id+"/reorder",{direction:dir});loadQueue()}
async function togglePause(){const q=await api("/api/queue");await post("/api/queue/pause",{paused:!q.counts.paused});loadQueue()}
async function clearHistory(){await post("/api/history/clear",{});loadQueue()}
function toggleLog(id){
  const box=$("log-"+id);if(!box)return;
  if(box.style.display==="block"){box.style.display="none";if(sseSources[id]){sseSources[id].close();delete sseSources[id]}return}
  box.style.display="block";
  api("/api/logs/full/"+id).then(r=>{box.textContent=(r.log||"").slice(-6000)});
  if(sseSources[id])return;
  const es=new EventSource("/api/logs/stream/"+id);
  sseSources[id]=es;
  es.onmessage=e=>{box.textContent+="\n"+JSON.parse(e.data);box.scrollTop=1e9};
  es.addEventListener("end",()=>{es.close();delete sseSources[id]});
}

/* ---------- assets: refmod / uploads ---------- */
function collectRefmodParams(){
  const name=$("rm-name").value.trim();
  const refs=slot("rm_refs").items.filter(i=>i.path).map(i=>{const o={path:i.path};const sz=(i.size||"").trim();if(sz)o.size=sz;return o});
  const body={name,ref_items:refs,title:"RefMod "+name};
  const put=(k,v)=>{if(v!=null&&String(v).trim()!=="")body[k]=String(v).trim()};
  put("label",$("rm-label").value);put("concept",$("rm-concept").value);put("description",$("rm-desc").value);
  put("retention",$("rm-retention").value);put("dtype",$("rm-dtype").value);
  put("max_seconds",$("rm-maxsec").value);put("frames",$("rm-frames").value);put("size",$("rm-size").value);
  const mk=oneOf("rm_mask");if(mk)body.mask_path=mk;
  return body;
}
function updateRefmodPlan(){
  const p=collectRefmodParams();
  const box=$("rm-cmd-box");
  if(!p.name||!p.ref_items.length){box.style.display="none";return}
  post("/api/preview-cmd",{kind:"refmod",params:p}).then(r=>{
    if(r.error){box.textContent="錯誤:"+r.error;box.style.display="";return}
    box.textContent=r.cmd_display;box.style.display="";
  }).catch(()=>{box.style.display="none"});
}
async function compileRefmod(){
  const body=collectRefmodParams();
  const name=body.name;
  if(!name||!body.ref_items.length)return toast("需名稱 + 至少一張參考",true);
  body.title="RefMod "+name;
  try{await post("/api/refmod",body);
    toast("RefMod 編譯已入列");document.querySelector('nav button[data-tab="queue"]').click()}
  catch(e){toast("失敗:"+e.message,true)}
}
async function loadRefmods(){
  const r=await api("/api/refmods");
  $("refmodTable").innerHTML="<tr><th>名稱</th><th>大小</th><th></th></tr>"+
    (r.items.length?r.items.map(m=>`<tr><td>${esc(m.name)}</td><td>${m.gb}GB</td><td><button class="btn sm danger" onclick="delRefmod('${esc(m.name)}')">刪</button></td></tr>`).join(""):"<tr><td colspan=3 class='muted'>尚無 RefMod</td></tr>");
  const sel=$("f-refmods");if(sel)sel.innerHTML=r.items.map(m=>`<option value="${esc(m.name)}">${esc(m.name)}</option>`).join("");
}
async function delRefmod(n){await api("/api/refmods/"+encodeURIComponent(n),{method:"DELETE"});loadRefmods()}
const dz=$("dropZone");
dz.addEventListener("dragover",e=>{e.preventDefault();dz.classList.add("hot")});
dz.addEventListener("dragleave",()=>dz.classList.remove("hot"));
dz.addEventListener("drop",async e=>{e.preventDefault();dz.classList.remove("hot");await uploadFiles(e.dataTransfer.files)});
async function uploadFiles(files){
  if(!files||!files.length)return;
  const fd=new FormData();[...files].forEach(f=>fd.append("files",f));
  try{const r=await api("/api/upload",{method:"POST",body:fd});
    const box=$("uploadList");
    r.items.forEach(it=>{const s=document.createElement("span");s.className="mchip";
      s.innerHTML=`<span class="nm">${esc(it.name)}</span><span class="muted">${it.kb}KB${it.w?" · "+it.w+"x"+it.h:""}</span>`;box.appendChild(s)});
    toast("已上傳 "+r.items.length+" 個")}catch(e){toast("上傳失敗:"+e.message,true)}
}

/* ---------- sys: settings / doctor / downloads / quantize ---------- */
async function loadSettings(){
  S=await api("/api/settings");
  const fill=(id,opts,def)=>{const s=$(id);if(!s)return;s.innerHTML="";
    (opts||[]).forEach(o=>{const v=typeof o==="string"?o:o.v,t=typeof o==="string"?o:o.t;
      const e=document.createElement("option");e.value=v;e.textContent=t;s.appendChild(e)});
    if(def!=null){const o=[...s.options].find(x=>String(x.value)===String(def));if(o)s.value=def}};
  const sv=(id,v)=>{if($(id))$(id).value=v==null?"":v};
  fill("f-mp",S.megapixels,S.default_mp);fill("s-mp",S.megapixels,S.default_mp);
  fill("s-imgmp",S.img_megapixels,S.default_img_mp);
  fill("f-vram",S.vram_choices,S.vram_budget);fill("s-vram",S.vram_choices,S.vram_budget);
  fill("s-aspect",S.aspects,S.default_aspect);
  fill("s-audio",["generate","forced","none"],S.default_audio);
  fill("s-pixfmt",["yuv420p","yuv444p"],S.pix_fmt);
  fill("s-pv",["off","auto","on"],S.preview_mode);
  const ss=$("f-sampler");
  ss.innerHTML=(S.samplers||[]).map(s=>`<option value="${s}">${s==="res_2s"?s+" 🆕(新引擎)":s}</option>`).join("");
  ss.value="auto";
  [["f-ditq","dit","dit_quant"],["f-attnq","attn","attn_quant"],["f-attnqd","attn-dense","attn_dense_quant"],
   ["f-attnsq","attn-sparse","attn_sparse_quant"],["f-vaeencq","vae-video-enc","vae_enc_quant"],
   ["f-vaeq","vae-video-dec","vae_dec_quant"],["f-textq","text","text_quant"]]
   .forEach(([id,part,key])=>fill(id,(S.quant_parts||{})[part]||["auto"],S[key]));
  const asp=$("f-aspect");asp.innerHTML="";
  (S.aspects||[]).forEach(a=>{const b=document.createElement("button");b.textContent=a;
    if(a===S.default_aspect)b.classList.add("on");
    b.onclick=()=>{asp.querySelectorAll("button").forEach(x=>x.classList.remove("on"));b.classList.add("on");updatePlan()};
    asp.appendChild(b)});
  sv("s-engine",S.engine_path);sv("s-models",S.models_dir);sv("s-tmodel",S.tela_models_dir);
  sv("s-tcache",S.tela_cache);sv("s-ffmpeg",S.ffmpeg_path);
  sv("s-seconds",S.default_seconds);sv("s-steps",S.default_steps);sv("s-crf",S.crf);
  sv("s-vckpt",S.video_checkpoint);sv("s-rckpt",S.ref2va_checkpoint);sv("s-ickpt",S.image_checkpoint);
  sv("s-rmk1",S.remake_checkpoint);sv("s-rmk2",S.remake_checkpoint_edit);
  sv("s-ram",S.ram_budget);sv("s-gpulimit",S.gpu_limit);sv("s-sc",S.step_cache);sv("s-ec",S.encode_cache);
  sv("s-cg",S.cuda_graph);sv("s-qkv",S.qkv_chunk);sv("s-pc",S.preload_codecs);sv("s-gpu",S.gpu_device);
  sv("s-spill",S.spill_dir);sv("s-odir",S.output_dir);sv("s-oname",S.output_name);
  if($("s-ow"))$("s-ow").value=S.overwrite?"1":"0";
  sv("s-srvlisten",S.serve_listen);sv("s-srvport",S.serve_port);sv("s-srvkey",S.serve_api_key);
  sv("s-srvckpt",S.serve_checkpoint);sv("s-srvpreset",S.serve_preset);
  sv("s-llmbase",S.llm_api_base);sv("s-llmkey",S.llm_api_key);sv("s-llmmodel",S.llm_model);
  MODELS=await api("/api/models");
  const ck=[{v:"",t:"(預設 — 依模式)"}].concat((MODELS.checkpoints||[]).map(c=>({v:c.name,t:`${c.name.slice(0,48)} (${c.gb}GB)`})));
  fill("f-ckpt",ck,S.video_checkpoint);
  renderLoraRows();renderKnotsBtns();loadPresets();loadRecipesAll();
}
async function saveSettings(){
  const num=(id,d)=>{const v=parseFloat($(id).value);return isNaN(v)?d:v};
  const t=id=>$(id)?$(id).value.trim():"";
  const patch={engine_path:t("s-engine"),models_dir:t("s-models"),
    tela_models_dir:t("s-tmodel"),tela_cache:t("s-tcache"),ffmpeg_path:t("s-ffmpeg"),
    gpu_device:num("s-gpu",0),vram_budget:$("s-vram").value,ram_budget:$("s-ram").value,
    default_seconds:num("s-seconds",5),default_aspect:$("s-aspect").value,
    default_mp:$("s-mp").value,default_img_mp:$("s-imgmp").value,
    default_audio:$("s-audio").value,default_steps:num("s-steps",8),
    default_preset:$("s-preset").value,crf:num("s-crf",16),
    pix_fmt:$("s-pixfmt").value,preview_mode:$("s-pv").value,
    video_checkpoint:t("s-vckpt"),ref2va_checkpoint:t("s-rckpt"),image_checkpoint:t("s-ickpt"),
    remake_checkpoint:t("s-rmk1"),remake_checkpoint_edit:t("s-rmk2"),
    step_cache:$("s-sc").value,encode_cache:$("s-ec").value,cuda_graph:$("s-cg").value,
    qkv_chunk:$("s-qkv").value,preload_codecs:$("s-pc").value,gpu_limit:$("s-gpulimit").value,
    spill_dir:t("s-spill"),output_dir:t("s-odir"),output_name:t("s-oname"),
    overwrite:$("s-ow").value==="1",
    serve_listen:t("s-srvlisten"),serve_port:num("s-srvport",8765),serve_api_key:t("s-srvkey"),
    serve_checkpoint:t("s-srvckpt"),serve_preset:t("s-srvpreset"),
    llm_api_base:t("s-llmbase"),llm_api_key:t("s-llmkey"),llm_model:t("s-llmmodel")};
  try{await post("/api/settings",patch);toast("已儲存(預設值立即生效)");loadStatus();loadModelCheck()}
  catch(e){toast("儲存失敗:"+e.message,true)}
}
async function llmTest(){
  $("llm-out").textContent="測試中…";
  const r=await post("/api/llm/test",{});
  $("llm-out").innerHTML=r.ok?`<span class="ok">✓ 連線成功</span> 模型:${esc((r.models||[]).slice(0,6).join(", "))}`:`<span class="bad">✗ ${esc(r.error)}</span>`;
}
async function loadModelCheck(){
  const m=await api("/api/models");
  $("modelCheck").innerHTML=m.missing&&m.missing.length?
    `<span class="mid">⚠ 缺:<br>${m.missing.map(esc).join("<br>⚠ ")}</span>`:
    `<span class="ok">✓ 關鍵模型齊全(${esc(m.models_dir)})</span>`;
  $("modelDump").textContent="CKPT:\n"+(m.checkpoints||[]).map(c=>c.name+" "+c.gb+"GB").join("\n")+
    "\n\nLORA:\n"+(m.loras||[]).map(c=>c.name+" "+c.gb+"GB").join("\n")+
    "\n\nENC:\n"+(m.text_encoders||[]).map(c=>c.name).join("\n")+
    "\n\nVAE:\n"+(m.vaes||[]).map(c=>c.name).join("\n")+
    "\n\nREFMODS:\n"+(m.refmods||[]).map(c=>c.name).join("\n")+
    "\n\nACT-SCALES:\n"+(m.act_scales||[]).map(c=>c.name).join("\n");
}
async function loadDoctor(force){
  $("doctor-kv").innerHTML='<div class="k">狀態</div><div class="v muted">檢查中…(約 20-60 秒)</div>';
  try{
    const q=[];if(force)q.push("force=1");
    if($("d-device").value!=="")q.push("device="+$("d-device").value);
    if($("d-models").value.trim())q.push("models_dir="+encodeURIComponent($("d-models").value.trim()));
    const d=await api("/api/doctor"+(q.length?"?"+q.join("&"):""));
    const j=d.json||{},g=j.gpu||{},h=j.host||{},md=j.models||{},me=j.media||{},bk=j.build||{};
    const miss=(md.missing_components||[]).length;
    const rows=[
      ["引擎",`v${j.version||"?"} ${j.ok?'<span class="ok">✓</span>':'<span class="bad">✗</span>'} <span class="muted">${esc(d.engine.path||"")}</span>`],
      ["GPU",`${esc(g.name||"?")} (sm_${g.cc||"?"}) <span class="${g.support==="supported"?"ok":"bad"}">${g.support||"?"}</span>`],
      ["VRAM(CUDA)",`<span class="${(g.vram_free_mb||0)>6000?"ok":"mid"}">${g.vram_free_mb?(g.vram_free_mb/1024).toFixed(1)+"GB 空閒":"?"}</span> / ${g.vram_total_mb?(g.vram_total_mb/1024).toFixed(0)+"GB":"?"}`],
      ["RAM",`${h.ram_avail_mb?(h.ram_avail_mb/1024).toFixed(1)+"GB":"?"} / ${h.ram_total_mb?(h.ram_total_mb/1024).toFixed(0)+"GB":"?"}`],
      ["CUDA",bk.cuda_toolkit||"?"],["ffmpeg",`${me.ffmpeg?"✓":"✗"} / ${me.ffprobe?"✓":"✗"}`],
      ["模型",(md.checkpoints||[]).length+" ckpt · "+(md.loras||[]).length+" lora · 缺 "+miss]];
    $("doctor-kv").innerHTML=rows.map(r=>`<div class="k">${r[0]}</div><div class="v">${r[1]}</div>`).join("");
    $("doctor-raw").textContent=d.raw||JSON.stringify(j,null,2);
  }catch(e){$("doctor-kv").innerHTML=`<div class="k">錯誤</div><div class="v bad">${esc(e.message)}</div>`}
  loadStatus();
}
async function checkFeatures(){
  $("featureCheck").innerHTML='<div class="muted">檢查中…</div>';
  try{
    const d=await api("/api/check-features");
    if(d.error){$("featureCheck").innerHTML=`<div class="bad">${esc(d.error)}</div>`;return}
    const cov=d.coverage_percent;
    const covColor=cov>=80?"ok":cov>=60?"mid":"bad";
    let html=`<div style="margin-bottom:12px"><b>功能覆蓋率:<span class="${covColor}">${cov}%</span></b> (${d.available_features}/${d.total_features} 可用)</div>`;
    html+=`<div style="margin-bottom:10px;font-size:12px"><b>模型統計:</b> ${d.models_summary.checkpoints} ckpt · ${d.models_summary.loras} lora · ${d.models_summary.vaes} vae · ${d.models_summary.text_encoders} enc · ${d.models_summary.refmods} refmod · ${d.models_summary.presets} preset</div>`;
    if(d.missing&&d.missing.length){
      html+=`<div style="margin-bottom:10px"><b>缺少模型:</b><br><span class="bad">${d.missing.map(esc).join("<br>")}</span></div>`;
    }
    html+=`<div style="max-height:400px;overflow-y:auto">`;
    Object.entries(d.features).forEach(([key,f])=>{
      const icon=f.available?'<span class="ok">✓</span>':'<span class="bad">✗</span>';
      html+=`<div style="margin-bottom:8px;padding:6px;background:var(--bg2);border-radius:4px">
        <div><b>${icon} ${esc(f.name)}</b></div>
        <div class="muted" style="font-size:11px;margin-top:2px">需要: ${f.required.map(esc).join(" · ")}</div>`;
      if(!f.available&&f.details.note){
        html+=`<div class="bad" style="font-size:11px;margin-top:2px">⚠ ${esc(f.details.note)}</div>`;
      }
      html+=`</div>`;
    });
    html+=`</div>`;
    $("featureCheck").innerHTML=html;
  }catch(e){$("featureCheck").innerHTML=`<div class="bad">${esc(e.message)}</div>`}
}
async function loadDownloads(){
  const r=await api("/api/downloads/catalog");
  const groups={};
  r.items.forEach(it=>{const g=it.group||"optional";(groups[g]=groups[g]||[]).push(it)});
  $("dlList").innerHTML=["required","calibrated","optional"].filter(g=>groups[g]).map(g=>
    `<div class="dlgroup"><b>${esc((groups[g][0]||{}).group_label||g)}</b>`+
    groups[g].map(it=>`<div class="slot" style="margin-top:8px">
      <b style="font-size:12.5px">${esc(it.label)}</b> <span class="muted">~${it.gb}GB</span>
      <div style="margin-top:6px;display:flex;gap:8px;align-items:center;flex-wrap:wrap">
        ${it.complete?'<span class="ok" style="font-size:12px">✓ 已齊全</span>':`<button class="btn sm" onclick="startDl('${it.id}')">⬇ 下載</button>`}
        <span class="muted" style="font-size:11px">${it.missing.length?("缺:"+it.missing.map(esc).join(", ")):""}</span></div>
      <div class="muted" style="font-size:11px;margin-top:4px">${esc(it.note||"")} · ${esc(it.repo)}</div></div>`).join("")+"</div>").join("");
}
async function startDl(id){
  try{const r=await post("/api/downloads/start",{catalog_id:id});
    toast("下載任務已入列 x"+r.tasks.length+"(非 GPU,可與其他任務並行)");
    document.querySelector('nav button[data-tab="queue"]').click()}
  catch(e){toast("失敗:"+e.message,true)}
}
async function fillQuantCkpt(){
  if(!MODELS)MODELS=await api("/api/models");
  $("q-ckpt").innerHTML=(MODELS.checkpoints||[]).filter(c=>/h3|singularity|fasth3|viggle|anyflow/i.test(c.name)).map(c=>`<option>${esc(c.name)}</option>`).join("");
  $("q-act").innerHTML='<option value="">(自動 — 引擎 assets/)</option>'+
    (MODELS.act_scales||[]).map(a=>`<option value="${esc(a.file)}">${esc(a.name)}</option>`).join("");
}
function collectQuantizeParams(){
  const body={checkpoint:$("q-ckpt").value,format:$("q-fmt").value,confirm:true};
  const put=(k,id)=>{const v=$(id).value.trim();if(v)body[k]=v};
  put("output","q-out");put("act_scales","q-act");put("hessians","q-hes");put("hadamard","q-had");
  const lb=$("q-lora").value.trim();if(lb)body.lora_bake=lb.split(",").map(x=>x.trim()).filter(Boolean);
  return body;
}
function updateQuantizePlan(){
  const p=collectQuantizeParams();
  const box=$("q-cmd-box");
  if(!p.checkpoint){box.style.display="none";return}
  post("/api/preview-cmd",{kind:"quantize",params:p}).then(r=>{
    if(r.error){box.textContent="錯誤:"+r.error;box.style.display="";return}
    box.textContent=r.cmd_display;box.style.display="";
  }).catch(()=>{box.style.display="none"});
}
async function doQuantize(){
  if(!confirm("量化是重 GPU 任務,可能數十～上百分鐘。確認?"))return;
  const body=collectQuantizeParams();
  body.confirm=true;
  try{await post("/api/quantize",body);
    toast("量化已入列");document.querySelector('nav button[data-tab="queue"]').click()}
  catch(e){toast("失敗:"+e.message,true)}
}

/* ---------- serve ---------- */
async function loadServeStatus(){
  try{const s=await api("/api/serve/status");
    const p=s.probe||{};
    $("srv-status").innerHTML=s.running?
      `<span class="badge running">RUNNING</span><span class="chip">PID <b>${s.pid}</b></span>
       <span class="chip"><b>${esc(s.url)}</b></span><span class="chip">運行 ${fmtE(s.uptime_s)}</span>
       ${s.api_key?'<span class="chip">🔑 已設 API Key</span>':""}
       ${p.reachable?`<span class="chip ok">✓ ${esc(p.endpoint||"")}</span>`:`<span class="chip mid">… 探測中</span>`}
       ${(p.models||[]).length?`<span class="chip">models: ${esc(p.models.join(", "))}</span>`:""}`:
      `<span class="badge queued">STOPPED</span>${s.cmd?`<span class="muted" style="font-size:11px">${esc(s.cmd.slice(0,90))}</span>`:""}`
    $("srv-start-btn").style.display=s.running?"none":"";
    $("srv-stop-btn").style.display=s.running?"":"none";
  }catch(e){$("srv-status").innerHTML=`<span class="bad">${esc(e.message)}</span>`}
}
function svBody(){
  const b={};const put=(k,v)=>{if(v!=null&&String(v).trim()!=="")b[k]=String(v).trim()};
  put("listen",$("sv-listen").value);put("port",$("sv-port").value);
  put("checkpoint",$("sv-ckpt").value);put("preset",$("sv-preset").value);
  put("api_key",$("sv-key").value);put("crf",$("sv-crf").value);put("pix_fmt",$("sv-pixfmt").value);
  put("extra_args",$("sv-extra").value);return b;
}
function updateServePlan(){
  const p=svBody();
  const box=$("sv-cmd-preview");
  post("/api/preview-cmd",{kind:"serve",params:p}).then(r=>{
    if(r.error){box.textContent="錯誤:"+r.error;return}
    box.textContent=r.cmd_display;
  }).catch(()=>{box.textContent="—"});
}
async function serveStart(){
  try{const r=await post("/api/serve/start",svBody());
    if(r.ok){toast("serve 啟動中(載入權重需時)→ "+(r.url||""));setTimeout(loadServeStatus,2000)}
    else toast(r.error||"啟動失敗",true)}catch(e){toast(e.message,true)}
}
async function serveStop(){
  if(!confirm("停止 serve?(釋放常駐 GPU)"))return;
  try{const r=await post("/api/serve/stop",{});toast(r.note||"done");loadServeStatus()}
  catch(e){toast(e.message,true)}
}
async function loadServeLogs(){
  try{const r=await api("/api/serve/logs?lines=150");$("srv-log").textContent=r.log||"—";$("srv-log").scrollTop=1e9}
  catch(e){$("srv-log").textContent=String(e.message)}
}

/* ---------- MCP ---------- */
async function loadMcpTools(){
  try{const r=await post("/mcp",{jsonrpc:"2.0",id:1,method:"tools/list",params:{}});
    const tools=(r.result&&r.result.tools)||[];
    $("mcp-tools").innerHTML="<tr><th>工具</th><th>說明</th></tr>"+tools.map(t=>`<tr><td>${esc(t.name)}</td><td class="muted">${esc((t.description||"").slice(0,80))}</td></tr>`).join("");
    $("mcp-url").textContent=location.origin+"/mcp";
    $("cfg-http").textContent=JSON.stringify({mcpServers:{kietela:{url:location.origin+"/mcp"}}},null,2);
    $("cfg-stdio").textContent=JSON.stringify({mcpServers:{kietela:{command:"python",args:["D:\\Projects\\KIE_TELA\\mcp_stdio_bridge.py","--url",location.origin+"/mcp"]}}},null,2);
  }catch(e){$("mcp-tools").innerHTML=`<tr><td class="bad">${esc(e.message)}</td></tr>`}
}
async function testMcp(){
  $("mcp-test-out").style.display="block";$("mcp-test-out").textContent="呼叫中…";
  try{const r=await post("/mcp",{jsonrpc:"2.0",id:2,method:"tools/call",params:{name:"kietela_capabilities",arguments:{}}});
    $("mcp-test-out").textContent=JSON.stringify(r,null,2)}catch(e){$("mcp-test-out").textContent="錯誤:"+e.message}
}

/* ---------- status & polling ---------- */
async function loadStatus(){
  try{const s=await api("/api/status");
    const g=s.gpu||{},engOk=s.engine&&s.engine.ok;
    const vt=s.vram_free_cuda_mb!=null?`<b>${(s.vram_free_cuda_mb/1024).toFixed(1)}</b>GB CUDA空閒`:(g.free_mib!=null?`<b>${(g.free_mib/1024).toFixed(1)}</b>GB`:"?");
    $("statusPill").innerHTML=
      `<span class="chip">引擎 <b class="${engOk?"ok":"bad"}">${engOk?"v"+(s.engine.version||"?"):"未找到"}</b></span>`+
      (g.name?`<span class="chip">${esc(g.name)} · ${vt}</span>`:"")+
      (s.serve&&s.serve.running?`<span class="chip ok">🖧 serve <b>ON</b></span>`:"")+
      `<span class="chip">佇列 <b>${s.queue.queued+s.queue.running}</b></span>`+
      `<button class="btn sm" onclick="document.body.classList.toggle('light');localStorage.ktTheme=document.body.classList.contains('light')?'light':''">☀/☾</button>`;
  }catch(e){}
}
setInterval(()=>{if(currentTab==="queue")loadQueue();if(currentTab==="serve")loadServeStatus();loadStatus()},3000);

/* ---------- init ---------- */
(async()=>{
  try{await loadSettings();loadStatus();$("f-seconds").dispatchEvent(new Event("input"));updatePlan()}
  catch(e){toast("初始化失敗:"+e.message,true)}
})();
