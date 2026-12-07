# Dubbing a video into Vietnamese

A second flow next to the product-ad pipeline: take a short video you may reuse, say it again in Vietnamese
and post it with the source credited. Page: **Dub video** in the dashboard. API: `/api/v1/dubs`.

## Steps

1. **Add the video.** Either upload a file on the Dub page, or open a video on `douyin.com` and press
   "Send this video to Dub" in the Chrome extension (it copies the one video you are watching from your own
   browser; see `extension/README.md`). Both call `PUT /api/v1/dubs/upload` and both need:
   - `rights=confirmed`: the sender says they may reuse the video (422 without it);
   - `source_url`: the web address of the original (http or https); `creator` is optional.
   The video must be 1 to 180 seconds long and at most 150 MB (mp4, mov or webm).
2. **Translate** (`POST /{id}/translate`, background). faster-whisper listens and finds the language, then
   one BAML call (`TranslateDub`) writes a Vietnamese line for every spoken piece with a word limit that
   fits the piece. A line over the limit is shortened by the voice shortener. Pieces too short to say
   anything are dropped and their time goes to the piece before them.
3. **Check the lines** (`PUT /{id}/lines`). Only the Vietnamese text changes; times stay.
4. **Dub** (`POST /{id}/dub`, background). Each line is read by the TTS model and speeded up to fit its
   moment (at most 1.5x; a line that still does not fit is listed as `too_fast_pieces`). The voice track
   keeps the original timing, so the picture and the voice stay in step. The original voice is dropped; the
   default background music is added under the voice. Captions follow the voice, and a credit line
   `Nguồn: <creator or site>` stays on the picture for the whole video. `WriteDubPost` writes three captions
   and hashtags; each caption ends with the credit and the source address.
5. **Post.** `GET /{id}/package` is a zip with `video.mp4`, `cover.jpg`, `caption.txt` and `source.txt`.
   Nothing is posted for you; add TikTok's AI-generated label when you post.

## Rules this flow keeps

- Crediting the source is not a licence. The confirmation is the sender's statement, not a check.
- The backend never downloads from Douyin or any other site: it only receives files.
- The extension runs only when the person presses the button, copies one video, and fetches only from
  `douyin.com`, `douyinvod.com` and `douyincdn.com`.
- Subtitles burned into the original picture and watermarks are not removed. Check the result.
- Voice and caption calls are written to the AI usage ledger under the workstream `video_dub`.
- A step that was running when the server stopped is marked failed on the next start; run it again.

## Data

Table `marketing.dub_projects` (migration `d3f4a5b6c7d8`): status, message, source, creator, title, language,
seconds, `segments` (start, end, slot, text, vi) and `package`. Files are in `media/dubs/<id>/`:
`source.mp4`, `dub.mp4`, `cover.jpg`.
