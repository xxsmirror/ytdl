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

// 短链/别名域名映射：避免短链页面抓空 Cookie（仅拉取对应主站，不导出无关站点）。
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

// 将 X/Twitter 的 auth_token、ct0 从 .x.com 镜像到 .twitter.com（缺失时补一份），
// 解决 yt-dlp 走 twitter.com 域名鉴权拿不到登录态的问题。严禁打印任何 Cookie 值。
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

// 统一 Netscape cookies.txt 导出（7 列 Tab 分隔）。
// 严格对齐 domain 与 include_subdomains：includeSub = !c.hostOnly；
// includeSub 为 true 且 domain 不以 . 开头则补 .，反之去掉前导 .。
// expirationDate 必须取整（session cookie 填 0），严禁出现小数点。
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
    const secure = c.secure ? "TRUE" : "FALSE";
    lines.push(
      [
        domain,
        includeSub ? "TRUE" : "FALSE",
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
