// Makes ComfyUI's own missing-models Download button download on the server.
//
// The stock panel builds an <a download target="_blank"> and lets the browser
// decide where the file lands. Clicking it here resolves the model through
// comfyui-model-downloader and starts a server-side transfer, so the file goes
// into its models/ subfolder. Progress shows in a strip in the corner.
// Anything the downloader cannot resolve falls back to the stock behaviour.

import { app } from "../../scripts/app.js";

const API = "/model_downloader";
const ROW = '[data-testid="missing-model-actions"]';
const ALL = '[data-testid="missing-model-download-all"]';
const ACTIVE = new Set(["queued", "running", "paused"]);

const MB = 1024 * 1024;

function fileName(href) {
  const tail = href.split(/[?#]/)[0].split("/").pop() || "";
  return decodeURIComponent(tail);
}

async function call(path, body) {
  const response = await fetch(API + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) throw new Error(`${path} responded ${response.status}`);
  return response.json();
}

// Model names are unique enough in one workflow to match a row by its file.
function matchingModel(missing, href) {
  const name = fileName(href);
  return missing.find((m) => m.downloadable && (m.url === href || m.name === name)) || null;
}

const style = document.createElement("style");
style.textContent = `
.doc-jobs { position: fixed; right: 16px; bottom: 16px; z-index: 1200; width: 320px;
  display: none; flex-direction: column; gap: 8px; padding: 10px; border-radius: 8px;
  background: rgba(18, 18, 18, .94); color: #eee; font: 12px system-ui, sans-serif;
  box-shadow: 0 6px 18px rgba(0, 0, 0, .45); }
.doc-jobs.open { display: flex; }
.doc-job-head { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
.doc-job-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.doc-job-cancel { background: none; border: 0; padding: 0; color: #9ad; cursor: pointer;
  font: inherit; flex: none; }
.doc-job-bar { height: 4px; border-radius: 2px; background: #3a3a3a; overflow: hidden; }
.doc-job-fill { height: 100%; width: 0; background: #4a9; transition: width .2s linear; }
.doc-job-note { color: #aaa; }
.doc-job-error .doc-job-note { color: #e88; }
`;
document.head.append(style);

const strip = document.createElement("div");
strip.className = "doc-jobs";

function describe(job) {
  if (job.status === "paused") return "Paused";
  if (job.status === "failed") return job.error || "Failed";
  if (!job.total) return `${(job.downloaded / MB).toFixed(0)} MB`;
  const percent = Math.min(100, Math.floor((job.downloaded / job.total) * 100));
  const speed = job.speed ? ` · ${(job.speed / MB).toFixed(0)} MB/s` : "";
  return `${percent}% of ${(job.total / MB).toFixed(0)} MB${speed}`;
}

function render(jobs) {
  const visible = jobs.filter((job) => ACTIVE.has(job.status) || job.status === "failed");
  strip.classList.toggle("open", visible.length > 0);
  strip.replaceChildren();

  for (const job of visible) {
    const row = document.createElement("div");
    row.className = job.status === "failed" ? "doc-job doc-job-error" : "doc-job";

    const head = document.createElement("div");
    head.className = "doc-job-head";
    const name = document.createElement("span");
    name.className = "doc-job-name";
    name.textContent = job.name;
    name.title = `models/${job.directory}/${job.name}`;
    const cancel = document.createElement("button");
    cancel.className = "doc-job-cancel";
    cancel.textContent = job.status === "failed" ? "Dismiss" : "Cancel";
    cancel.addEventListener("click", async () => {
      try {
        if (job.status === "failed") await call("/jobs/clear");
        else await call(`/jobs/${job.id}/cancel`);
      } catch (error) {
        console.warn("[download-on-click]", error);
      }
      refresh();
    });
    head.append(name, cancel);

    const bar = document.createElement("div");
    bar.className = "doc-job-bar";
    const fill = document.createElement("div");
    fill.className = "doc-job-fill";
    if (job.total) fill.style.width = `${Math.min(100, (job.downloaded / job.total) * 100)}%`;
    bar.append(fill);

    const note = document.createElement("div");
    note.className = "doc-job-note";
    note.textContent = describe(job);

    row.append(head, bar, note);
    strip.append(row);
  }

  if (!strip.isConnected) document.body.append(strip);
}

let timer = null;

async function refresh() {
  let jobs = [];
  try {
    jobs = (await (await fetch(`${API}/jobs`)).json()).jobs || [];
  } catch (error) {
    console.warn("[download-on-click] could not read jobs", error);
  }
  render(jobs);
  timer = jobs.some((job) => ACTIVE.has(job.status)) ? setTimeout(refresh, 1000) : null;
}

function watch() {
  clearTimeout(timer);
  timer = null;
  refresh();
}

// Capture phase, so the stock anchor opens nothing before we get to it.
document.addEventListener("click", async (event) => {
  const target = event.target;
  if (!(target instanceof Element)) return;
  // The downloader's own injected buttons handle their own clicks.
  if (target.closest(".mdl-inject-btn")) return;

  const all = target.closest(ALL);
  const link = target.closest("a[href]");
  const row = link && link.closest(ROW);
  if (!all && !row) return;

  event.preventDefault();
  event.stopPropagation();

  const workflow = app.graph && app.graph.serialize();
  if (!workflow) return;

  try {
    const missing = (await call("/missing", { workflow })).missing || [];
    const models = all
      ? missing.filter((model) => model.downloadable && model.url)
      : [matchingModel(missing, link.href)].filter(Boolean);
    if (!models.length) throw new Error("no downloadable model matched the click");
    await call("/download", { models });
    watch();
  } catch (error) {
    console.warn("[download-on-click] falling back to the browser:", error);
    if (link) window.open(link.href, "_blank");
  }
}, true);

app.registerExtension({ name: "comfyui.downloadOnClick" });
