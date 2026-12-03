const form = document.getElementById("form");
const msg = document.getElementById("msg");
const go = document.getElementById("go");
const frame = document.getElementById("pdf");
const empty = document.getElementById("empty");
const download = document.getElementById("download");
const fileInput = document.getElementById("file");
const fileLabel = document.getElementById("fileLabel");
let currentUrl = null;

// live values next to sliders
document.querySelectorAll("output[data-for]").forEach((out) => {
  const input = form.elements[out.dataset.for];
  const show = () => {
    out.textContent = input.name === "slant" ? `${input.value}°` : Number(input.value).toFixed(1);
  };
  input.addEventListener("input", show);
  show();
});
// picking the colour swatch selects "custom"
form.elements.ink_custom.addEventListener("input", () => {
  form.querySelector('input[name="ink"][value="custom"]').checked = true;
});

fileInput.addEventListener("change", () => {
  const f = fileInput.files[0];
  fileLabel.textContent = f ? `Using ${f.name} (text box ignored). Click to change.` : "Or open a .txt file";
});

async function loadStatus() {
  const bank = document.getElementById("bank");
  try {
    const s = await (await fetch("/api/status")).json();
    const parts = [];
    if (s.characters) parts.push(`${s.characters} letters (${s.variants} samples)`);
    if (s.words) parts.push(`${s.words} whole words (${s.word_samples} samples)`);
    if (s.pieces) parts.push(`${s.pieces} word pieces`);
    bank.textContent = parts.length
      ? `Your handwriting: ${parts.join(", ")}. Anything missing uses the fallback font.`
      : "No handwriting samples yet, so a fallback font is used for now.";
  } catch {
    bank.textContent = "The local server isn't responding. Is app.py running?";
  }
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  msg.className = "msg";
  msg.textContent = "Writing…";
  go.disabled = true;
  try {
    const res = await fetch("/api/generate", { method: "POST", body: new FormData(form) });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `Server error ${res.status}`);
    }
    const blob = await res.blob();
    if (currentUrl) URL.revokeObjectURL(currentUrl);
    currentUrl = URL.createObjectURL(blob);
    const name = res.headers.get("X-Saved-As") || "handwritten.pdf";
    const isZip = name.endsWith(".zip");
    download.href = currentUrl;
    download.download = name;
    download.textContent = isZip ? "Save PNG images" : "Save PDF";
    download.hidden = false;
    if (!isZip) {
      frame.src = currentUrl;
      frame.hidden = false;
      empty.hidden = true;
    } else {
      download.click();
    }
    const pages = res.headers.get("X-Pages");
    const words = Number(res.headers.get("X-Real-Words") || 0);
    const pieces = Number(res.headers.get("X-Pieces") || 0);
    const letters = Number(res.headers.get("X-Letters") || 0);
    const total = words + pieces + letters || 1;
    const natural = Math.round(((words + pieces) / total) * 100);
    msg.textContent = `Done: ${pages} page${pages === "1" ? "" : "s"}, saved to output/${name}. ` +
      `${natural}% from your natural writing (${words} whole words, ${pieces} word pieces), ` +
      `${letters} single letters.`;
  } catch (err) {
    msg.className = "msg error";
    msg.textContent = err.message;
  } finally {
    go.disabled = false;
  }
});

const samples = document.getElementById("samples");
const sampleMsg = document.getElementById("sampleMsg");

samples.addEventListener("change", async () => {
  if (!samples.files.length) return;
  const data = new FormData();
  for (const f of samples.files) data.append("files", f);
  sampleMsg.className = "msg";
  sampleMsg.textContent = "Reading your handwriting…";
  try {
    const res = await fetch("/api/samples", { method: "POST", body: data });
    if (!res.ok) throw new Error(`Server error ${res.status}`);
    const out = await res.json();
    const lines = out.results.map((r) => `${r.file}: ${r.ok ? r.message : r.error}`);
    sampleMsg.className = out.results.some((r) => !r.ok) ? "msg error" : "msg";
    sampleMsg.textContent = lines.join("\n");
    loadStatus();
  } catch (err) {
    sampleMsg.className = "msg error";
    sampleMsg.textContent = err.message;
  } finally {
    samples.value = "";
  }
});

loadStatus();
