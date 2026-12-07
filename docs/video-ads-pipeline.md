# Design: from brief to video ad, with images as the anchor

Status: implemented (see the README). This file is kept as the original design; some details have
changed since: the video follows a person from the user's photos, there is a voice-over, keyframes are
cropped to 9:16, there is no separate script review (the brief writer checks its own work), every
shot gets its own reference photo (section 4 below no longer applies: no two shots share one while
the pool allows) and a video has 1 to 7 shots, each filmed for 15 seconds. Goal: a short video ad stitched
from several clips where **the product and the setting look the same in every clip** and match the
real product.

## 1. Why images come before video

The video model only makes short clips, and every generation "invents" things again. Given text alone,
the product changes colour and shape, label text changes, and the setting shifts between clips. The
cure: **every clip starts from a reviewed keyframe image** (image-to-video), and every keyframe is made
from the **real product photos** plus a **reference setting image**. Images are much cheaper than
video, so a mistake is fixed at the image stage instead of burning video money.

## 2. Overall flow

```
product + real photos + product data + reference images + user idea + creative rules
  → [1] Concept + storyboard (one agent call)
  → [2] Master keyframe: the product placed in the reference setting        ← you review it
  → [3] Keyframes of the remaining shots, made from the master and the real product photos
  → [4] Automatic check of every keyframe (right product, right setting); regenerate if wrong
  → [5] Each keyframe → one short video clip (image-to-video)
  → [6] Stitch clips + text + voice-over into one video
```

Every step stores its result so a step can be rerun on its own.

## 3. What the brief reads

| Input | Used for |
|---|---|
| Product data (title, price, sales, rating, specifications, description) | Selling angle and true details; no invented features |
| Real product photos | Colour, shape, details; also the source images for the image model |
| Reference images and their descriptions (written by the screening model) | Settings to borrow |
| The user's idea (optional) | Creative direction, which the agent enriches |
| Selling angles from reviews (optional) | Buyers' own words; see below |
| **Creative rules** | Opening-hook rules, TikTok Shop banned words, visual rules, accumulated lessons |
| **Product type** | A way of filming that suits the type (household goods differ from cosmetics) |

### Selling angles from reviews

A product page embeds only its first 5 reviews (TikTok refuses the call for the next page), so
capturing a product keeps the text of those 5 in `reviews`, without the reviewer's name, avatar,
@usernames or phone numbers. In the Idea step "Add the N reviews from the product page" puts
them in the box, and the user can paste more reviews or comments under videos (one per line, or
separated by blank lines; at least 3). Products captured before this change get their reviews
the next time they are captured. Then the AI groups what several shoppers repeat into at most 6 themes: what they want,
what they feared, what disappointed them and what pleased them (`POST /products/{id}/reviews`).
Each theme gives quotes, an angle and an opening line. "Use this angle" adds the angle to the
idea.

- `@usernames` and phone numbers are removed before the model sees the text, and the pasted
  text is not stored: only the themes are, in `reviews/<id>.json`. The reviews kept with a
  product never go into the product facts the other AI steps read.
- A quote is kept only if it is found word for word in the pasted reviews, and "in N of M
  reviews" is counted here, not by the model. A theme without a real quote is dropped.
- An opening line follows the hook checks (at most 10 words, no flagged word, no number the
  product data does not give). Flagged words in the angle are shown as a warning.
- For a complaint, the angle says what to tell buyers before they order, never that the problem
  does not exist.

## 4. How many reference images per product

Recommendation: **one main reference image per video; when a product gets several videos, a different
image for each video.**

- **Inside one video, use one setting.** The clips must show the same room and the same light to
  stitch into one continuous video. Several different references in one video make the setting jump,
  and the image model accepts only a limited number of input images per call.
- **Between videos of the same product, change the reference image.** That is the source of variety
  for N ads (together with changing the selling angle, the audience and the hook).
- **Controlled exception:** one extra reference image is allowed for a shot or two that needs another
  setting (for example a close-up of use), but the default is one.

To pick the main image for each video: take the most different candidates, let the agent choose the one
that fits the product and the idea, and drop images already used by earlier videos of the same product.

## 5. The brief becomes a concept and a storyboard

A brief now contains:

- **Concept:** selling angle, audience, hook, tone, the chosen main reference image, and a description
  of the video's "world" (setting, light, colours).
- **A storyboard of 4 to 6 shots**, each with: role (hook, problem, demo, benefit, call to action), a
  description of the picture, the **keyframe prompt**, the **motion prompt** for the clip (camera, short
  action), duration, on-screen text and the spoken line.

The principle stays: the agent does everything in one call, and the user may add ideas and edit.

## 6. Keeping product and setting consistent

1. **Master keyframe first.** Make one image that places the real product in the reference setting (the
   image model receives the product photos and the setting image as input). The user approves it before
   anything else is made: if this image is right, the whole video is right.
2. **The remaining shots are generated from the master keyframe**, with the real product photos sent
   again on every call, changing only the camera angle and the action.
3. **An automatic check with the screening model** after each keyframe: against the real product
   photos (colour, shape, quantity, label text) and against the master keyframe (same setting, same
   light). If wrong, regenerate a few times at most, then tell the user.
4. **Clips:** each clip is made from exactly one keyframe (image-to-video). If the video model supports
   first and last frames, the next shot's keyframe can serve as the last frame for a smooth transition.

(The first version avoided human faces. That has since changed: a person from the user's photo
library appears in the ads, and every image is checked against that photo.)

## 7. Approval points (save money)

1. Approve the storyboard (text, cheap).
2. **Approve the master keyframe** (image, cheap). This is the most important gate.
3. The other keyframes are checked automatically; the user only skims and deletes bad shots.
4. Only then are clips made (expensive).

### Hook variants (A/B)

Once the main video is made, the Finish step can try other opening lines on the same clips
(`POST /products/{id}/hooks`, then `POST /products/{id}/hooks/{hook_id}/video`). The AI writes
3 hooks of about 8 words and at most 10 (every Vietnamese syllable counts as a word) (a question, a situation, a pain and its benefit). A hook is left out
when it says a word from `config/flagged_words.json`, a number the product data does not give, or
the current opening line. A hook video changes only the first line (voice, caption and on-screen
text): every clip, the captions, stickers and music follow the main video, so it costs one voice
reading and no clip. Its files are in `videos/<id>/hook_N/` and it downloads as `<id>_hook_N.mp4`,
so a posted video can be traced back to its hook. It carries the AI mark and the ad label like the
main video. An opening where the person speaks gets no hooks: its words come from the filmed clip.
Writing new hooks replaces the earlier ones and their videos.

### Reply to a comment with a video

The Finish step can answer a question viewers ask under a video ("da dầu dùng được không?") with
a short video read over the clips already made, posted with TikTok's "Trả lời bằng video" (reply
with video). The tool never posts or sends a message itself.

- `POST /products/{id}/replies` with `{"comment": "..."}` takes the @names and phone numbers out of
  the pasted comment, keeps only the question (never the commenter's name) and asks the AI for an
  answer of 2 or 3 sentences, at most 45 words, only from the product data and the approved
  script. When they do not answer the question, the AI says what is missing instead of guessing,
  and the card suggests filming the answer yourself (or typing it).
- An answer is checked like a hook: no word from `config/flagged_words.json`, no number that
  neither the product data nor the script gives, no @name. `GET /products/{id}/replies` lists the
  replies with what to change, if anything.
- `POST /products/{id}/replies/{reply_id}/video` with `{"answer": "..."}` keeps the (edited) answer,
  checks it again and reads it over up to 3 approved scenes whose clips are ready and show no one
  speaking, one sentence per scene, in story order. It costs one voice reading per sentence and no
  clip; the 409 says to make the clips first when none is ready. The video has captions at the
  bottom and no price stickers, so the top of the picture stays free for TikTok's comment sticker
  (only the small "Quảng cáo" label sits in the top right corner). It carries the AI mark and the
  ad label like the main video, and turning on TikTok's AI-generated label is still needed when
  posting, since the voice is made with AI.
- Files are in `videos/<id>/reply_N/`, the replies in `videos/<id>/replies.json`; the video
  downloads from `GET /products/{id}/replies/{reply_id}/video?download=true` as `<id>_reply_N.mp4`.

### Photo post

Once 2 scene images are approved, the studio can turn them into a TikTok photo post
(`POST /products/{id}/photos`) without any video call. Each approved scene (at most 10, in
script order) becomes a 1080x1920 slide with its on-screen text near the top, clear of TikTok's
buttons on the right and caption at the bottom; the last slide also shows the price card, put
where it hides the least of the picture. Every slide carries "Quảng cáo" and the AI mark in its
EXIF description. Flagged words in the slide text are named. `GET /products/{id}/photos.zip`
gives the slides as `01.jpg`, `02.jpg`… with `caption.txt` (the captions and hashtags of the
post package, `#quangcao` first) and `checklist.txt`, which asks to post them as photos in that
order and tag the product. Whether every Vietnamese affiliate account can tag a product on a
photo post was not checked; the checklist says to post the video instead when it cannot. The
slides live in `photos/<id>/` and making them again replaces them.

### Several videos at once, and what each one cost

On Products, "Pick for a batch" marks up to 20 products and "Start N videos" sends them to
`POST /products/batch`: each gets a new video id and runs the script and the first image. In
My videos, "Take every video in progress one step further" sends the videos in progress to the
same endpoint. For each video the batch runs what the studio's next button would (the script and
first image, the other scenes, or the video once every scene is approved) and stops at the same
approval points; a video whose images wait for a review, or that is already being made, is
skipped with the reason. At most 2 run at a time (`BATCH_RUNS`); the others wait as `queued`,
which is stored, and a restart marks them interrupted like a running one. The batch serves many
products, not copies of one video.

The Costs tab of My videos (`GET /products/costs`) lists each video's paid calls by step from the
usage ledger: images, clips, voice readings, hooks, review angles, with failed requests apart.
Only requests that succeeded are priced, with the prices per request in
`config/model_prices.json` (clip 999 ₫ and voice reading 20 ₫, from `docs/model-limits.md`).
Image and AI-text calls are counted but stay unpriced until their price is measured. Images or
clips beyond one per scene count as remade. Cost per order is not computed: the tool has no
order data yet.

### Version without music

TikTok business accounts may only use the Commercial Music Library for commercial content, that
music can only be added inside the TikTok app, and a pre-mixed track without a clear licence can
get a sales video muted or removed. So every video built with background music is also kept as
`videos/<id>/video_no_music.mp4` (hook variants in `hook_N/` too): the same picture, captions,
stickers, AI mark and ad label, with only the voice-over and the sound effects. It is not encoded
again: the voice and effects are mixed once more without the music (audio only) and laid on the
finished picture by stream copy, about 2.5 s more on a 29 s build. It downloads with
`GET /products/{id}/video?download=true&music=false` (`/hooks/{hook_id}/video?music=false` for a
hook) as `<id>_no_music.mp4`; a video made without music answers with itself, and one made before
this was kept answers 404 until it is built again. The posting checklist asks to post this version
and pick a sound in the app.

Every bundled music track has its licence in `config/music_licences.json` (`title`, `source`,
`licence`, `url`, keyed by file name, next to the tracks; a track set with `AIC_BGM_PATH` is looked
up in a `music_licences.json` beside it). The build logs a warning for a track with no entry or an
`unknown` licence, keeps the entry in `video.json` (`music_track`), and the Finish step shows it.
The source of `default_bgm.wav` is not known, so it is marked `unknown`: post the version without
music until a track with a known licence replaces it.

### Bản im lặng (chữ và nhạc, không giọng đọc)

Nhiều người lướt TikTok khi tắt tiếng. Trong 13.788 video TikTok Shop (Virlo, số liệu mô tả, không
phải thí nghiệm), video "im lặng" có chữ trên màn hình và nhạc có trung vị 2.003 lượt xem, so với 634
của video cận cảnh sản phẩm và 1.037 của video nói trước camera. Vì vậy, khi video chính đã làm xong,
bước Hoàn tất có thể làm thêm một **bản im lặng** từ chính các clip đó.

- `POST /products/{id}/silent/video` làm bản im lặng; `GET /products/{id}/silent` cho biết đã làm
  chưa, chữ của từng cảnh và bản nhạc; `GET /products/{id}/silent/video?download=true` tải về thành
  `<id>_silent.mp4` (`&music=false`: `<id>_silent_no_music.mp4`). Chưa có video chính thì trả 409.
- **Không tốn tiền gọi model**: không gọi video, không đọc giọng, không gọi AI viết chữ. Chữ được làm
  bằng code từ kịch bản đã duyệt (`silent.py`).
- Mỗi cảnh hiện suốt cảnh: **dòng chính** là chữ trên màn hình (`on_screen_text`) của cảnh, màu hổ
  phách, cỡ chữ của phụ đề (88 px); **dòng phụ** màu trắng, nhỏ hơn (66 px, tối đa 3 dòng) là bản
  ngắn của lời đọc: lấy trọn câu vừa đủ, nếu câu đầu quá dài thì cắt ở dấu phẩy cuối cùng (khi còn
  ít nhất nửa) hoặc thêm "…". Tổng số chữ không quá số chữ đọc kịp trong thời lượng cảnh (3 chữ mỗi
  giây, dòng phụ tối đa 12 chữ). Lời đọc được viết lại theo cách viết thường gặp (phom → form,
  cốt-tông → cotton). Cảnh không có chữ trên màn hình thì lấy bản ngắn của lời đọc làm dòng chính;
  dòng phụ chỉ lặp lại dòng chính thì bỏ.
- **Vùng an toàn**: khối chữ canh giữa, rộng tối đa 840 px nên chừa 120 px mỗi bên (tránh cột nút của
  TikTok bên phải) và kết thúc ở dòng 1310 px như phụ đề (trên phần chữ và nút TikTok vẽ ở dưới). Chữ
  có viền tối và bóng để đọc được trên nền sáng. Bản im lặng không dán nhãn giá (sticker), để nhãn
  không đè lên chữ.
- Mỗi cảnh dài bằng cảnh đó trong video chính (lấy `shot_seconds` từ `voiceover.json` của video
  chính), nên hai video dài như nhau. Vẫn có rung tay, chỉnh màu, dấu AI trong tệp, chữ
  "Quảng cáo" ở góc trên bên phải và ảnh bìa riêng có chữ (`GET /products/{id}/silent/cover`).
- Nhạc nền là bản nhạc có giấy phép như video chính (`config/music_licences.json`, `music_track`
  trong `video.json`); bản không nhạc (`video_no_music.mp4`) cũng được giữ, khi đó video không có
  tiếng: đăng rồi chọn nhạc trong Thư viện nhạc thương mại của TikTok.
- Tệp nằm trong `videos/<id>/silent/` (`video.json` có thêm `texts`, chữ của từng cảnh). Làm lại thì
  ghi đè.
- Gói đăng bài `post-package.zip` có thêm `video_silent.mp4`, `video_silent_no_music.mp4` và
  `cover_silent.jpg` khi đã làm,
  và danh sách việc cần làm thêm một bước: đăng bản im lặng vào ngày khác với video chính.
- Kiểm tra trùng lặp coi bản im lặng là một loại riêng (`silent`, mã `video:<id>/silent`, chữ trên
  màn hình thay cho lời đọc). Vì dùng lại đủ clip của video chính nên thường ra "gần giống" video
  chính: đừng đăng cả hai trên cùng tài khoản trong cùng ngày. Sổ kết quả nhận `source_kind`
  `silent` (không có `variant_id`) để so bản im lặng với video có giọng.

### Search phrase and posting on other platforms

Search is a growing way shoppers find videos on TikTok, and creators who rank put the same buyer
phrase in the voice, the on-screen text, the caption, the cover and a pinned comment. So the brief
picks one `search_keyword`: 2 to 5 everyday Vietnamese words a shopper would type in TikTok search
(for example "máy hút bụi mini cầm tay"), from the product facts, and the first shot says it in its
on-screen text or voice-over. It can be edited with the rest of the brief.

`POST /products/{id}/post-package` reuses that phrase (an older brief without one gets a phrase
from the model) and returns, besides the 3 captions:

- `search_keyword`; every caption has it in its first sentence;
- `hashtags`: 3 to 5 for TikTok, `#quangcao` first, then the phrase as a hashtag;
- `cover_text`: at most 6 words for the cover picture, with the phrase;
- `pinned_comment`: the answer to a likely buyer question, from the product facts and the script
  only, with the phrase and no link;
- `search_problems`: each place that lacks the phrase (shot 1, the first sentence of a caption,
  the cover text, the pinned comment) or a cover text longer than 6 words, checked in code; the
  Finish step shows them. Flagged words are also looked for in the cover text and pinned comment;
- `facebook.caption` (Facebook and Instagram Reels) and `youtube.title` / `youtube.description`
  (YouTube Shorts), made in code from the first caption with the phrase in its first sentence:
  no product link (Facebook shows fewer posts with a link in the caption, and the TikTok Shop link
  does not sell on YouTube), at most 5 hashtags, and a title of at most 100 characters that starts
  with the phrase followed by the selling angle;
- `cross_post_checklist`: upload the clean file from here to each platform, never a video
  downloaded from TikTok (its watermark lowers reach on Facebook and Instagram); post the version
  without music on YouTube Shorts, where copyrighted music gets a Short blocked; turn on the AI
  label on each platform; put the cover text on the cover and pin the comment.

`GET /products/{id}/post-package.zip` (`<id>_post.zip`) holds `video.mp4`, `video_no_music.mp4`
when the video has music, `cover.jpg`, `tiktok.txt` (phrase, cover text, captions, hashtags and
pinned comment), `facebook.txt`, `youtube.txt` and `checklist.txt` (the TikTok steps, then the
other platforms). It answers 404 until the video is stitched and the post package written. A
hook video changes the opening line, so it may no longer say the phrase; the main video does.

### Kiểu video, kiểu hook và loạt video đánh số

Số liệu tham khảo (Virlo, 13.788 video TikTok Shop ở Mỹ và Anh, chỉ mô tả, không phải thí nghiệm):
video quay cận sản phẩm có trung vị lượt xem thấp nhất (634), nói thẳng vào camera 1.037, còn tay
dùng sản phẩm 1.946 và hướng dẫn từng bước 1.895. TikTok Shop Academy gợi ý review cá nhân, trước và
sau, mở hộp, hướng dẫn từng bước. Hook phải nói về sản phẩm trong 3 đến 6 giây đầu và mở bằng một
kết quả **nhìn thấy được**, không hứa một hiệu quả: bình luận nghi ngờ có thể khiến bài bị xét lại.

**Kiểu video** (`video_format`), chọn ở bước Idea, mặc định là `review`:

| Giá trị | Trên màn hình | Cách kể |
|---|---|---|
| `review` | Personal review | Một người mua dùng thử và nói thật điều mình thấy: nhu cầu, cách dùng, kết quả |
| `hands_on` | Hands using the product | Sau cảnh mở đầu, mọi cảnh là tay dùng sản phẩm cận cảnh, từng bước dùng thật |
| `tutorial` | Step-by-step tutorial | Mỗi cảnh một bước, chữ trên màn hình bắt đầu bằng "Bước 1", "Bước 2"... |
| `unboxing` | Unboxing | Mở hộp, lấy ra từng món đúng như dữ liệu sản phẩm liệt kê, rồi dùng lần đầu |
| `before_after` | Before and after | Cùng một thứ trước và sau khi dùng, cùng góc máy và ánh sáng |

Mọi kiểu đều mở bằng một kết quả thấy được ngay ở khung hình đầu (trạng thái sau khi dùng, sản phẩm
đang làm việc, hoặc cả bộ đã mở hộp). `before_after` chỉ dùng khi dữ liệu và ảnh sản phẩm cho thấy
một kết quả camera quay được: nếu không, AI ghi lý do và API **từ chối** kịch bản (409, "Choose
another format"); lượt gọi AI đó vẫn tính phí, kịch bản không được lưu, hãy chọn kiểu khác.

**Kiểu hook** (`hook_type`): `shock`, `story`, `bold_claim`, `question`, `pain_point`. Để trống thì
AI tự chọn; dù thế nào kịch bản cũng ghi lại kiểu đã dùng. Bước Scenes hiện kiểu video và kiểu
hook của kịch bản. Cả hai đi vào `POST /products/{id}/brief` và `POST /products/{id}/pipeline`
(`video_format`, `hook_type`).

**Sổ kết quả**: khi thêm một bài của dự án studio mà để trống, bài lấy `video_format` từ kịch bản
(video sản phẩm, biến thể hook, video trả lời; không áp cho bài ảnh) và `hook_type` (chỉ video sản
phẩm, vì biến thể hook và video trả lời có câu mở đầu riêng). Bảng "What wins" nhóm theo
"Video format" và "Hook type"; cột "Format" cũ (video, biến thể hook, bài ảnh...) nay tên là "Output".

**Loạt video đánh số** (Phần 1, 2, 3...): Douyin công khai thưởng người xem quay lại cùng một nhà
sáng tạo, nên các video của một sản phẩm có thể làm thành một loạt. Bật ở bước Idea ("Numbered
series") hoặc qua API:

- `GET /products/{id}/series`: loạt của sản phẩm (`{id}` là sản phẩm hoặc bất kỳ dự án nào của nó):
  `enabled`, `playlist_name`, `parts` (mỗi phần: dự án, số phần, tiêu đề, góc bán hàng, kiểu video).
- `PUT /products/{id}/series` với `playlist_name` và/hoặc `project_order` (danh sách id dự án):
  bật loạt, đổi tên danh sách phát hoặc đổi thứ tự. Tên mặc định là cụm từ khoá của kịch bản đầu
  tiên (hoặc 4 chữ đầu của tên sản phẩm) + " – review thật".
- `DELETE /products/{id}/series`: tắt loạt; các video vẫn giữ nguyên.

Thứ tự phần là thứ tự tạo dự án, trừ khi bạn đổi (các dự án không có trong `project_order` xếp sau,
theo thứ tự tạo); một dự án chưa có kịch bản là phần kế tiếp. Khi viết kịch bản cho một phần, AI
biết số phần và tiêu đề, góc bán hàng của các phần trước, nên chọn góc khác; câu cuối của giọng đọc
giữ lời kêu gọi mua rồi thêm một câu gợi tò mò cho phần sau. Gói đăng bài của một phần thêm "Phần N: "
vào chữ bìa và đầu mỗi caption (không tính vào giới hạn 6 chữ của chữ bìa), thêm " – Phần N" vào tiêu
đề YouTube, ghi `series_part` và `playlist`, đưa tên danh sách phát lên đầu `tiktok.txt` và thêm một
bước vào checklist: thêm video vào danh sách phát đó trên TikTok. Đổi thứ tự sau khi đã viết gói đăng
bài thì viết lại gói đó để số phần đúng.

### Phụ đề cho YouTube và Facebook (`subtitles.srt`)

YouTube và Facebook lập chỉ mục phụ đề, nên lời đọc có trong phụ đề giúp video dễ được tìm thấy hơn.
Khi dựng video (`build_video`), mỗi dòng chữ trên màn hình (cùng cách ngắt dòng với chữ chạy theo
tiếng) được ghi vào `videos/<id>/subtitles.srt` với giờ thật của từng từ, lấy từ `word_starts` trong
`voiceover.json` và cộng thêm thời điểm bắt đầu của cảnh trong video đã ghép. Chỉ ghi khi có giờ của
từ: cảnh nào chưa đo giờ thì không có phụ đề (không đoán giờ), video im lặng không có file này. File
nằm trong `<id>_post.zip`; trên YouTube Studio hoặc Facebook chọn "Tải phụ đề lên" (tiếng Việt).
Định dạng giờ là `HH:MM:SS,mmm`; dấu `<` `>` và xuống dòng trong chữ bị bỏ để không phá khối phụ đề.

### Bìa nhiều kiểu (`covers/`)

Bìa hiện trong kết quả tìm kiếm và lưới trang cá nhân. Ở bước Hoàn tất, nút "Make cover options"
(`POST /{id}/covers`) tạo tối đa 3 bìa từ ảnh cảnh đã duyệt, không gọi model nào: cảnh mở đầu (`hook`),
cảnh `demo` và cảnh kết quả (`call_to_action`); vai trò nào thiếu thì lấy cảnh chưa dùng gần giữa kịch
bản nhất, không bao giờ trùng cảnh. Mỗi bìa là ảnh 9:16 với chữ bìa của gói đăng bài in to, viền đen,
nằm trong vùng an toàn (cách mép trên 480 px và mép dưới 670 px, ngoài vùng lưới 3:4 và nút TikTok), cụm
từ tìm kiếm in nhỏ hơn, màu vàng, ngay dưới. Font là font phụ đề (`caption_font`).

Chọn một bìa (`PUT /{id}/covers/pick`, `{"variant": "hook"}`) thì bìa đó thành `cover.jpg` của video và
của gói đăng. Lựa chọn được ghi vào `videos/<id>/covers/covers.json` (`picked`, `picked_at`, và
`shot_index` của từng kiểu) để bảng kết quả sau này so sánh theo kiểu bìa; không thêm cột nào trong
cơ sở dữ liệu. Gói đăng chứa bìa đã chọn ở `cover.jpg` và cả ba kiểu ở `covers/`. Dựng lại video thì
các kiểu bìa cũ bị xoá (chúng vẽ từ video cũ) và phải tạo lại.

## 8. What had to be known before coding

- **The image and video models available** (names, capabilities). Minimum requirements: an image model
  that takes **several input images** (product and setting) for editing, and a video model that
  supports **image-to-video**. Measured limits are in [model-limits.md](model-limits.md).
- Aspect ratio (9:16 for TikTok), video length, number of shots, maximum clip length of the model.
- Voice-over and music: done at the stitching step.
