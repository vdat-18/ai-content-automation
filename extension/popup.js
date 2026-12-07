// The top-level categories of TikTok Shop VN (name and id as in the links of its home page)
const CATEGORIES = [
  ["womenswear-underwear", 601152],
  ["phones-electronics", 601739],
  ["fashion-accessories", 605248],
  ["menswear-underwear", 824328],
  ["home-supplies", 600001],
  ["beauty-personal-care", 601450],
  ["shoes", 601352],
  ["sports-outdoor", 603014],
  ["luggage-bags", 824584],
  ["toys-hobbies", 604206],
  ["automotive-motorcycle", 605196],
  ["kids-fashion", 802184],
  ["kitchenware", 600024],
  ["computers-office-equipment", 601755],
  ["baby-maternity", 602284],
  ["tools-hardware", 604579],
  ["textiles-soft-furnishings", 600154],
  ["pet-supplies", 602118],
  ["home-improvement", 604968],
  ["food-beverages", 700437],
  ["muslim-fashion", 601303],
  ["books-magazines-audio", 801928],
  ["household-appliances", 600942],
  ["health", 700645],
  ["furniture", 604453],
  ["jewelry-accessories-derivatives", 953224],
  ["collectibles", 951432],
  ["pre-owned", 856720],
];
const enabled = document.getElementById("enabled");
const status = document.getElementById("status");
const walkerBox = document.getElementById("walker");
const pinBox = document.getElementById("pin-walker");

const sendToTab = (tabId, message) =>
  chrome.tabs.sendMessage(tabId, message, () => {
    if (chrome.runtime.lastError) status.textContent = "Open a TikTok or Pinterest page, then reload the tab (F5).";
  });

// TikTok and Pinterest run independently; each shows its progress in its own section.
const paint = ({ box, bar, stop }, w, mine, describe) => {
  const total = mine ? w.queue.length : 0;
  box.textContent = mine ? describe(w) : "";
  bar.hidden = !total;
  bar.firstElementChild.style.width = total ? `${Math.round(((w.done + w.failed) / total) * 100)}%` : "0%";
  stop.hidden = !(mine && w.running);
};
const state = (w) => (w.running ? (w.paused ? "PAUSED, needs you" : "Running") : "Stopped");
const tiktokText = (w) =>
  `${state(w)}: ${w.done + w.failed}/${w.queue.length} ${w.kind === "category" ? "categories" : "products"} | ${Object.keys(w.active || {}).length} tabs | OK ${w.done} | failed ${w.failed}\n${w.note}`;
const pinterestText = (w) =>
  `${state(w)}: keywords ${w.done + w.failed}/${w.queue.length} | OK ${w.done} | failed ${w.failed}${w.detail ? `\nCollecting ${w.detail}` : `\n${w.note}`}`;

const STUDIO = "http://localhost:8080/dashboard/studio";
const showCapture = (capture) => {
  const note = document.getElementById("send-note");
  const link = document.getElementById("open-studio");
  link.hidden = true;
  if (!capture) return;
  if (capture.stored === "detail") {
    note.textContent = "Sent. The product is saved.";
    link.href = `${STUDIO}/${capture.productId}`;
    link.hidden = false;
  } else if (capture.stored === "ignored") {
    note.textContent = "This page has no product data. Open a product page, wait for it to load, then press the button again.";
  } else {
    note.textContent = `The collector did not accept it: ${capture.reason || "unknown error"}`;
  }
};

const DUB_PAGE = "http://localhost:8080/dashboard/dub";
const showDub = (dub) => {
  const note = document.getElementById("dub-note");
  const link = document.getElementById("dub-open");
  link.hidden = true;
  if (!dub) return;
  if (dub.stored === "sending") note.textContent = "Copying the video...";
  else if (dub.stored === "uploaded") {
    note.textContent = "Sent. Translate and voice it on the Dub page.";
    link.href = `${DUB_PAGE}/${dub.dubId}`;
    link.hidden = false;
  } else note.textContent = `Not sent: ${dub.reason || "unknown error"}`;
};

const refresh = () =>
  chrome.storage.local.get({ enabled: false, sent: 0, error: "", walker: null, pinWalker: null, autoNote: "", lastCapture: null, lastDub: null }, (s) => {
    showCapture(s.lastCapture);
    showDub(s.lastDub);
    const w = s.walker;
    const pin = s.pinWalker;
    document.getElementById("auto-note").textContent = s.autoNote;
    enabled.checked = Boolean(s.enabled);
    status.textContent = s.error ? `Send error: ${s.error}` : `Sent ${s.sent} packages to the collector`;
    paint({ box: walkerBox, bar: document.getElementById("walker-bar"), stop: document.getElementById("stop") }, w, Boolean(w), tiktokText);
    paint({ box: pinBox, bar: document.getElementById("pin-bar"), stop: document.getElementById("pin-stop") }, pin, Boolean(pin), pinterestText);
    const lanes = { "crawl-all": w, pins: pin };
    for (const [id, lane] of Object.entries(lanes)) {
      const button = document.getElementById(id);
      const busy = Boolean(lane?.running);
      button.disabled = busy;
      button.title = busy ? "This collection is already running; wait or press Stop" : "";
    }
  });

const version = document.getElementById("version");
if (version) version.textContent = `v${chrome.runtime.getManifest().version}`;
enabled.addEventListener("change", () => chrome.storage.local.set({ enabled: enabled.checked }));
document.getElementById("send-one").addEventListener("click", () => {
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    const tab = tabs[0];
    if (!tab?.id || !(tab.url || "").includes("/pdp/")) {
      document.getElementById("send-note").textContent = "Open a product page on TikTok Shop first.";
      return;
    }
    document.getElementById("send-note").textContent = "Sending...";
    document.getElementById("open-studio").hidden = true;
    chrome.storage.local.set({ lastCapture: null }, () => sendToTab(tab.id, { type: "capture-now" }));
  });
});
document.getElementById("dub-send").addEventListener("click", () => {
  const note = document.getElementById("dub-note");
  if (!document.getElementById("dub-rights").checked) {
    note.textContent = "Confirm that you have the right to reuse this video first.";
    return;
  }
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    const tab = tabs[0];
    if (!tab?.id || !(tab.url || "").startsWith("https://www.douyin.com/")) {
      note.textContent = "Open a video on douyin.com first.";
      return;
    }
    chrome.tabs.sendMessage(tab.id, { type: "douyin-find" }, (found) => {
      if (chrome.runtime.lastError || !found) {
        note.textContent = "Reload the Douyin tab (F5), then try again.";
        return;
      }
      if (!found.ok) {
        note.textContent = found.reason;
        return;
      }
      const creator = document.getElementById("dub-creator").value;
      chrome.runtime.sendMessage({ type: "douyin-upload", src: found.src, pageUrl: found.pageUrl, title: found.title, creator });
    });
  });
});
const RESULTS_API = "http://127.0.0.1:8000/api/v1/results/capture";
document.getElementById("studio-send").addEventListener("click", () => {
  const note = document.getElementById("studio-note");
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    const tab = tabs[0];
    if (!tab?.id || !(tab.url || "").startsWith("https://www.tiktok.com/tiktokstudio/")) {
      note.textContent = "Open the analytics of one of your posts in TikTok Studio first.";
      return;
    }
    chrome.tabs.sendMessage(tab.id, { type: "studio-read" }, async (found) => {
      if (chrome.runtime.lastError || !found) {
        note.textContent = "Reload the TikTok Studio tab (F5), then try again.";
        return;
      }
      if (!found.ok) {
        note.textContent = found.reason;
        return;
      }
      note.textContent = "Sending...";
      try {
        const response = await fetch(RESULTS_API, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ page_url: found.pageUrl, pairs: found.pairs }),
        });
        const report = await response.json();
        if (!response.ok) note.textContent = `Not saved: ${report.detail || response.status}`;
        else if (report.imported) note.textContent = `Saved: ${Object.values(report.matched_columns).filter((name) => !["post_url", "video_id"].includes(name)).join(", ")}.`;
        else if (report.unmatched[0]?.reason === "no numbers") note.textContent = "None of the numbers on this page were recognised.";
        else note.textContent = "This post is not in the ledger yet. Add it with its link on the Results page, then press again.";
      } catch (error) {
        note.textContent = `Could not reach the API: ${error}`;
      }
    });
  });
});
const TRENDS_API = "http://127.0.0.1:8000/api/v1/trends/capture";
document.getElementById("trends-send").addEventListener("click", () => {
  const note = document.getElementById("trends-note");
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    const tab = tabs[0];
    if (!tab?.id) return;
    chrome.tabs.sendMessage(tab.id, { type: "trends-read" }, async (found) => {
      if (chrome.runtime.lastError || !found) {
        note.textContent = "Open a FastMoss, Kalodata, Creative Center or Search Insights page (reload it with F5 if it was open before), then try again.";
        return;
      }
      if (!found.ok) {
        note.textContent = found.reason;
        return;
      }
      note.textContent = "Sending...";
      try {
        const response = await fetch(TRENDS_API, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ source: found.source, page_url: found.pageUrl, products: found.products, keywords: found.keywords }),
        });
        const report = await response.json();
        if (!response.ok) note.textContent = `Not saved: ${typeof report.detail === "string" ? report.detail : response.status}`;
        else note.textContent = `Saved ${report.products} products (${report.matched} already collected) and ${report.keywords} keywords or topics. See the Trends page.`;
      } catch (error) {
        note.textContent = `Could not reach the API: ${error}`;
      }
    });
  });
});
const KEYWORDS_API = "http://127.0.0.1:8000/api/v1/keywords/capture";
document.getElementById("search-send").addEventListener("click", () => {
  const note = document.getElementById("search-note");
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    const tab = tabs[0];
    if (!tab?.id || !(tab.url || "").startsWith("https://www.tiktok.com/search")) {
      note.textContent = "Search for a phrase on tiktok.com first.";
      return;
    }
    chrome.tabs.sendMessage(tab.id, { type: "search-read" }, async (found) => {
      if (chrome.runtime.lastError || !found) {
        note.textContent = "Reload the TikTok search tab (F5), then try again.";
        return;
      }
      if (!found.ok) {
        note.textContent = found.reason;
        return;
      }
      note.textContent = "Sending...";
      try {
        const response = await fetch(KEYWORDS_API, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ seed: found.seed, page_url: found.pageUrl, suggestions: found.suggestions }),
        });
        const report = await response.json();
        if (!response.ok) note.textContent = `Not saved: ${typeof report.detail === "string" ? report.detail : response.status}`;
        else note.textContent = `Saved ${report.saved} suggestions for "${report.seed}". See the Trends page.`;
      } catch (error) {
        note.textContent = `Could not reach the API: ${error}`;
      }
    });
  });
});
const COMMENTS_API = "http://127.0.0.1:8000/api/v1/comments/capture";
document.getElementById("comments-send").addEventListener("click", () => {
  const note = document.getElementById("comments-note");
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    const tab = tabs[0];
    const url = tab?.url || "";
    if (!tab?.id || !/^https:\/\/www\.tiktok\.com\/(@[^/]+\/video\/|tiktokstudio\/comment)/.test(url)) {
      note.textContent = "Open one of your own videos, or the TikTok Studio comments page, first.";
      return;
    }
    chrome.tabs.sendMessage(tab.id, { type: "comments-read" }, async (found) => {
      if (chrome.runtime.lastError || !found) {
        note.textContent = "Reload the TikTok tab (F5), then try again.";
        return;
      }
      if (!found.ok) {
        note.textContent = found.reason;
        return;
      }
      const videoUrl = found.videoUrl || document.getElementById("comments-video").value.trim();
      if (!videoUrl) {
        note.textContent = "This page does not show which video the comments are under. Paste the video link above, then press again.";
        return;
      }
      note.textContent = "Sending...";
      try {
        const response = await fetch(COMMENTS_API, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ video_url: videoUrl, comments: found.comments }),
        });
        const report = await response.json();
        if (!response.ok) note.textContent = `Not saved: ${typeof report.detail === "string" ? report.detail : response.status}`;
        else note.textContent = report.post_id ? `Saved ${report.saved} comments. See them under the post on the Results page.` : `Saved ${report.saved} comments. Add this video on the Results page to see them there.`;
      } catch (error) {
        note.textContent = `Could not reach the API: ${error}`;
      }
    });
  });
});
document.getElementById("capture").addEventListener("click", () => {
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    if (tabs[0]?.id) sendToTab(tabs[0].id, { type: "capture-now" });
  });
});
document.getElementById("crawl-all").addEventListener("click", () => {
  const concurrency = Number(document.getElementById("auto-tabs").value) || 5;
  const urls = [
    "https://shop.tiktok.com/vn", // the "Bán chạy nhất" list of the home page
    ...CATEGORIES.map(([slug, id]) => `https://shop.tiktok.com/vn/c/${slug}/${id}`),
  ];
  const meta = Object.fromEntries(urls.map((url) => [url, { category: true }]));
  chrome.storage.local.set({ autoNote: `Collecting ${urls.length} categories, ${concurrency} at a time, then the product pages.` });
  chrome.runtime.sendMessage({ type: "walker-start", kind: "category", urls, meta, concurrency, followUp: { concurrency } });
});
document.getElementById("stop").addEventListener("click", () => chrome.runtime.sendMessage({ type: "walker-stop", lane: "tiktok" }));
document.getElementById("pin-stop").addEventListener("click", () => chrome.runtime.sendMessage({ type: "walker-stop", lane: "pinterest" }));
const API = "http://127.0.0.1:8000/api/v1/products";
document.getElementById("pins").addEventListener("click", async () => {
  chrome.storage.local.set({ autoNote: "" });
  const searches = Number(document.getElementById("pin-searches").value) || 200;
  const maxImages = Number(document.getElementById("pin-images").value) || 0;
  const concurrency = Number(document.getElementById("pin-tabs").value) || 3;
  try {
    const items = await (await fetch(`${API}/reference-queue?limit=${searches}`)).json();
    if (!items.length) {
      pinBox.textContent = "No approved keywords left to collect.";
      return;
    }
    const meta = Object.fromEntries(items.map((item) => [item.url, { product_type: item.product_type, query: item.query, max_images: maxImages }]));
    chrome.runtime.sendMessage({ type: "walker-start", kind: "pinterest", urls: items.map((item) => item.url), meta, concurrency });
  } catch (error) {
    pinBox.textContent = `Could not reach the API: ${error}`;
  }
});
document.getElementById("xlsx").addEventListener("click", () => chrome.tabs.create({ url: `${API}/export?format=xlsx` }));
document.getElementById("json").addEventListener("click", () => chrome.tabs.create({ url: `${API}/export?format=json` }));
document.getElementById("media").addEventListener("click", async () => {
  const box = document.getElementById("media-status");
  box.textContent = "Downloading...";
  try {
    const r = await (await fetch(`${API}/media/download`, { method: "POST" })).json();
    box.textContent = `New ${r.downloaded}, duplicates ${r.duplicates}, already had ${r.skipped}, failed ${r.failed}`;
  } catch (error) {
    box.textContent = `Error: ${error}`;
  }
});
chrome.storage.onChanged.addListener(refresh);
refresh();
