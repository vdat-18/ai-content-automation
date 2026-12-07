// Trend rows of FastMoss, Kalodata, TikTok Creative Center and Creator Search Insights, read from
// hand-written HTML fixtures. Only the parsers are tested here, not the step that reads the live page.
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { parseFastMoss, parseKalodata, parseCreativeCenter, parseSearchInsights, parserFor, fit } = require("../trends.js");

const BLOCKS = /<\/?(main|div|p|li|ul|h\d|section|header|table|thead|tbody|tr)[^>]*>/g;
const text = (html) =>
  html
    .replace(BLOCKS, "\n")
    .replace(/<[^>]+>/g, "")
    .replace(/&amp;/g, "&")
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .join("\n");

// Roughly what the extension reads from the page: its lines, its heading and its tables, where a
// table holding only a header gives the header of the next one
function page(name, url) {
  const html = fs.readFileSync(path.join(__dirname, "fixtures", name), "utf8").replace(/<!--[\s\S]*?-->/g, "");
  const tables = [];
  let headersOnly = null;
  for (const [, table] of html.matchAll(/<table[^>]*>([\s\S]*?)<\/table>/g)) {
    const head = table.match(/<thead>([\s\S]*?)<\/thead>/);
    const headers = head ? [...head[1].matchAll(/<th[^>]*>([\s\S]*?)<\/th>/g)].map(([, cell]) => text(cell)) : [];
    const body = table.match(/<tbody>([\s\S]*?)<\/tbody>/);
    const rows = body
      ? [...body[1].matchAll(/<tr[^>]*>([\s\S]*?)<\/tr>/g)].map(([, row]) => ({
          cells: [...row.matchAll(/<td[^>]*>([\s\S]*?)<\/td>/g)].map(([, cell]) => text(cell)),
          links: [...row.matchAll(/href="([^"]+)"/g)].map(([, href]) => href.replace(/&amp;/g, "&")),
        }))
      : [];
    if (headers.length && !rows.length) headersOnly = headers;
    else {
      tables.push({ headers: headers.length ? headers : headersOnly || [], rows });
      headersOnly = null;
    }
  }
  const title = text((html.match(/<h1>([\s\S]*?)<\/h1>/) || ["", ""])[1]);
  return { url, title, lines: text(html).split("\n"), tables };
}

const FASTMOSS = "https://www.fastmoss.com/e-commerce/saleslist?region=VN";
const omitRaw = ({ raw, ...rest }) => rest;

test("the parser follows the site of the page", () => {
  assert.equal(parserFor(FASTMOSS), parseFastMoss);
  assert.equal(parserFor("https://www.kalodata.com/product"), parseKalodata);
  assert.equal(parserFor("https://ads.tiktok.com/business/creativecenter/inspiration/popular/hashtag/pc/vi"), parseCreativeCenter);
  assert.equal(parserFor("https://www.tiktok.com/inspiration?lang=vi"), parseSearchInsights);
  assert.equal(parserFor("https://www.tiktok.com/@someone"), null);
  assert.equal(parserFor("https://shop.tiktok.com/vn/pdp/x/1"), null);
});

test("FastMoss: every visible product row with its numbers, missing ones left out", () => {
  const found = parseFastMoss(page("fastmoss-products.html", FASTMOSS));
  assert.equal(found.source, "fastmoss");
  assert.deepEqual(found.products.map(omitRaw), [
    {
      name: "Kem chống nắng nâng tông 50ml",
      price: "₫159.000",
      commission: "12%",
      sales_7d: "3.4K",
      growth: "+45.2%",
      videos: "86",
      creators: "41",
      livestreams: "3",
      url: "https://www.fastmoss.com/e-commerce/detail/1729384756102938475",
      product_ref: "1729384756102938475",
    },
    {
      name: "Quạt cầm tay mini",
      price: "₫89.000 - ₫129.000",
      commission: "8,5%",
      sales_7d: "12.1K",
      growth: "-3.1%",
      videos: "1.3K",
      creators: "620",
      livestreams: "--",
      url: "https://www.fastmoss.com/e-commerce/detail/1729000000000000001",
      product_ref: "1729000000000000001",
    },
    { name: "Ốp lưng điện thoại", price: "₫35.000", sales_7d: "800", url: null, product_ref: null },
  ]);
  // Every shown column is kept as it was, also the ones without a field
  assert.equal(found.products[0].raw.GMV, "₫540.6M");
  assert.equal(found.products[0].raw.Rank, "1");
});

test("FastMoss: one product's own page, label followed by value", () => {
  const url = "https://www.fastmoss.com/e-commerce/detail/1729384756102938475";
  const [product] = parseFastMoss(page("fastmoss-detail.html", url)).products;
  assert.deepEqual(omitRaw(product), {
    name: "Kem chống nắng nâng tông 50ml",
    url,
    product_ref: "1729384756102938475",
    price: "₫159.000",
    commission: "12%",
    sales_7d: "3.4K",
    sales_30d: "9.8K",
    videos: "86",
    creators: "41",
  });
  assert.equal(product.raw["Shop rating"], "4.8");
});

test("Kalodata: a header in its own table, and a plain Sales column takes the period of the filter", () => {
  const found = parseKalodata(page("kalodata-products.html", "https://www.kalodata.com/product"));
  assert.equal(found.source, "kalodata");
  assert.deepEqual(found.products.map(omitRaw), [
    {
      name: "Kem chống nắng nâng tông 50ml",
      growth: "23.5%",
      sales_30d: "9.8K",
      price: "₫159K",
      commission: "12%",
      creators: "57",
      videos: "120",
      livestreams: "5",
      url: "https://www.kalodata.com/product/detail?region=VN&id=1729384756102938475",
      product_ref: "1729384756102938475",
    },
    {
      name: "Bình giữ nhiệt 500ml",
      growth: "-12%",
      sales_30d: "2K",
      price: "₫150K",
      commission: "--",
      creators: "210",
      videos: "340",
      livestreams: "0",
      url: "https://www.kalodata.com/product/detail?id=1730111122223333444",
      product_ref: "1730111122223333444",
    },
  ]);
});

test("Creative Center: trending hashtags with their post counts, and a keyword table", () => {
  const tags = parseCreativeCenter(page("creative-center-hashtags.html", "https://ads.tiktok.com/business/creativecenter/x"));
  assert.deepEqual(tags.keywords.map(omitRaw), [
    { kind: "hashtag", name: "#kemchongnang", posts: "12K" },
    { kind: "hashtag", name: "#quatmini", posts: "3.5K" },
    { kind: "hashtag", name: "#OOTD" },
  ]);
  const words = parseCreativeCenter(page("creative-center-keywords.html", "https://ads.tiktok.com/business/creativecenter/x"));
  assert.deepEqual(words.keywords.map(omitRaw), [
    { kind: "keyword", name: "kem chống nắng", popularity: "25,300", popularity_change: "+120%" },
    { kind: "keyword", name: "quạt mini", popularity: "8,100", popularity_change: "-5%" },
  ]);
  assert.equal(words.keywords[0].raw.CTR, "1.2%");
});

test("Search Insights: each topic with its popularity label and content gap flag; headings are left out", () => {
  const found = parseSearchInsights(page("search-insights.html", "https://www.tiktok.com/inspiration"));
  assert.equal(found.source, "search_insights");
  assert.deepEqual(found.keywords.map(omitRaw), [
    { kind: "topic", name: "kem chống nắng cho da dầu", content_gap: true, popularity: "High" },
    { kind: "topic", name: "cách chọn quạt mini", content_gap: false, popularity: "Medium" },
    { kind: "topic", name: "son kem lì giá rẻ", content_gap: true, popularity: "Very high" },
    { kind: "topic", name: "bình giữ nhiệt", content_gap: false, popularity: "Low" },
  ]);
});

test("a page without rows gives nothing rather than guesses", () => {
  const empty = { url: FASTMOSS, title: "", lines: ["Product ranking", "Loading..."], tables: [] };
  assert.deepEqual(parseFastMoss(empty).products, []);
  assert.deepEqual(parseSearchInsights(empty).keywords, []);
  assert.deepEqual(parseCreativeCenter(empty).keywords, []);
});

test("rows are trimmed to what the API accepts so one big page is not refused with a 422", () => {
  const raw = Object.fromEntries(Array.from({ length: 90 }, (_, i) => [`label ${i}`, `${i}`]));
  const row = { name: "x".repeat(400), price: "9".repeat(150), url: `https://shop.tiktok.com/${"a".repeat(2100)}`, product_ref: "123", raw };
  const found = fit({ source: "fastmoss", products: Array.from({ length: 600 }, () => row), keywords: [{ kind: "hashtag", name: "#a", raw: {} }] });
  assert.equal(found.products.length, 500);
  assert.equal(found.products[0].name.length, 300);
  assert.equal(found.products[0].price.length, 100);
  assert.equal(Object.keys(found.products[0].raw).length, 60);
  assert.equal("url" in found.products[0], false);
  assert.equal(found.products[0].product_ref, "123");
  assert.equal(found.keywords[0].kind, "hashtag");
});
