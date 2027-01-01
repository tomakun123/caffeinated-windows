"""The page the phone remote shows. Self-contained: nothing is loaded from the internet."""

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#171412">
<meta name="color-scheme" content="dark">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black">
<meta name="apple-mobile-web-app-title" content="Caffeinated">
<link rel="icon" href="icon.png">
<link rel="apple-touch-icon" href="icon.png">
<title>Caffeinated</title>
<style>
  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
  body { margin: 0; background: #171412; color: #f6f0ea; font: 16px/1.4 system-ui, sans-serif;
         padding: max(20px, env(safe-area-inset-top)) 16px max(20px, env(safe-area-inset-bottom)); }
  main { max-width: 440px; margin: 0 auto; }
  header { display: flex; align-items: center; gap: 12px; margin-bottom: 16px; }
  header img { width: 36px; height: 36px; }
  h1 { font-size: 18px; margin: 0; }
  h2 { font-size: 16px; margin: 0; }
  p { margin: 0; color: #ab9e94; font-size: 14px; }
  #link.bad { color: #ff8f80; }
  fieldset { border: 0; margin: 0; padding: 0; min-width: 0; transition: opacity .2s; }
  fieldset:disabled { opacity: .4; }
  section { background: #25201c; border-radius: 16px; padding: 16px; margin-bottom: 12px; }
  .row { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 14px; }
  .chips { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 14px; }
  button { font: inherit; font-weight: 600; color: #f6f0ea; background: #352d28; border: 0; border-radius: 12px;
           min-height: 48px; padding: 0 16px; touch-action: manipulation; cursor: pointer; }
  button:active { background: #433933; }
  button:focus-visible { outline: 2px solid #f6f0ea; outline-offset: 2px; }
  .big { min-height: 88px; font-size: 18px; }
  .on { background: #f2a65a; color: #241505; }
  .on:active { background: #f7b979; }
  [hidden] { display: none !important; }
  .stop { background: #ff8f80; color: #2b0d08; }
  .stop:active { background: #ffa599; }
  #clock { font-size: 32px; font-weight: 600; line-height: 1.2; font-variant-numeric: tabular-nums; }
</style>
</head>
<body>
<main>
  <header><img src="icon.png" alt=""><div><h1>Caffeinated</h1><p id="link" role="status">Connecting…</p></div></header>
  <fieldset id="controls" disabled>
    <section>
      <h2>Screens</h2><p id="screens">&nbsp;</p>
      <div class="grid">
        <button class="big on" data-do="screens_off">Turn off</button>
        <button class="big" data-do="screens_on">Turn on</button>
      </div>
    </section>
    <section>
      <div class="row"><div><h2>Keep awake</h2><div id="clock">Off</div></div>
        <button id="stop" data-do="stop">Stop</button></div>
      <div class="chips" id="chips"></div>
    </section>
    <section class="row">
      <div><h2>Cat mode</h2><p id="catnote">Locks the PC's keyboard</p></div>
      <button id="cat">Turn on</button>
    </section>
    <section>
      <div class="row"><div><h2>Shut down</h2><p id="offnote" role="status">Turns the PC off</p></div>
        <button id="off">Shut down</button></div>
      <div class="grid" id="offask" hidden>
        <button id="offno">Keep it on</button>
        <button id="offyes" class="stop">Yes, shut down</button>
      </div>
    </section>
  </fieldset>
</main>
<script>
const $ = id => document.getElementById(id);
let state = null, endsAt = null, busy = 0, seq = 0, asking = false;

function chipLabel(m) {
  if (m === null) return "No limit";
  const h = Math.floor(m / 60), r = m % 60;
  return !h ? m + " min" : r ? h + "h " + r + "m" : h + (h === 1 ? " hour" : " hours");
}

function drawClock() {
  if (!state) return;
  let text = state.awake ? "On" : "Off";
  if (endsAt !== null) {
    const s = Math.max(0, Math.ceil((endsAt - Date.now()) / 1000));
    const two = n => String(n).padStart(2, "0"), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
    text = h ? h + ":" + two(m) + ":" + two(s % 60) : m + ":" + two(s % 60);
  }
  $("clock").textContent = text;
}

function draw(s) {
  const presets = JSON.stringify(s.presets);
  if (!state || JSON.stringify(state.presets) !== presets) {
    $("chips").replaceChildren(...[null, ...s.presets].map(m => {
      const b = document.createElement("button");
      b.textContent = chipLabel(m);
      b.minutes = m;
      b.onclick = () => send("awake", m);
      return b;
    }));
    const n = $("chips").children.length;       // avoid a lone button on the last row
    $("chips").style.gridTemplateColumns = "repeat(" + (n === 2 || n === 4 ? 2 : 3) + ", 1fr)";
  }
  state = s;
  endsAt = s.left === null ? null : Date.now() + s.left * 1000;
  for (const b of $("chips").children) b.classList.toggle("on", s.awake && b.minutes === s.minutes);
  $("stop").hidden = !s.awake;
  $("screens").textContent = s.screens === "off" ? "Off now" : s.screens ? "On now" : "";
  $("cat").textContent = s.cat ? "Unlock" : "Turn on";
  $("cat").classList.toggle("on", s.cat);
  $("catnote").textContent = s.cat ? "Keyboard is locked" : "Locks the PC's keyboard";
  drawOff();
  drawClock();
}

function drawOff() {
  const left = state ? state.shutdown : null, pending = left !== null;
  if (pending) asking = false;
  $("offask").hidden = !asking;
  $("off").hidden = asking;
  $("off").textContent = pending ? "Cancel" : "Shut down";
  $("off").classList.toggle("on", pending);
  $("offnote").textContent = pending ? "Shutting down in " + left + "s"
    : asking ? "You can't turn it back on from here. Apps with unsaved work may stop it." : "Turns the PC off";
}

function connected(ok, message) {
  $("controls").disabled = !ok;
  $("link").textContent = message;
  $("link").className = ok ? "" : "bad";
}

async function call(path, options) {
  const mine = ++seq, stop = new AbortController(), timer = setTimeout(() => stop.abort(), 5000);
  try {
    const r = await fetch(path, { ...options, signal: stop.signal, cache: "no-store" });
    if (r.status === 404) return connected(false, "This link was reset. Scan the code on your PC again.");
    if (!r.ok) throw new Error(r.status);
    const s = await r.json();
    if (mine !== seq) return;             // a newer request is on its way
    draw(s);
    connected(true, "Connected to " + s.pc);
  } catch {
    if (mine === seq) connected(false, "Can't reach your PC. It may be off, asleep, or on another network.");
  } finally { clearTimeout(timer); }
}

async function send(action, value = null) {
  busy++;
  await call("do", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action, value }) });
  busy--;
}

document.querySelectorAll("[data-do]").forEach(b => b.onclick = () => send(b.dataset.do));
$("cat").onclick = () => send("cat", !state.cat);
$("off").onclick = () => {
  if (state.shutdown !== null) return send("cancel_shutdown");
  asking = true;
  drawOff();
};
$("offno").onclick = () => { asking = false; drawOff(); };
$("offyes").onclick = () => { asking = false; drawOff(); send("shutdown"); };
const poll = () => { if (!document.hidden && !busy) call("state"); };
document.addEventListener("visibilitychange", poll);
setInterval(drawClock, 500);
setInterval(poll, 2000);
poll();
</script>
</body>
</html>
"""
