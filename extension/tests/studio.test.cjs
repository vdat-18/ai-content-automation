// The numbers of a TikTok Studio analytics page, read from a hand-written HTML fixture.
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readPairs } = require("../studio.js");

// Roughly what innerText gives: one line per block element, tags removed
const lines = (html) =>
  html
    .replace(/<!--[\s\S]*?-->/g, "")
    .replace(/<\/?(main|div|p|li|h\d|section|header)[^>]*>/g, "\n")
    .replace(/<[^>]+>/g, "")
    .split("\n");

const fixture = fs.readFileSync(path.join(__dirname, "fixtures", "studio-analytics.html"), "utf8");

test("every label shown with its value is read, in English and Vietnamese", () => {
  assert.deepEqual(readPairs(lines(fixture)), [
    ["Video views", "12,345"],
    ["Total play time", "20h 15m 3s"],
    ["Average watch time", "8.4s"],
    ["Watched full video", "18.2%"],
    ["New followers", "37"],
    ["Likes", "1.2K"],
    ["Comments", "58"],
    ["Shares", "21"],
    ["Saves", "140"],
    ["For You", "81.5%"],
    ["Search", "9.3%"],
    ["Personal profile", "6.1%"],
    ["Following", "3.1%"],
    ["Lượt xem video", "12.345"],
    ["Thời gian xem trung bình", "0:08"],
    ["Dành cho bạn", "81,5%"],
  ]);
});

test("text without numbers, and numbers without a label, are left out", () => {
  assert.deepEqual(readPairs(["Overview", "Posted on Dec 1, 2026", "12", "Viewers"]), []);
  assert.deepEqual(readPairs(["Likes", "", "  1.2K  "]), [["Likes", "1.2K"]]);
});

test("a huge page gives at most the 300 pairs the API accepts", () => {
  const many = Array.from({ length: 1000 }, (_, i) => [`Label ${String.fromCharCode(97 + (i % 26))}`, `${i + 1}`]).flat();
  assert.equal(readPairs(many).length, 300);
});
