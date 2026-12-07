// Search suggestions read from a hand-written HTML fixture. Only the parser is tested here, not the
// step that reads the live page, whose selectors are guesses.
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { parseSuggestions } = require("../search.js");

const plain = (html) => html.replace(/<[^>]+>/g, "").trim();

/** Roughly what the extension reads: the search box, the dropdown options and the other search links. */
function page(url) {
  const html = fs.readFileSync(path.join(__dirname, "fixtures", "search-suggestions.html"), "utf8").replace(/<!--[\s\S]*?-->/g, "");
  const box = html.match(/<input[^>]*value="([^"]*)"/)[1];
  const dropdown = html.match(/<div role="listbox">([\s\S]*?)<\/div>/)[0];
  const items = [...dropdown.matchAll(/<li>([\s\S]*?)<\/li>/g)].map(([, li]) => ({
    text: plain(li),
    href: (li.match(/href="([^"]+)"/) || ["", ""])[1],
    context: "",
    inDropdown: true,
  }));
  let context = "";
  for (const [, heading, href, text] of html.replace(dropdown, "").matchAll(/<h2>([\s\S]*?)<\/h2>|<a href="([^"]+)">([\s\S]*?)<\/a>/g)) {
    if (heading !== undefined) context = heading;
    else items.push({ text: plain(text), href: `https://www.tiktok.com${href}`, context, inDropdown: false });
  }
  return { url, box, items };
}

test("dropdown suggestions, others searched for and related searches are read, each once", () => {
  const found = parseSuggestions(page("https://www.tiktok.com/search?q=kem%20ch%E1%BB%91ng%20n%E1%BA%AFng"));
  assert.equal(found.seed, "kem chống nắng");
  assert.deepEqual(found.suggestions, [
    { term: "kem chống nắng cho da dầu", kind: "suggestion" },
    { term: "kem chống nắng la roche", kind: "suggestion" },
    { term: "kem chống nắng spf50", kind: "others_searched" },
    { term: "kem chống nắng nâng tông", kind: "others_searched" },
    { term: "kem chống nắng body", kind: "related" },
    { term: "son dưỡng", kind: "related" },
  ]);
});

test("links under other headings and the query itself are left out", () => {
  const terms = parseSuggestions(page("https://www.tiktok.com/search?q=kem%20ch%E1%BB%91ng%20n%E1%BA%AFng")).suggestions.map((s) => s.term);
  assert.ok(!terms.includes("review kem chống nắng"));
  assert.ok(!terms.includes("A video of someone"));
  assert.ok(!terms.includes("kem chống nắng"));
});

test("the search box gives the query when the address has none", () => {
  const found = parseSuggestions(page("https://www.tiktok.com/search"));
  assert.equal(found.seed, "kem chống nắng");
  assert.equal(found.suggestions.length, 6);
});

test("a page with no suggestions gives an empty list", () => {
  assert.deepEqual(parseSuggestions({ url: "https://www.tiktok.com/search?q=abc", box: "abc", items: [] }).suggestions, []);
});
