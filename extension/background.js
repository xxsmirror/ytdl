// ytdl background service worker (Manifest V3)
// 职责：右键菜单注册、按目标 URL 提取 Netscape Cookie、定时轮询本地状态更新角标。
// 严禁：解析视频流、持久化 Cookie、打印 Cookie 内容。

const API_BASE = "http://127.0.0.1:18923";
const ALARM_NAME = "ytdl-poll";
const POLL_MINUTES = 0.5;

const COLOR_FAILED = "#C84B31"; // 砖红：存在失败任务（最高优先级，常驻）
const COLOR_ACTIVE = "#3A6EA5"; // 沉稳蓝：进行中
const COLOR_OFF = "#9AA0A6";    // 灰：本地后端不可达

function setBadge(text, color) {
  chrome.action.setBadgeText({ text });
  chrome.action.setBadgeBackgroundColor({ color });
}

function clearBadge() {
  chrome.action.setBadgeText({ text: "" });
}

// 角标优先级：OFF > failed_count > active_count > 清空
async function refreshBadge() {
  let counts = null;
  try {
    const res = await fetch(API_BASE + "/tasks", { cache: "no-store" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    const data = await res.json();
    counts = (data && data.counts) || { active_count: 0, failed_count: 0 };
  } catch (err) {
    setBadge("OFF", COLOR_OFF);
    return;
  }
  if (counts.failed_count > 0) {
    setBadge(String(counts.failed_count), COLOR_FAILED);
  } else if (counts.active_count > 0) {
    setBadge(String(counts.active_count), COLOR_ACTIVE);
  } else {
    clearBadge();
  }
}

// 仅提取目标 URL 域名的 Cookie，转标准 Netscape cookies.txt（7 列 Tab 分隔）。
// session cookie 过期时间填 0。严禁导出其他域名 Cookie。
function cookiesToNetscape(cookies) {
  const lines = ["# Netscape HTTP Cookie File"];
  for (const c of cookies) {
    const domain = c.domain || "";
    const includeSubdomains = domain.startsWith(".") ? "TRUE" : "FALSE";
    const expiration =
      typeof c.expirationDate === "number" && c.expirationDate > 0
        ? Math.floor(c.expirationDate)
        : 0;
    const secure = c.secure ? "TRUE" : "FALSE";
    lines.push(
      [
        domain,
        includeSubdomains,
        c.path || "/",
        secure,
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
    const cookies = await chrome.cookies.getAll({ url });
    return cookies && cookies.length ? cookiesToNetscape(cookies) : null;
  } catch (err) {
    return null; // Cookie 提取失败不阻断提交，角标会显性反映后端状态
  }
}

async function submitDownload(url, pageTitle) {
  const cookiesTxt = await extractCookies(url);
  const res = await fetch(API_BASE + "/tasks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      url: url,
      cookies_txt: cookiesTxt,
      page_title: pageTitle || null,
    }),
  });
  if (!res.ok) throw new Error("提交失败：HTTP " + res.status);
  return res.json();
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: "ytdl-download-page",
      title: "使用 ytdl 下载此视频",
      contexts: ["page", "link", "video"],
    });
  });
  chrome.alarms.create(ALARM_NAME, { periodInMinutes: POLL_MINUTES });
  refreshBadge();
});

chrome.runtime.onStartup.addListener(refreshBadge);

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm && alarm.name === ALARM_NAME) refreshBadge();
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  const url = info.linkUrl || info.pageUrl || (tab && tab.url) || "";
  if (!url) return;
  try {
    await submitDownload(url, tab && tab.title ? tab.title : null);
  } catch (err) {
    // 不静默吞错：提交失败立即刷新角标，OFF / 红标会显性提示用户
  }
  refreshBadge();
});

// Popup 在提交/重试/删除后请求立即刷新角标（MV3 休眠期间也可靠）
chrome.runtime.onMessage.addListener((msg) => {
  if (msg && msg.type === "refresh-badge") refreshBadge();
});
