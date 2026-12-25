// ytdl Popup — 显性提醒与管理面板（纯原生 JS，无构建链）
// 职责：健康状态展示、任务列表轮询渲染、断点续传、放弃/取消清理。
// 严禁：解析视频流、持久化 Cookie、打印 Cookie 内容。

const API_BASE = "http://127.0.0.1:18923";
const TASKS_POLL_MS = 1500;   // 弹窗打开期间每 1.5s 轮询 /tasks
const HEALTH_POLL_MS = 5000;  // 顶部栏健康状态每 5s 刷新

const STATUS_LABEL = {
  queued: "排队中",
  downloading: "下载中",
  completed: "已完成",
  failed: "已失败",
  cancelled: "已取消",
};

const ERROR_REASON = {
  AUTH_EXPIRED: "登录态已过期或需要登录，请刷新原网页后点击断点续传",
  NETWORK: "网络连接或代理中断，请检查网络/代理后点击断点续传",
  DISK_FULL: "目标磁盘剩余空间不足，请清理空间后重试",
  UNAVAILABLE: "视频已删除、私密或暂不支持该链接",
  INTERRUPTED: "后台异常中断，已保留下载进度，可断点续传",
  UNKNOWN: "下载失败，请查看错误详情",
};

const STATUS_RANK = { failed: 0, downloading: 1, queued: 1, completed: 2, cancelled: 3 };

const els = {
  dot: document.getElementById("backend-dot"),
  status: document.getElementById("backend-status"),
  detail: document.getElementById("backend-detail"),
  currentBtn: document.getElementById("btn-current"),
  list: document.getElementById("task-list"),
  empty: document.getElementById("empty-hint"),
};

let tasksTimer = null;
let healthTimer = null;

async function fetchJson(url, options) {
  const res = await fetch(url, options);
  if (!res.ok) {
    const err = new Error("HTTP " + res.status);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024;
    i++;
  }
  return (value >= 100 ? value.toFixed(0) : value.toFixed(1)) + " " + units[i];
}

function proxyText(available) {
  return available ? "代理已连接" : "直连模式";
}

// ---------- 顶部栏：后端在线状态 / yt-dlp 版本 / 代理探测 ----------
async function refreshHealth() {
  try {
    const data = await fetchJson(API_BASE + "/health", { cache: "no-store" });
    els.dot.className = "dot dot-on";
    els.status.textContent = "后端在线";
    els.detail.textContent =
      "yt-dlp " + (data.yt_dlp_version || "unknown") + " · " +
      proxyText(Boolean(data.proxy_available));
  } catch (err) {
    els.dot.className = "dot dot-off";
    els.status.textContent = "后端离线";
    els.detail.textContent = "本地服务未启动或不可达";
  }
}

// ---------- 任务列表 ----------
function sortTasks(items) {
  return items.slice().sort((a, b) => {
    const rankDiff = (STATUS_RANK[a.status] ?? 9) - (STATUS_RANK[b.status] ?? 9);
    if (rankDiff !== 0) return rankDiff;
    return String(b.updated_at || "").localeCompare(String(a.updated_at || ""));
  });
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function buildCard(task) {
  const card = el("div", "card");
  if (task.status === "failed") card.classList.add("card-failed");
  else if (task.status === "downloading" || task.status === "queued") card.classList.add("card-active");
  else if (task.status === "completed") card.classList.add("card-done");

  // 头部：标题 + 状态徽标
  const head = el("div", "card-head");
  const title = el("div", "card-title", task.title || task.url);
  const chip = el("span", "chip", STATUS_LABEL[task.status] || task.status);
  if (task.status === "failed") chip.classList.add("chip-failed");
  else if (task.status === "downloading" || task.status === "queued") chip.classList.add("chip-active");
  else if (task.status === "completed") chip.classList.add("chip-done");
  else chip.classList.add("chip-cancelled");
  head.append(title, chip);
  card.append(head);

  card.append(el("div", "card-domain", task.domain || ""));

  // 进度条（未知总大小时用占位条）
  const progress = Math.max(0, Math.min(100, Number(task.progress) || 0));
  const outer = el("div", "progress-outer");
  const inner = el("div", "progress-inner");
  inner.style.width = (task.total_bytes > 0 ? progress : 100) + "%";
  outer.appendChild(inner);
  card.appendChild(outer);

  const downloadedText =
    (Number(task.downloaded_bytes) > 0 ? formatBytes(task.downloaded_bytes) : "0 B") +
    (task.total_bytes > 0 ? " / " + formatBytes(task.total_bytes) : "");
  const meta = el("div", "meta-row");
  meta.append(
    el("span", null, downloadedText + (task.total_bytes > 0 ? " · " + progress.toFixed(0) + "%" : "")),
    el("span", null, formatSpeed(task.speed_text)),
  );
  card.appendChild(meta);

  // 失败卡片：错误码 + 中文原因 + 已下体积/进度 + 断点续传 / 放弃并清理
  if (task.status === "failed") {
    const box = el("div", "error-box");
    box.append(el("div", "error-code", task.error_code || "UNKNOWN"));
    box.append(
      el("div", "error-message", task.error_message || ERROR_REASON[task.error_code] || ERROR_REASON.UNKNOWN)
    );
    card.appendChild(box);

    const actions = el("div", "card-actions");
    const retryBtn = el("button", "btn btn-failed", "断点续传");
    retryBtn.type = "button";
    retryBtn.addEventListener("click", () => retryTask(task, retryBtn));
    const delBtn = el("button", "btn btn-danger", "放弃并清理");
    delBtn.type = "button";
    delBtn.addEventListener("click", () => deleteTask(task, delBtn));
    actions.append(retryBtn, delBtn);
    card.appendChild(actions);
  }

  // 进行中/排队中：取消并清理
  if (task.status === "downloading" || task.status === "queued") {
    const actions = el("div", "card-actions");
    const delBtn = el("button", "btn btn-danger", "取消并清理");
    delBtn.type = "button";
    delBtn.addEventListener("click", () => deleteTask(task, delBtn));
    actions.appendChild(delBtn);
    card.appendChild(actions);
  }

  return card;
}

async function refreshTasks() {
  let items = [];
  try {
    const data = await fetchJson(API_BASE + "/tasks", { cache: "no-store" });
    items = (data && data.items) || [];
  } catch (err) {
    // 后端不可达：列表区显性提示，不静默留白
    els.list.innerHTML = "";
    els.empty.style.display = "block";
    els.empty.textContent = "无法连接本地后端，请确认服务已启动";
    return;
  }
  els.list.innerHTML = "";
  els.empty.style.display = items.length ? "none" : "block";
  for (const task of sortTasks(items)) {
    els.list.appendChild(buildCard(task));
  }
}

// ---------- 操作 ----------
function notifyBackground() {
  try {
    chrome.runtime.sendMessage({ type: "refresh-badge" });
  } catch (err) {
    // Service Worker 休眠未唤醒时忽略，角标会由 alarms 轮询自愈
  }
}

function formatSpeed(text) {
  if (!text) return "";
  const s = String(text).trim();
  if (s === "" || s === "0") return "";
  if (s.indexOf("/") !== -1) return s; // 已是人类可读单位
  const n = Number(s);
  if (!isNaN(n) && isFinite(n)) {
    const units = ["B/s", "KB/s", "MB/s", "GB/s"];
    let v = n;
    let i = 0;
    while (v >= 1024 && i < units.length - 1) {
      v /= 1024;
      i++;
    }
    return v.toFixed(1) + " " + units[i];
  }
  return s;
}

// 短链/别名域名映射（与 background.js 保持一致，避免短链抓空 Cookie）。
const ALIAS_TARGETS = {
  "x.com": ["https://x.com/", "https://twitter.com/"],
  "twitter.com": ["https://x.com/", "https://twitter.com/"],
  "t.co": ["https://x.com/", "https://twitter.com/"],
  "youtu.be": ["https://www.youtube.com/"],
  "b23.tv": ["https://www.bilibili.com/"],
  "redd.it": ["https://www.reddit.com/"],
  "vt.tiktok.com": ["https://www.tiktok.com/"],
  "vm.tiktok.com": ["https://www.tiktok.com/"],
};

function mirrorTwitterCookies(cookies) {
  const out = cookies.slice();
  const twitterNames = new Set(
    cookies
      .filter((c) => (c.domain || "").endsWith(".twitter.com"))
      .map((c) => c.name)
  );
  for (const c of cookies) {
    const dom = c.domain || "";
    if (dom.endsWith(".x.com") && (c.name === "auth_token" || c.name === "ct0")) {
      if (!twitterNames.has(c.name)) {
        out.push(Object.assign({}, c, { domain: ".twitter.com" }));
      }
    }
  }
  return out;
}

// 统一 Netscape cookies.txt 导出（与 background.js 保持一致）。
function cookiesToNetscape(cookies) {
  const lines = ["# Netscape HTTP Cookie File"];
  for (const c of cookies) {
    const includeSub = !c.hostOnly;
    let domain = c.domain || "";
    if (includeSub && !domain.startsWith(".")) domain = "." + domain;
    if (!includeSub && domain.startsWith(".")) domain = domain.slice(1);
    const expiration =
      typeof c.expirationDate === "number" && c.expirationDate > 0
        ? Math.floor(c.expirationDate)
        : 0;
    lines.push(
      [
        domain,
        includeSub ? "TRUE" : "FALSE",
        c.path || "/",
        c.secure ? "TRUE" : "FALSE",
        String(expiration),
        c.name || "",
        c.value || "",
      ].join("\t")
    );
  }
  return lines.join("\n") + "\n";
}

async function extractCookies(url) {
  try {
    let cookies = [];
    let host = "";
    try {
      host = new URL(url).hostname.toLowerCase();
    } catch (err) {
      host = "";
    }
    const targets = ALIAS_TARGETS[host];
    if (targets) {
      for (const t of targets) {
        const got = await chrome.cookies.getAll({ url: t });
        if (got) cookies = cookies.concat(got);
      }
      if (host === "x.com" || host === "twitter.com" || host === "t.co") {
        cookies = mirrorTwitterCookies(cookies);
      }
    } else {
      cookies = await chrome.cookies.getAll({ url });
    }
    return cookies && cookies.length ? cookiesToNetscape(cookies) : null;
  } catch (err) {
    return null;
  }
}

// 断点续传：自动重拉该链接最新 Cookie 后调用 /retry（解决 Cookie 过期刷新页面场景）
async function retryTask(task, btn) {
  btn.disabled = true;
  btn.textContent = "续传中…";
  try {
    const cookiesTxt = await extractCookies(task.url);
    await fetchJson(`${API_BASE}/tasks/${encodeURIComponent(task.id)}/retry`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cookies_txt: cookiesTxt }),
    });
    notifyBackground();
    await refreshTasks();
  } catch (err) {
    btn.disabled = false;
    btn.textContent = "断点续传";
    await refreshTasks();
  }
}

async function deleteTask(task, btn) {
  if (btn) {
    btn.disabled = true;
    btn.textContent = "清理中…";
  }
  try {
    await fetchJson(`${API_BASE}/tasks/${encodeURIComponent(task.id)}`, {
      method: "DELETE",
      cache: "no-store",
    });
    notifyBackground();
    await refreshTasks();
  } catch (err) {
    if (btn) {
      btn.disabled = false;
      btn.textContent = task.status === "failed" ? "放弃并清理" : "取消并清理";
    }
    await refreshTasks();
  }
}

// 「下载当前页面」：取当前激活标签页 URL + 标题提交
async function downloadCurrent() {
  els.currentBtn.disabled = true;
  els.currentBtn.textContent = "提交中…";
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || !tab.url || !/^https?:/i.test(tab.url)) {
      throw new Error("当前页面不是可下载的 http(s) 页面");
    }
    const cookiesTxt = await extractCookies(tab.url);
    const res = await fetch(API_BASE + "/tasks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: tab.url,
        cookies_txt: cookiesTxt,
        page_title: tab.title || null,
      }),
    });
    if (!res.ok) throw new Error("HTTP " + res.status);
    notifyBackground();
    await refreshTasks();
  } catch (err) {
    // 显性提醒：按钮文字回弹，错误状态由顶部栏离线指示与角标 OFF 兜底暴露
  } finally {
    els.currentBtn.disabled = false;
    els.currentBtn.textContent = "下载当前页面";
  }
}

// ---------- 轮询生命周期：打开即轮询，关闭即停止 ----------
function startPolling() {
  if (tasksTimer) return;
  refreshHealth();
  refreshTasks();
  tasksTimer = setInterval(refreshTasks, TASKS_POLL_MS);
  healthTimer = setInterval(refreshHealth, HEALTH_POLL_MS);
}

function stopPolling() {
  if (tasksTimer) clearInterval(tasksTimer);
  if (healthTimer) clearInterval(healthTimer);
  tasksTimer = null;
  healthTimer = null;
}

els.currentBtn.addEventListener("click", downloadCurrent);
window.addEventListener("unload", stopPolling);
startPolling();
