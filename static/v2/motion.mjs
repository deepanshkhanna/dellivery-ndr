/**
 * Motion primitives for the exception desk. All truth (values, writes, ownership)
 * comes from the caller. No network operations, synthetic waits or progress %.
 */
const pending = new WeakMap(), metrics = new WeakMap(), loads = new WeakMap(), popups = new WeakMap();
const calm = () => globalThis.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches === true;
const ease = "cubic-bezier(.16,1,.3,1)";
const span = (cls, text) => {
  const el = document.createElement("span"); el.className = cls;
  if (text != null) el.textContent = text;
  return el;
};
function play(el, frames, duration, onFinish) {
  if (calm() || typeof el.animate !== "function") { onFinish?.(); return null; }
  const a = el.animate(frames, { duration, easing: ease });
  a.finished.then(() => onFinish?.(), () => onFinish?.());
  return a;
}
function restore(el, name, original) {
  if (original == null) el.removeAttribute(name);
  else el.setAttribute(name, original);
}

export function beginPending(button, label = "Working…") {
  pending.get(button)?.();
  const original = [...button.childNodes];
  const disabled = button.disabled, busy = button.getAttribute("aria-busy"), name = button.getAttribute("aria-label");
  const box = button.getBoundingClientRect();
  const copy = span("dxm-pending-label", label);
  const track = span("dxm-track"); track.setAttribute("aria-hidden", "true"); track.append(span("dxm-slug"));
  button.style.setProperty("--dxm-width", box.width + "px"); button.classList.add("dxm-pending");
  button.setAttribute("aria-busy", "true"); button.setAttribute("aria-label", label); button.disabled = true;
  button.replaceChildren(copy, track);
  const end = () => {
    if (pending.get(button) !== end) return;
    pending.delete(button); button.classList.remove("dxm-pending"); button.style.removeProperty("--dxm-width");
    restore(button, "aria-busy", busy); restore(button, "aria-label", name);
    button.disabled = disabled; button.replaceChildren(...original);
    // Tactile release only. Never signal transport success at request completion.
    play(button, [{ transform: "scale(.98)" }, { transform: "scale(1)" }], 130);
  };
  pending.set(button, end); return end;
}

function digitsByPlace(text) {
  const point = text.indexOf(".");
  let whole = [...(point < 0 ? text : text.slice(0, point))].filter(c => /[0-9]/.test(c)).length, frac = 0;
  return [...text].map((c,i) => /[0-9]/.test(c)
    ? { c, place: point < 0 || i < point ? --whole : --frac } : { c, place: null });
}
export function setMetric(el, value, formattedString) {
  const text = String(formattedString ?? value ?? "—");
  const numeric = value == null || value === "" ? NaN : Number(value);
  const old = metrics.get(el);
  if (old && Object.is(old.numeric,numeric) && old.text === text) return;
  metrics.set(el, { text, numeric });
  const enabled = old && !calm() && Number.isFinite(old.numeric) && Number.isFinite(numeric)
    && old.numeric !== numeric && old.text !== text && typeof el.animate === "function"
    && /^[-+%₹., 0-9]+$/.test(text) && /^[-+%₹., 0-9]+$/.test(old.text);
  if (!enabled) { el.textContent = text; return; }
  const prior = new Map(digitsByPlace(old.text).filter(x=>x.place!=null).map(x=>[x.place,x.c]));
  const reading = span("dxm-reading",text), view = span("dxm-number");
  view.setAttribute("aria-hidden","true");
  const animations = [], up = numeric>old.numeric;
  for (const {c,place} of digitsByPlace(text)) {
    if (place==null || prior.get(place)===c) { view.append(span("dxm-static",c)); continue; }
    const before = prior.get(place) ?? "\u00a0";
    const window = span("dxm-digit"), strip = span("dxm-strip");
    window.dataset.place = String(place); window.append(strip); view.append(window);
    const sequence = [before];
    if (before !== "\u00a0") {
      let step=Number(before);
      // At most two intervening glyphs; no count-up through fake KPI values.
      for(let k=0;k<2;k++) { step=(step+(up?1:9))%10; if (String(step)===c) break; sequence.push(String(step)); }
    }
    sequence.push(c); if(!up) sequence.reverse();
    for(const glyph of sequence) strip.append(span("dxm-glyph",glyph));
    const shift = "translateY(-" + ((sequence.length-1)*100/sequence.length) + "%)";
    strip.style.transform=up?shift:"translateY(0)";
    animations.push(() => play(strip, [{transform:up?"translateY(0)":shift},{transform:up?shift:"translateY(0)"}], 320));
  }
  el.replaceChildren(reading,view);
  const all = animations.map(run=>run()).filter(Boolean);
  Promise.allSettled(all.map(a=>a.finished)).then(()=>{ if(view.parentElement===el) el.textContent=text; });
}

function skeleton(host) {
  const ghost = span("dxm-skeleton"); ghost.setAttribute("aria-hidden","true");
  const rows = host.dataset.skeleton==="rows";
  for (let i=0;i<(rows?5:3);i++) {
    const line = span("dxm-skeleton-line"); line.append(span("dxm-block"),span("dxm-block"));
    ghost.append(line);
  }
  return ghost;
}
export function showSkeleton(container) {
  loads.get(container)?.cancel();
  const priorBusy=container.getAttribute("aria-busy"), ghost=skeleton(container);
  const oldPos=container.style.position;
  if(getComputedStyle(container).position==="static") container.style.position="relative";
  container.classList.add("dxm-loading"); container.setAttribute("aria-busy","true"); container.append(ghost);
  let painted=false, finished=false, frame=requestAnimationFrame(()=>{frame=requestAnimationFrame(()=>{painted=ghost.isConnected;});});
  function clean() {
    ghost.remove(); if (loads.get(container)!==owner) return;
    loads.delete(container); container.style.position=oldPos; container.classList.remove("dxm-loading");
    restore(container,"aria-busy",priorBusy);
  }
  function cancel(){cancelAnimationFrame(frame); finished=true; clean();}
  const owner={cancel}; loads.set(container,owner);
  return (contentEl) => {
    if (finished || loads.get(container)!==owner) return;
    finished=true; cancelAnimationFrame(frame); container.classList.remove("dxm-loading"); restore(container,"aria-busy",priorBusy);
    if(!painted || calm() || !contentEl || !container.isConnected) { clean(); return; }
    // The renderer may have replaced all the old children. Reuse only the
    // decorative layer, never stale customer text or old interactive controls.
    container.append(ghost); ghost.classList.add("dxm-ghost");
    play(ghost,[{opacity:.88},{opacity:0}],195,clean);
    if(contentEl!==container) play(contentEl,[{opacity:.42,transform:"translateY(3px)"},{opacity:1,transform:"none"}],190);
  };
}

export function openPopover(trigger,panel) {
  closePopover(trigger,panel,{restoreFocus:false});
  const abort=new AbortController(), native=typeof panel.showPopover==="function";
  const saved=panel.getAttribute("style"), savedPop=panel.getAttribute("popover");
  panel.hidden=false; panel.classList.add("dxm-popover");
  if(native){panel.setAttribute("popover","manual");panel.showPopover();}
  function place() {
    const a=trigger.getBoundingClientRect(), pad=8, gap=6;
    const below=innerHeight-a.bottom-gap-pad, above=a.top-gap-pad;
    panel.style.maxHeight="";
    const box=panel.getBoundingClientRect();
    const topSide=box.height>below && above>below;
    const maxH=Math.max(1,topSide?above:below);
    panel.style.maxHeight=maxH+"px";
    const h=Math.min(box.height,maxH),w=box.width;
    const align=getComputedStyle(trigger).direction==="rtl"?a.right-w:a.left;
    const x=Math.max(pad,Math.min(align,innerWidth-pad-w));
    const y=topSide?a.top-gap-h:a.bottom+gap;
    panel.style.left=x+"px";panel.style.top=y+"px";
    panel.style.setProperty("--dxm-ox",a.left+a.width/2-x+"px");
    panel.style.setProperty("--dxm-oy",a.top+a.height/2-y+"px");
    panel.dataset.dxmSide=topSide?"above":"below";
  }
  place();trigger.setAttribute("aria-expanded","true");
  // Position against untransformed layout during a scroll/resize.
  const a=play(panel,[{opacity:0,transform:"scale(.9) translateY("+ (panel.dataset.dxmSide==="above"?4:-4)+"px)"},{opacity:1,transform:"none"}],195);
  const reposition=()=>{if(a && a.playState==="running")a.finish();place();};
  window.addEventListener("resize",reposition,{signal:abort.signal});
  window.addEventListener("scroll",reposition,{capture:true,passive:true,signal:abort.signal});
  if(native) {
    // Manual top-layer popovers need an explicit useful focus target;
    // no focus is stolen on layout changes.
    const focus=panel.querySelector("input:not(:disabled),select:not(:disabled),button:not(:disabled),[tabindex='0']");
    focus?.focus({preventScroll:true});
  }
  const state={abort,saved,savedPop,native,a};popups.set(panel,state);
}
export function closePopover(trigger,panel,{restoreFocus=true}={}) {
  const state=popups.get(panel);
  if(state) {
    popups.delete(panel);state.abort.abort();state.a?.cancel();
    if(state.native && panel.matches(":popover-open"))panel.hidePopover();
    restore(panel,"style",state.saved);restore(panel,"popover",state.savedPop);
  }
  panel.classList.remove("dxm-popover");delete panel.dataset.dxmSide;
  trigger.setAttribute("aria-expanded","false"); panel.hidden=true;
  if(restoreFocus)trigger.focus({preventScroll:true});
}

let activeInk=null;
export function changeTheme(eventOrButton,apply) {
  if(typeof apply!=="function")throw Error("A theme update callback is required");
  activeInk?.();                 // Interrupt only the drawing, never the input.
  apply();                       // The new theme and pressed state are immediately truthful.
  if(calm() || globalThis.matchMedia?.("(forced-colors: active)")?.matches) return;
  const button=eventOrButton?.currentTarget??eventOrButton, rect=button?.getBoundingClientRect?.();
  const pointer=eventOrButton?.detail>0;
  const x=pointer&&Number.isFinite(eventOrButton.clientX)?eventOrButton.clientX:rect?rect.left+rect.width/2:innerWidth/2;
  const y=pointer&&Number.isFinite(eventOrButton.clientY)?eventOrButton.clientY:rect?rect.top+rect.height/2:0;
  const radius=Math.ceil(Math.hypot(Math.max(x,innerWidth-x),Math.max(y,innerHeight-y)));
  const veil=span("dxm-ink-veil"),wave=span("dxm-ink-wave");
  veil.setAttribute("aria-hidden","true");veil.inert=true;veil.append(wave);
  Object.assign(wave.style,{left:x+"px",top:y+"px",width:2*radius+"px",height:2*radius+"px"});
  document.body.append(veil);
  let animation;
  const finish=()=>{veil.remove();if(activeInk===stop)activeInk=null;};
  const stop=()=>{animation?.cancel();finish();};activeInk=stop;
  animation=play(wave,[
    {transform:"translate(-50%,-50%) scale(.015)",opacity:1},
    {transform:"translate(-50%,-50%) scale(.58)",opacity:.92,offset:.55},
    {transform:"translate(-50%,-50%) scale(1.04)",opacity:0}
  ],350,finish);
}

export function revealContent(el) {
  return play(el,[{opacity:.54,transform:"translateY(4px)"},{opacity:1,transform:"none"}],190);
}
export function revealCase(origin,pane) {
  if(!origin || !pane?.isConnected || calm())return;
  const a=typeof origin.getBoundingClientRect === "function" ? origin.getBoundingClientRect() : origin, b=pane.getBoundingClientRect();
  if(!a.width || !b.width)return;
  // Keep actionable pane text still. Carry a decorative outline from the source
  // case into the destination shell; no clones of private text, no input block.
  const outline=span("dxm-case-flight");outline.setAttribute("aria-hidden","true");
  Object.assign(outline.style,{left:b.left+"px",top:b.top+"px",width:b.width+"px",height:b.height+"px"});
  document.body.append(outline);
  const from="translate("+(a.left-b.left)+"px,"+(a.top-b.top)+"px) scale("+Math.min(1,a.width/b.width)+","+Math.min(1,a.height/b.height)+")";
  play(outline,[{transform:from,opacity:.45},{transform:"none",opacity:0}],260,()=>outline.remove());
  revealContent(pane);
}

