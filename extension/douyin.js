// Finds the video the user is watching on Douyin; it runs only when the popup asks, never by itself.
(() => {
  const visibleArea = (video) => {
    const box = video.getBoundingClientRect();
    const width = Math.min(box.right, innerWidth) - Math.max(box.left, 0);
    const height = Math.min(box.bottom, innerHeight) - Math.max(box.top, 0);
    return Math.max(0, width) * Math.max(0, height);
  };

  const mediaUrl = (video) => {
    const raw = video.currentSrc || video.src || video.querySelector("source")?.src || "";
    return raw ? new URL(raw, location.href).href : "";
  };

  function findVideo() {
    const best = [...document.querySelectorAll("video")]
      .map((video) => ({ video, area: visibleArea(video) }))
      .filter((item) => item.area > 0)
      .sort((a, b) => b.area - a.area)[0];
    if (!best) return { ok: false, reason: "No video is playing on this page." };
    const src = mediaUrl(best.video);
    if (!src) return { ok: false, reason: "The video has no address yet. Let it play for a moment, then try again." };
    if (src.startsWith("blob:")) return { ok: false, reason: "This video is streamed in pieces, so it cannot be copied. Download it yourself and upload the file on the Dub page." };
    return { ok: true, src, pageUrl: location.href, title: document.title.replace(/\s*-\s*抖音\s*$/, "").trim() };
  }

  chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
    if (message?.type !== "douyin-find") return false;
    sendResponse(findVideo());
    return false;
  });
})();
