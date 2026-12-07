// Reads the numbers shown on your own TikTok Studio analytics page of one post. It runs only when
// you press "Send these numbers to the ledger" in the popup, never by itself, and reads only what
// the page shows you. The API maps the labels to metrics and ignores the ones it does not know.
(() => {
  const VALUE = new RegExp(
    [
      String.raw`^[\d.,]+\s*(%|k|m|b|n|tr|triệu|nghìn|tỷ|₫|đ|vnd)?$`, // 1,234 · 1.2K · 85.2% · 450.000₫
      String.raw`^\d+:\d{2}(:\d{2})?$`, // 0:08
      String.raw`^(\d+([.,]\d+)?\s*(h|m|min|s|giờ|phút|giây)\s*)+$`, // 8.4s · 1m 5s
    ].join("|"),
    "i",
  );
  // "For You 85.2%" on one line, as in the traffic source list
  const INLINE = /^(\D{1,40}?)\s+([\d.,]+\s*%)$/;

  const MAX_LINES = 20000; // a very large page is read only up to here
  const MAX_PAIRS = 300; // what the API accepts in one request
  const isValue = (text) => VALUE.test(text);
  const isLabel = (text) => text.length <= 40 && !/\d/.test(text);

  /** Label and value pairs from the page's lines of text: a label followed by its value. */
  function readPairs(lines) {
    const clean = lines.slice(0, MAX_LINES).map((line) => line.replace(/\s+/g, " ").trim()).filter(Boolean);
    const pairs = [];
    for (let i = 0; i < clean.length && pairs.length < MAX_PAIRS; i += 1) {
      const inline = clean[i].match(INLINE);
      if (inline) pairs.push([inline[1].trim(), inline[2]]);
      else if (isLabel(clean[i]) && i + 1 < clean.length && isValue(clean[i + 1])) {
        pairs.push([clean[i], clean[i + 1]]);
        i += 1;
      }
    }
    return pairs;
  }

  if (typeof module !== "undefined") {
    module.exports = { readPairs };
    return;
  }
  chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
    if (message?.type !== "studio-read") return false;
    const pairs = readPairs((document.querySelector("main") || document.body).innerText.split("\n"));
    sendResponse(
      pairs.length
        ? { ok: true, pairs, pageUrl: location.href }
        : { ok: false, reason: "No numbers on this page yet. Open the analytics of one post and wait for it to load." },
    );
    return false;
  });
})();
