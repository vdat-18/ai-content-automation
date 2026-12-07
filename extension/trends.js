// Reads trend signals from a page you have open: a FastMoss or Kalodata product list or product page,
// TikTok Creative Center trending hashtags or keywords, or TikTok Creator Search Insights topics. It
// runs only when you press "Send these trends to the tool" in the popup, never by itself, and reads
// only the rows the page shows you. Every site has its own parser; their selectors and labels are
// guesses from hand-written pages and will need adjusting when the sites change.
(() => {
  /** Lowercase ASCII words: accents and punctuation removed ("Sales (7 days)" is "sales 7 days"). */
  const normalize = (text) =>
    String(text || "")
      .replace(/[đĐ]/g, "d")
      .normalize("NFD")
      .replace(/[̀-ͯ]/g, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, " ")
      .trim();
  const firstLine = (text) => String(text || "").split("\n").map((line) => line.trim()).find(Boolean) || "";
  // 1,234 · +45.2% · ₫159.000 · 3.4K · ₫89.000 - ₫129.000
  const AMOUNT = String.raw`[₫$đ]?\s*[\d.,]+\s*(%|k|m|b|n|tr|triệu|nghìn|tỷ|₫|đ|vnd)?`;
  const NUMBER = new RegExp(String.raw`^[-+−]?\s*${AMOUNT}(\s*[-~]\s*${AMOUNT})?$`, "i");
  const isNumber = (text) => /\d/.test(text) && NUMBER.test(text.trim());

  // Product columns, matched in this order on the normalized header (growth before sales, so
  // "Sales growth" is growth; commission before price)
  const PRODUCT_COLUMNS = [
    ["name", /^(product|products|product name|product info|san pham|ten san pham|thong tin san pham)$/],
    ["commission", /commission|hoa hong/],
    ["growth", /growth|tang truong|ty le tang|ti le tang/],
    ["sales_7d", /(\b7 ?d\b|7 day|7 ngay).*(sales|sold|ban)|(sales|sold|ban).*(\b7 ?d\b|7 day|7 ngay)/],
    ["sales_30d", /(\b30 ?d\b|30 day|30 ngay).*(sales|sold|ban)|(sales|sold|ban).*(\b30 ?d\b|30 day|30 ngay)/],
    ["sales", /^(sales|items sold|units sold|sold|da ban|luot ban|so luong ban|doanh so)$/],
    ["price", /price|^gia( ban)?$|^don gia/],
    ["livestreams", /live/],
    ["videos", /video(?!.*(view|xem))/],
    ["creators", /creator|influencer|kol|nha sang tao|tiktoker|affiliate/],
    ["free_sample", /sample|hang mau|mau mien phi/],
  ];
  const PRODUCT_FIELDS = new Set(PRODUCT_COLUMNS.map(([field]) => field));

  /** "Last 7 days" or "30 ngày qua" in the page's filter: the period of a plain "Sales" column. */
  function salesPeriod(lines) {
    for (const line of lines) {
      const text = normalize(line);
      if (/^(last|past)? ?7 ?(days|ngay)( qua)?$|^7 ngay qua$/.test(text)) return "sales_7d";
      if (/^(last|past)? ?30 ?(days|ngay)( qua)?$|^30 ngay qua$/.test(text)) return "sales_30d";
    }
    return null;
  }

  function columnsOf(headers) {
    const columns = {};
    headers.forEach((header, index) => {
      const text = normalize(header);
      const found = PRODUCT_COLUMNS.find(([field, pattern]) => !Object.values(columns).includes(field) && pattern.test(text));
      if (found) columns[index] = found[0];
    });
    return columns;
  }

  /** Product rows from the page's tables; a site gives the pattern of the links that name a product. */
  function readProductTables(page, idPatterns) {
    const period = salesPeriod(page.lines || []);
    const products = [];
    for (const table of page.tables || []) {
      const columns = columnsOf(table.headers);
      const fields = Object.values(columns);
      if (!fields.some((field) => field !== "name" && PRODUCT_FIELDS.has(field))) continue;
      for (const row of table.rows) {
        const product = { raw: {} };
        row.cells.forEach((cell, index) => {
          const header = (table.headers[index] || "").trim();
          if (header && cell.trim()) product.raw[header] = cell.trim().slice(0, 500);
          let field = columns[index];
          if (field === "sales") field = period;
          if (field && cell.trim()) product[field] = field === "name" ? firstLine(cell).slice(0, 300) : firstLine(cell);
        });
        // A table without a "Product" header: the first cell that is not a number names it
        if (!product.name) product.name = firstLine(row.cells.find((cell) => cell.trim() && !isNumber(firstLine(cell))) || "").slice(0, 300);
        const link = (row.links || []).find((href) => idPatterns.some((pattern) => pattern.test(href)));
        product.url = link || (row.links || [])[0] || null;
        product.product_ref = productRef(row.links || [], idPatterns);
        if (product.name || product.product_ref) products.push(product);
      }
    }
    return products;
  }

  function productRef(links, idPatterns) {
    for (const href of links) {
      for (const pattern of idPatterns) {
        const found = href.match(pattern);
        if (found) return found[1];
      }
    }
    return null;
  }

  /** One product's own page: its name from the heading and a label followed by its value. */
  function readProductPage(page, idPatterns) {
    const product = { raw: {}, name: (page.title || "").slice(0, 300), url: page.url, product_ref: productRef([page.url], idPatterns) };
    const lines = (page.lines || []).map((line) => line.replace(/\s+/g, " ").trim()).filter(Boolean);
    const period = salesPeriod(lines);
    for (let i = 0; i + 1 < lines.length; i += 1) {
      if (lines[i].length > 40 || isNumber(lines[i]) || !isNumber(lines[i + 1])) continue;
      let field = Object.values(columnsOf([lines[i]]))[0];
      if (field === "sales") field = period;
      product.raw[lines[i]] = lines[i + 1];
      if (field && field !== "name" && !(field in product)) product[field] = lines[i + 1];
      i += 1;
    }
    return product.product_ref || Object.keys(product.raw).length ? [product] : [];
  }

  // A TikTok Shop product link anywhere in a row names the product too
  const SHOP = /shop\.tiktok\.com\/.*\/pdp\/(?:[^/?#]+\/)?(\d{8,})/;

  const SITES = {
    fastmoss: {
      host: /(^|\.)fastmoss\.com$/,
      ids: [/\/e-commerce\/detail\/(\d{8,})/, SHOP],
      detail: /\/e-commerce\/detail\/\d+/,
    },
    kalodata: {
      host: /(^|\.)kalodata\.com$/,
      ids: [/\/product\/detail\?(?:.*&)?id=(\d{8,})/, /\/product\/(\d{8,})/, SHOP],
      detail: /\/product\/detail|\/product\/\d+/,
    },
  };

  function parseProductSite(site, page) {
    const { ids, detail } = SITES[site];
    const products = readProductTables(page, ids);
    if (!products.length && detail.test(new URL(page.url).pathname + new URL(page.url).search)) {
      return readProductPage(page, ids);
    }
    return products;
  }

  const parseFastMoss = (page) => ({ source: "fastmoss", products: parseProductSite("fastmoss", page), keywords: [] });
  const parseKalodata = (page) => ({ source: "kalodata", products: parseProductSite("kalodata", page), keywords: [] });

  const KEYWORD_COLUMNS = [
    ["name", /^(keyword|keywords|hashtag|hashtags|tu khoa|the|topic|chu de)$/],
    ["popularity_change", /change|thay doi/],
    ["popularity", /^(popularity|do pho bien|search popularity)$/],
    ["posts", /^(posts|bai dang|so bai dang|videos)$/],
  ];

  /** TikTok Creative Center: a keyword table, or the trending hashtag list ("#name" then "12K Posts"). */
  function parseCreativeCenter(page) {
    const keywords = [];
    for (const table of page.tables || []) {
      const columns = {};
      table.headers.forEach((header, index) => {
        const found = KEYWORD_COLUMNS.find(([field, pattern]) => !Object.values(columns).includes(field) && pattern.test(normalize(header)));
        if (found) columns[index] = found[0];
      });
      if (!Object.values(columns).includes("name")) continue;
      for (const row of table.rows) {
        const keyword = { kind: "keyword", raw: {} };
        row.cells.forEach((cell, index) => {
          if (table.headers[index] && cell.trim()) keyword.raw[table.headers[index].trim()] = cell.trim().slice(0, 300);
          if (columns[index] && cell.trim()) keyword[columns[index]] = firstLine(cell).slice(0, 200);
        });
        if (keyword.name) {
          if (keyword.name.startsWith("#")) keyword.kind = "hashtag";
          keywords.push(keyword);
        }
      }
    }
    const lines = (page.lines || []).map((line) => line.replace(/\s+/g, " ").trim()).filter(Boolean);
    lines.forEach((line, index) => {
      const tag = line.match(/^#\s?([^\s#]{1,100})$/);
      if (!tag || keywords.some((k) => k.name === `#${tag[1]}`)) return;
      const keyword = { kind: "hashtag", name: `#${tag[1]}`, raw: {} };
      // Its numbers follow it, before the next hashtag
      for (let j = index + 1; j < Math.min(lines.length, index + 8) && !lines[j].startsWith("#"); j += 1) {
        const inline = lines[j].match(/^([\d.,]+\s*[kmb]?)\s*(posts|bai dang|bài đăng)$/i);
        const split = isNumber(lines[j]) && /^(posts|bài đăng)$/i.test(lines[j + 1] || "");
        if (inline || split) {
          keyword.posts = inline ? inline[1] : lines[j];
          keyword.raw.Posts = keyword.posts;
          break;
        }
      }
      keywords.push(keyword);
    });
    return { source: "creative_center", products: [], keywords };
  }

  const POPULARITY = /^(search popularity:?\s*|độ phổ biến:?\s*)?(very high|high|medium|low|rất cao|cao|trung bình|thấp)$/i;
  const GAP = /^(content gap|khoảng trống nội dung|thiếu nội dung)$/i;

  /** Creator Search Insights: a topic name, its popularity label and maybe a "Content gap" tag. */
  function parseSearchInsights(page) {
    const lines = (page.lines || []).map((line) => line.replace(/\s+/g, " ").trim()).filter(Boolean);
    const keywords = [];
    let current = null;
    const finish = () => {
      if (current?.popularity) keywords.push(current);
    };
    for (const line of lines) {
      const popularity = line.match(POPULARITY);
      if (popularity && current) current.popularity = popularity[2];
      else if (GAP.test(line) && current) current.content_gap = true;
      else if (!isNumber(line) && line.length <= 100 && !popularity) {
        // A line that is not a label starts the next topic; one never labelled is a heading
        finish();
        current = { kind: "topic", name: line, content_gap: false, raw: {} };
      }
    }
    finish();
    for (const keyword of keywords) keyword.raw = { Popularity: keyword.popularity, "Content gap": String(keyword.content_gap) };
    return { source: "search_insights", products: [], keywords };
  }

  /** The parser for the page's address, or null on a page this does not read. */
  function parserFor(url) {
    const { hostname, pathname } = new URL(url);
    if (SITES.fastmoss.host.test(hostname)) return parseFastMoss;
    if (SITES.kalodata.host.test(hostname)) return parseKalodata;
    if (hostname === "ads.tiktok.com" && pathname.includes("/creativecenter")) return parseCreativeCenter;
    if (hostname === "www.tiktok.com" && /inspiration|search-insights/.test(pathname)) return parseSearchInsights;
    return null;
  }

  // What the API accepts (src/ai_content/entrypoints/api/trends.py): more rows or longer values are
  // refused with a 422, so the page's rows are trimmed to fit before they are sent.
  const MAX_ROWS = 500;
  const MAX_RAW = 60;
  const MAX_SHOWN = 100;
  const MAX_URL = 2000;
  const MAX_LINES = 20000; // a very large page is read only up to here
  function fit(found) {
    const trim = (row, maxName) => {
      const out = {};
      for (const [key, value] of Object.entries(row)) {
        if (key === "raw") out.raw = Object.fromEntries(Object.entries(value).slice(0, MAX_RAW).map(([k, v]) => [k, String(v)]));
        else if (key === "name") out.name = String(value).slice(0, maxName);
        else if (key === "url") {
          if (typeof value === "string" && value.length <= MAX_URL) out.url = value;
        } else out[key] = typeof value === "string" && !["kind", "product_ref"].includes(key) ? value.slice(0, MAX_SHOWN) : value;
      }
      return out;
    };
    return {
      ...found,
      products: found.products.slice(0, MAX_ROWS).map((row) => trim(row, 300)),
      keywords: found.keywords.slice(0, MAX_ROWS).map((row) => trim(row, 200)),
    };
  }

  const exported = { normalize, parseFastMoss, parseKalodata, parseCreativeCenter, parseSearchInsights, parserFor, fit };
  if (typeof module !== "undefined") {
    module.exports = exported;
    return;
  }

  /** What the parsers read: the page's tables (headers, then each row's cells and links) and lines. */
  function pageData() {
    const root = document.querySelector("main") || document.body;
    const text = (element) => (element.innerText || "").trim();
    const tables = [];
    let headersOnly = null;
    for (const table of root.querySelectorAll("table")) {
      const headers = Array.from(table.querySelectorAll("thead th, thead td")).map(text);
      const rows = Array.from(table.querySelectorAll("tbody tr"))
        .filter((row) => row.querySelector("td"))
        .map((row) => ({
          cells: Array.from(row.children).map(text),
          links: Array.from(row.querySelectorAll("a[href]")).map((a) => a.href),
        }));
      // A table with a fixed header keeps it in a table of its own, just before the rows
      if (headers.length && !rows.length) headersOnly = headers;
      else {
        tables.push({ headers: headers.length ? headers : headersOnly || [], rows });
        headersOnly = null;
      }
    }
    const grid = Array.from(root.querySelectorAll("[role='row']"));
    if (!tables.length && grid.length) {
      const headerRow = grid.find((row) => row.querySelector("[role='columnheader']"));
      tables.push({
        headers: headerRow ? Array.from(headerRow.querySelectorAll("[role='columnheader']")).map(text) : [],
        rows: grid
          .filter((row) => row !== headerRow)
          .map((row) => ({
            cells: Array.from(row.querySelectorAll("[role='cell'], [role='gridcell']")).map(text),
            links: Array.from(row.querySelectorAll("a[href]")).map((a) => a.href),
          })),
      });
    }
    return { url: location.href, title: text(root.querySelector("h1") || document.createElement("h1")), lines: root.innerText.split("\n").slice(0, MAX_LINES), tables };
  }

  chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
    if (message?.type !== "trends-read") return false;
    const parse = parserFor(location.href);
    const found = parse ? fit(parse(pageData())) : null;
    sendResponse(
      found && (found.products.length || found.keywords.length)
        ? { ok: true, ...found, pageUrl: location.href }
        : { ok: false, reason: "No product, keyword or topic rows on this page yet. Wait for the list to load, then press again." },
    );
    return false;
  });
})();
