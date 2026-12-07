// Reads the comments shown under your own TikTok video (a video page or the TikTok Studio comments
// page): the text, the likes, the time text and whether you (the creator) replied. It runs only when
// you press "Send these comments" in the popup, never by itself, and reads only what the page shows.
// The commenter's name is not read. The selectors below are guesses and the pages change often, so
// expect to adjust them.
(() => {
  const SELECTORS = {
    comment: "[data-e2e='comment-level-1'], [class*='CommentItem' i]:not([class*='Reply' i])",
    text: "[data-e2e='comment-text'], p[data-e2e='comment-level-1'], span[data-e2e='comment-level-1']",
    likes: "[data-e2e='comment-like-count'], [class*='LikeCount' i]",
    time: "[data-e2e='comment-time'], [class*='CommentTime' i], time",
    reply: "[data-e2e='comment-level-2'], [class*='ReplyItem' i]",
    creator: "[data-e2e*='creator'], [class*='Creator' i], [class*='AuthorBadge' i]",
  };
  const MAX_COMMENTS = 500; // what the API accepts in one request
  const clean = (text) => String(text || "").replace(/\s+/g, " ").trim();

  /** A video address on the page or in its query (item_id, video_id, aweme_id): the video's link. */
  function videoUrlOf(url) {
    try {
      const { pathname, searchParams } = new URL(url);
      if (/\/video\/\d{8,}/.test(pathname)) return url;
      const id = ["item_id", "video_id", "aweme_id"].map((name) => searchParams.get(name)).find((value) => /^\d{8,}$/.test(value || ""));
      return id ? `https://www.tiktok.com/video/${id}` : null;
    } catch {
      return null;
    }
  }

  /**
   * The comments of what the page showed: items are { text, likes, timeText, replies: [{ byCreator }] }.
   * A comment counts as answered when one of its replies is yours.
   */
  function parseComments(page) {
    const comments = [];
    const seen = new Set();
    for (const item of page.items || []) {
      const text = clean(item.text);
      if (!text || text.length > 2000 || seen.has(text.toLowerCase())) continue;
      seen.add(text.toLowerCase());
      if (comments.length === MAX_COMMENTS) break;
      comments.push({
        text,
        likes: clean(item.likes) || null,
        time_text: clean(item.timeText) || null,
        author_replied: (item.replies || []).some((reply) => reply.byCreator),
      });
    }
    return { videoUrl: videoUrlOf(page.url), comments, pageUrl: page.url };
  }

  const exported = { parseComments, videoUrlOf };
  if (typeof module !== "undefined") {
    module.exports = exported;
    return;
  }

  function pageData() {
    const text = (element, selector) => {
      const found = element.querySelector(selector);
      return found ? found.innerText : "";
    };
    const items = Array.from(document.querySelectorAll(SELECTORS.comment)).map((element) => {
      // The comment's own text, not the replies nested in it
      // Never the whole item as a fallback: it also holds the commenter's name
      const own = element.matches(SELECTORS.text) ? element : element.querySelector(SELECTORS.text);
      return {
        text: own ? own.innerText : "",
        likes: text(element, SELECTORS.likes),
        timeText: text(element, SELECTORS.time),
        replies: Array.from(element.querySelectorAll(SELECTORS.reply)).map((reply) => ({ byCreator: Boolean(reply.querySelector(SELECTORS.creator)) })),
      };
    });
    return { url: location.href, items };
  }

  chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
    if (message?.type !== "comments-read") return false;
    const found = parseComments(pageData());
    sendResponse(
      found.comments.length
        ? { ok: true, ...found }
        : { ok: false, reason: "No comments on this page yet. Open your own video, scroll until its comments show, then press again." },
    );
    return false;
  });
})();
