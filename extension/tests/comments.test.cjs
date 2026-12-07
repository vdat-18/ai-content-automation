// Comments read from a hand-written HTML fixture. Only the parser is tested here, not the step that
// reads the live page, whose selectors are guesses.
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { parseComments, videoUrlOf } = require("../comments.js");

const VIDEO = "https://www.tiktok.com/@me/video/7445566778899001122";
const plain = (html) => html.replace(/<[^>]+>/g, "").trim();
const field = (chunk, name) => plain((chunk.match(new RegExp(`data-e2e="${name}">([\\s\\S]*?)</`)) || ["", ""])[1]);

/** Roughly what the extension reads: each comment's text, likes, time text and replies. */
function page(url) {
  const html = fs.readFileSync(path.join(__dirname, "fixtures", "video-comments.html"), "utf8").replace(/<!--[\s\S]*?-->/g, "");
  const items = html
    .split('class="item">')
    .slice(1)
    .map((chunk) => ({
      text: field(chunk, "comment-text"),
      likes: field(chunk, "comment-like-count"),
      timeText: field(chunk, "comment-time"),
      replies: chunk.split('class="reply">').slice(1).map((reply) => ({ byCreator: reply.includes('class="Creator"') })),
    }));
  return { url, items };
}

test("each comment has its text, likes and time text; one the creator replied to is answered", () => {
  const found = parseComments(page(VIDEO));
  assert.deepEqual(found.comments, [
    { text: "Giá bao nhiêu vậy shop?", likes: "1.2K", time_text: "2d ago", author_replied: false },
    { text: "Da dầu dùng được không ạ", likes: "34", time_text: "1d ago", author_replied: true },
    { text: "Đã mua, dùng ổn lắm", likes: null, time_text: "5h ago", author_replied: false },
  ]);
  assert.equal(found.videoUrl, VIDEO);
});

test("the name of the commenter is not part of what is read", () => {
  assert.ok(!JSON.stringify(parseComments(page(VIDEO))).includes("Linh"));
});

test("the video link comes from the address, or from the id the Studio page carries", () => {
  assert.equal(videoUrlOf(`${VIDEO}?lang=vi`), `${VIDEO}?lang=vi`);
  assert.equal(
    videoUrlOf("https://www.tiktok.com/tiktokstudio/comment?item_id=7445566778899001122"),
    "https://www.tiktok.com/video/7445566778899001122",
  );
  assert.equal(videoUrlOf("https://www.tiktok.com/tiktokstudio/comment"), null);
});

test("a page without comments gives an empty list", () => {
  assert.deepEqual(parseComments({ url: VIDEO, items: [] }).comments, []);
});

test("at most 500 comments are returned, the most the API accepts", () => {
  const items = Array.from({ length: 700 }, (_, i) => ({ text: `comment ${i}`, likes: "1", timeText: "1d", replies: [] }));
  assert.equal(parseComments({ url: VIDEO, items }).comments.length, 500);
});
