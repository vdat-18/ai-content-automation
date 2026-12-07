// Reads the search suggestions TikTok shows for the query you typed: the suggestions in the search
// box, "Others searched for" and the related searches under the results. It runs only when you press
// "Send these search suggestions" in the popup, never by itself, and reads only the page you have
// open. The selectors below are guesses and the page changes often, so expect to adjust them.
(() => {
  const RELATED = /related searches|tim kiem lien quan|lien quan den/;
  const OTHERS = /others searched|people also search|nguoi khac (cung )?tim|cung tim kiem/;
  const MAX_TERMS = 50;
  const SELECTORS = {
    box: "input[type='search'], input[data-e2e='search-user-input']",
    // The dropdown under the search box: options without a link of their own
    dropdown: "[role='listbox'], [data-e2e*='search-suggest'], [data-e2e*='search-box-suggest']",
    links: "a[href*='/search']",
    heading: "h1, h2, h3, h4, [role='heading']",
  };

  const normalize = (text) =>
    String(text || "")
      .replace(/[đĐ]/g, "d")
      .normalize("NFD")
      .replace(/[̀-ͯ]/g, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, " ")
      .trim();
  const clean = (text) => String(text || "").replace(/\s+/g, " ").trim();

  /** The query a search address carries: ?q=kem+chong+nang, in any search path. */
  function queryOf(url) {
    try {
      return clean(new URL(url).searchParams.get("q"));
    } catch {
      return "";
    }
  }

  function kindOf(context, inDropdown) {
    const heading = normalize(context);
    if (OTHERS.test(heading)) return "others_searched";
    if (RELATED.test(heading)) return "related";
    return inDropdown ? "suggestion" : null;
  }

  /**
   * The seed query and its suggestions from what the page showed. `items` are the options of the
   * dropdown and the links to other searches: { text, href, context, inDropdown } where context is
   * the heading text above the item.
   */
  function parseSuggestions(page) {
    const seed = queryOf(page.url) || clean(page.box);
    const seen = new Set([normalize(seed)]);
    const suggestions = [];
    for (const item of page.items || []) {
      const kind = kindOf(item.context, item.inDropdown);
      if (!kind) continue;
      const term = queryOf(item.href || "https://www.tiktok.com/") || clean(item.text);
      const key = normalize(term);
      if (!term || term.length > 100 || seen.has(key)) continue;
      seen.add(key);
      suggestions.push({ term, kind });
      if (suggestions.length === MAX_TERMS) break;
    }
    return { seed, suggestions, pageUrl: page.url };
  }

  const exported = { parseSuggestions, normalize };
  if (typeof module !== "undefined") {
    module.exports = exported;
    return;
  }

  /** The text of the heading closest above an element, looking up through its parents. */
  function headingAbove(element) {
    for (let node = element; node && node !== document.body; node = node.parentElement) {
      for (let sibling = node.previousElementSibling; sibling; sibling = sibling.previousElementSibling) {
        const heading = sibling.matches(SELECTORS.heading) ? sibling : sibling.querySelector(SELECTORS.heading);
        if (heading) return heading.innerText;
      }
    }
    return "";
  }

  function pageData() {
    const dropdowns = Array.from(document.querySelectorAll(SELECTORS.dropdown));
    const inDropdown = (element) => dropdowns.some((box) => box.contains(element));
    const items = [];
    for (const box of dropdowns) {
      for (const option of box.querySelectorAll("li, [role='option']")) {
        const link = option.querySelector("a[href]");
        items.push({ text: option.innerText, href: link ? link.href : "", context: "", inDropdown: true });
      }
    }
    for (const link of document.querySelectorAll(SELECTORS.links)) {
      if (inDropdown(link)) continue;
      items.push({ text: link.innerText, href: link.href, context: headingAbove(link), inDropdown: false });
    }
    const box = document.querySelector(SELECTORS.box);
    return { url: location.href, box: box ? box.value : "", items };
  }

  chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
    if (message?.type !== "search-read") return false;
    const found = parseSuggestions(pageData());
    sendResponse(
      found.seed && found.suggestions.length
        ? { ok: true, ...found }
        : { ok: false, reason: "No suggestions found. Search for a phrase on TikTok, wait for the results (or click the search box so its suggestions show), then press again." },
    );
    return false;
  });
})();
