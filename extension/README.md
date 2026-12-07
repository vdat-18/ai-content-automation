# AIC Collector (Chrome extension)

Runs in your own Chrome. You log in and solve any security check; the extension pauses and resumes by itself.

1. Start the API on `127.0.0.1:8000` (the extension talks to this address directly, not through the
   dashboard on port 8080, so nginx basic auth does not protect it).
2. `chrome://extensions` → Developer mode → Load unpacked → this folder.
3. One product: open a TikTok Shop product page and press "Send this product" in the popup. "Make a video
   from it" then opens the product in the dashboard.
4. Many products: open "Collect many products", log in and clear any captcha on TikTok Shop, then press
   "Collect everything: home page + 28 categories, then every product page". It reads the home page and each
   category, then opens the product pages from `GET /api/v1/products/queue`. The tab count (default 20,
   at most 20) is used for both parts. At a captcha or login it pauses all tabs and waits for you.
   "Capture this page" sends the page you are looking at.
5. Download results from the popup (Excel, JSON) or `GET /api/v1/products/export?format=json|xlsx`.
6. Reference images: approve the search keywords in the dashboard under AI memory → Reference scenes, then
   press "Collect Pinterest images for approved keywords" (log in to Pinterest first; 3 tabs by default, at
   most 5). Images land in `GET /api/v1/products/reference-images`.

## Politeness and safety

- The pause between two product tabs starts at 3 s, doubles (with jitter, up to 120 s) after every captcha and shrinks back by 10% after each good page. At most 20 pages are opened per minute.
- Captcha waves (tabs hit at the same moment count once): 3 in 10 minutes stop the run; a new run is refused until the window has passed.
- When a captcha or login is waiting for you and nobody clears it within 15 minutes, the run stops.
- A product page that stays empty is skipped; a product not sold in your region is skipped and remembered.
- TikTok and Pinterest runs are separate: each has its own queue, tabs and pauses.
- The extension never solves captchas: you do, and it carries on.
- Tests: `node --test extension/tests/`.

## Dub a Douyin video

Open a video on `www.douyin.com`, let it play, fill in the creator (shown as the source), tick "I have the right to reuse this video" and press "Send this video to Dub". The extension copies that one video from your own browser (it never runs by itself and never crawls) and sends it to `PUT /api/v1/dubs/upload` with the page address as the source. Translate and voice it on the Dub page.

- Only `douyin.com`, `douyinvod.com` and `douyincdn.com` addresses are fetched.
- Streamed videos (`blob:` addresses) cannot be copied; download the file yourself and upload it on the Dub page.
- Douyin changes its pages often; this was not run against the live site, so expect to adjust `douyin.js`.

## Send a post's numbers to the results ledger

Open the analytics page of one of **your own** posts in TikTok Studio (`www.tiktok.com/tiktokstudio/...`),
wait for the numbers to load and press "Send these numbers to the ledger". `studio.js` reads the label and
value pairs the page shows (only when you press the button, never by itself) and sends them with the page
address to `POST /api/v1/results/capture`, which keeps the labels it knows and lists the others. Add the post
on the Results page first; it is found by the video id in its address. See `docs/results-ledger.md`.

- The parser was written against a hand-written page (`tests/fixtures/studio-analytics.html`), not the live
  site; TikTok Studio changes its pages, so expect to adjust `studio.js`.

## Send trends to the tool

Open a product list or product page on FastMoss or Kalodata, trending hashtags or keyword insights in
TikTok Creative Center, or Creator Search Insights (`www.tiktok.com/inspiration`), wait for the rows to
load and press "Send these trends to the tool". `trends.js` reads only the rows the page shows (only when
you press the button, never by itself) and sends them with the page address to
`POST /api/v1/trends/capture`. The Trends page ranks the products by an opportunity score with its
formula shown. See `docs/trend-signals.md`.

- Each site has its own parser in `trends.js`; they were written against hand-written pages
  (`tests/fixtures/fastmoss-*.html`, `kalodata-products.html`, `creative-center-*.html`,
  `search-insights.html`), not the live sites. Their column names and layouts are guesses and will break
  when the sites change, so expect to adjust `trends.js`.
- The numbers of FastMoss and Kalodata are estimates.

## Search suggestions and comments

- **Search suggestions**: on a TikTok search page (`www.tiktok.com/search...`) press "Send these search
  suggestions". `search.js` reads the suggestions in the search box and the "Others searched for" and
  "Related searches" sections and sends them with the query to `POST /api/v1/keywords/capture`. The Trends
  page lists them with "Use as search keyword".
- **Comments**: on one of your own videos or the TikTok Studio comments page press "Send these comments".
  `comments.js` reads the text, likes, time text and whether you replied (never the commenter's name) and
  sends them with the video link to `POST /api/v1/comments/capture`; the Results page shows them under the
  post. On the Studio page without a video id in its address, paste the video link in the popup.
- Both run only when you press the button and read only the open page. Their selectors are guesses, tested
  on hand-written pages (`tests/fixtures/search-suggestions.html`, `video-comments.html`), not the live
  site; expect to adjust `search.js` and `comments.js`. See `docs/keyword-and-comments.md`.
