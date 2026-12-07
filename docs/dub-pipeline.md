# Dubbing a video into Vietnamese

A second flow next to the product-ad pipeline: take a short video you may reuse, say it again in Vietnamese
and post it with the source credited. Page: **Dub video** in the dashboard. API: `/api/v1/dubs`.

## Steps

1. **Add the video.** Either upload a file on the Dub page, or open a video on `douyin.com` and press
   "Send this video to Dub" in the Chrome extension (it copies the one video you are watching from your own
   browser; see `extension/README.md`). Both call `PUT /api/v1/dubs/upload` and both need:
   - `rights=confirmed`: the sender says they may reuse the video (422 without it);
   - `source_url`: the web address of the original (http or https); `creator` is optional.
   The video (or the part kept) must be 1 to 180 seconds long and at most 150 MB (mp4, mov or
   webm). For a longer video give `start` and `end` in seconds: only that part is kept, cut on the
   exact frame. Several files can be added at once, each with its own source address.
2. **Translate** (`POST /{id}/translate`, background). faster-whisper listens and finds the language, then
   one BAML call (`TranslateDub`) writes a Vietnamese line for every spoken piece with a word limit that
   fits the piece. A line over the limit is shortened by the voice shortener. Pieces too short to say
   anything are dropped and their time goes to the piece before them.
   The prompt asks for modest claims. Then every line is checked against
   `config/flagged_words.json` (absolute claims, medical promises, other apps, gifts for a tap,
   from rule `product-ad-7-claims-safety`); a line that says one gets `flags` and is shown in red.
   Nothing is rewritten by itself.
3. **Check the lines** (`PUT /{id}/lines`). Only the Vietnamese text changes; times stay, and the
   flags are checked again.
4. **Dub** (`POST /{id}/dub`, background). Each line is read by the TTS model and speeded up to fit its
   moment (at most 1.5x; a line that still does not fit is listed as `too_fast_pieces`). The voice track
   keeps the original timing, so the picture and the voice stay in step. The original sound is
   dropped, or with `original: true` kept at a quarter of its level and dipping while the new voice
   speaks (the old voice is still faintly heard: it cannot be pulled out of the music); the default
   background music is added under the voice the same way. Captions follow the voice, and a credit line
   `Nguồn: <creator or site>` stays on the picture for the whole video. `WriteDubPost` writes three captions
   and hashtags; each caption ends with the credit and the source address.
5. **Your own part** (`PUT /{id}/own`, a video of 3 to 60 seconds with sound). Film your face, your
   voice or the real product and what you think of it; it plays before the dub, on a 1080x1920
   picture, with "Quảng cáo" on it when the dub is an ad. TikTok Shop counts reused content "even with
   small edits" as unoriginal, and a creator's own commentary, demo or face as original, so the video
   and the zip cannot be downloaded without this part (409). It can be added before or after the dub
   and replaced; dubbing again puts it first again. `GET /{id}/video` (without `download`) still
   plays the dub alone for checking.
6. **Post.** `GET /{id}/package` is a zip with `video.mp4` (your part, then the dub), `cover.jpg`,
   `caption.txt`, `subtitles.srt`, `transcript.txt`, `source.txt` and `checklist.txt`. Nothing is posted for you. `flagged_pieces` lists
   the lines to rewrite first; the checklist names the TikTok settings to switch on (AI-generated
   content, branded content).

## Phụ đề và bản ghi lời (`subtitles.srt`, `transcript.txt`)

Gói đăng (`GET /{id}/package`) có thêm hai file, và mỗi file tải riêng được:

- `subtitles.srt` (`GET /{id}/subtitles.srt`): các câu tiếng Việt đúng như bạn đã sửa, mỗi câu trong
  khoảng `start` đến `end` của nó, giờ dạng `HH:MM:SS,mmm`. Câu trống được bỏ. Giờ đã cộng thêm độ dài
  phần của bạn (`own_seconds`) vì video đăng phát phần của bạn trước; chưa có phần đó thì giờ tính từ
  đầu bản lồng tiếng. Tải lên YouTube hoặc Facebook làm phụ đề tiếng Việt (hai nơi này lập chỉ mục phụ
  đề).
- `transcript.txt` (`GET /{id}/transcript.txt`): để đọc và rà soát, mỗi đoạn gồm thời gian, câu gốc
  (`Gốc:`), câu tiếng Việt (`Việt:`) và, nếu câu nói từ bị cấm trong `config/flagged_words.json`, dòng
  `CẢNH BÁO từ cấm:` kèm các từ đó. Trang Dub có hai nút tải cạnh nút tải gói.

## Disclosure

Every finished video, dubbed or made by the product-ad flow, carries an AI mark in the MP4 metadata
(`comment`, `description`, `ai_generated=true`, `ai_disclosure`; read it with
`ffprobe -show_entries format_tags`), as the AI Law 134/2025 asks. It is plain metadata, not C2PA: the
decree that fixes the format was not out yet. With `ad_label: true` (the default) "Quảng cáo" stays in
the top right corner of the picture and `#quangcao` is the first hashtag, as the Advertising Law
75/2025 asks of an ad. Set `ad_label: false` for a video that sells nothing. The word list
`config/flagged_words.json` is shared with the product-ad flow, whose post package lists the shots and
captions that say a listed word under `flagged`.

## Many videos

`POST /{id}/translate` with `{"then_dub": true, "captions": …, "music": …, "original": …, "ad_label": …}` goes on to
the dubbed video without stopping for the lines (they can still be changed and dubbed again). The page
uses it for "Translate and dub them by themselves" and "Dub all waiting". The server works on one video
at a time; the others show "Waiting for the video before it".

## Cost

Every paid call is written to the AI usage ledger under the workstream `video_dub` with the dub id as
`run_id`: `translate`, `shorten`, `voice` (one per line read) and `post`. `GET /{id}/usage` and the
page show the count by kind; a price appears only when the ledger has one (the providers do not send
it today).

## Rules this flow keeps

- Crediting the source is not a licence. The confirmation is the sender's statement, not a check.
- The backend never downloads from Douyin or any other site: it only receives files.
- The extension runs only when the person presses the button, copies one video, and fetches only from
  `douyin.com`, `douyinvod.com` and `douyincdn.com`.
- Subtitles burned into the original picture and watermarks are not removed. Check the result.
- Voice and caption calls are written to the AI usage ledger under the workstream `video_dub`.
- A step that was running when the server stopped is marked failed on the next start; run it again.

## Data

Table `marketing.dub_projects` (migrations `d3f4a5b6c7d8`, `e4a5b6c7d8e9`): status, message, source,
creator, title, language, seconds, `segments` (start, end, slot, text, vi), `package` and `own_seconds`.
Files are in `media/dubs/<id>/`: `source.mp4`, `dub.mp4`, `cover.jpg`, `own.mp4`, `final.mp4`.
