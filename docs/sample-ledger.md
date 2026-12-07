# Sample ledger

A list of the free samples you asked sellers for, when each one arrived and the day to post its video
by. Page: **Samples** in the dashboard. API: `/api/v1/samples`. Entry is by hand; nothing is read from
TikTok.

## Why

- Sellers and TikTok Shop give fewer samples to creators who miss posting deadlines.
- A sample in hand is the chance to film a real part of your own (your hands, the real product).
- Vietnam's Advertising Law 75/2025 forbids advertising a product you have not used. The ledger records
  that the product came to you and when.

## What a sample holds

| Field | Meaning |
|---|---|
| Product | A product collected by the extension (`marketplace_products`) |
| Requested on, arrived on | Dates; giving the arrival date marks the sample **in hand** |
| Post by | The deadline. Empty: **14 days after it arrived** (see below). Always editable |
| Collaboration | `open` or `target`; with a target collaboration its rate overrides the open one |
| Commission % | The rate that applies (0–100) |
| Status | `requested`, `received` (in hand), `posted`, `cancelled`; marking it posted keeps the day |
| Note | Free text, up to 1000 characters. Do not write personal data here |

The 14 days come from a third-party TikTok Shop guide and are **not confirmed for TikTok Shop
Vietnam**. Use the date your seller or the affiliate center gives you (`DEFAULT_POST_DAYS` in
`domains/marketing/products/samples.py`).

## Deadlines and reminders

- A sample in hand and not posted is **due soon** from 3 days before its deadline, and **overdue** after
  it. The list is sorted by deadline and highlights both.
- Reading the list leaves a notification for each due sample (`sample_due_soon`, `sample_overdue`),
  once per sample, state and deadline. There is no scheduler: open the dashboard to get them.
- Each sample shows the videos made for its product: projects in the studio, and which of them are
  finished (`videos/<project>/video.mp4`), with links to the studio.

## Data

Table `marketing.product_samples` (migration `a7c1e9d3b5f2`). Removing a product hides it but keeps its
samples.
