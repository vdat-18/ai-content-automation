# Từ khóa tìm kiếm và bình luận dưới video của bạn

Hai việc nhỏ, đều dùng extension đọc **trang bạn đang mở, khi bạn bấm** (không tự mở trang, không tự
cuộn, không chạy nền, không gọi mô hình AI):

- **A. Gợi ý tìm kiếm của TikTok**: tìm ra cụm từ người mua thật sự gõ, để chọn `search_keyword` của video.
- **B. Bình luận dưới video của chính bạn**: câu hỏi nào chưa được trả lời, bình luận nào đang nghi ngờ
  sản phẩm, để làm video trả lời bình luận và ghim bình luận.

Bảng mới (migration `d5a7c3e9f1b2`): `marketing.keyword_suggestions`, `marketing.post_comments`.

## A. Gợi ý tìm kiếm

TikTok không công bố lượng tìm kiếm tiếng Việt. Thứ bạn nhìn thấy được là **gợi ý trong ô tìm kiếm**,
mục **"Others searched for"** (Người khác cũng tìm kiếm) và **"Related searches"** (Tìm kiếm liên quan)
dưới kết quả. Đó là các cụm từ có người tìm thật, nhưng **không có số lượt tìm**. Công cụ chỉ đếm một cụm
xuất hiện trong bao nhiêu lần đọc của cùng một từ khóa gốc (cột "Seen"); đó là độ lặp lại, không phải
lượng tìm.

### Cách dùng

1. Mở trang **Trends**, kéo xuống thẻ **Search suggestions from TikTok**. Phần "Phrases to try" gợi ý
   các từ khóa gốc từ sản phẩm đã thu thập: tên sản phẩm (5 từ đầu, bỏ phần trong ngoặc và các từ bán hàng
   như "chính hãng", "freeship", "giá rẻ") và tên danh mục nhỏ nhất. Không gọi mô hình. Bấm vào một cụm sẽ mở
   tìm kiếm TikTok cho cụm đó.
2. Trên `tiktok.com`, tìm cụm đó, chờ kết quả tải (hoặc bấm vào ô tìm kiếm để hiện gợi ý), rồi bấm
   **"Send these search suggestions"** trong extension (mục 6).
3. Quay lại Trends: mỗi từ khóa gốc có bảng gợi ý (nguồn: ô tìm kiếm / others searched / related, số lần
   thấy). Chọn một video (dự án có kịch bản) rồi bấm **"Use as search keyword"**: dùng cùng đường với nút
   "Use this keyword" ở bảng từ khóa (`PUT /api/v1/products/{id}/brief`, giữ nguyên trạng thái duyệt).
4. Cụm đó rồi được gói đăng đưa vào cover, caption, bình luận ghim như mọi `search_keyword` khác; nhớ nói
   đúng cụm đó trong lời đọc và chữ trên màn hình.

### API

- `POST /api/v1/keywords/capture` `{seed, page_url, suggestions: [{term, kind}]}`, `kind` là
  `suggestion` (ô tìm kiếm), `others_searched` hoặc `related`. Bỏ ô trống, trùng và chính từ khóa gốc; không
  còn gì thì trả 422.
- `GET /api/v1/keywords?seed=...`: các lần đọc gộp theo từ khóa gốc (không phân biệt hoa thường và khoảng
  trắng thừa), mới nhất trước; cụm thấy nhiều lần nhất đứng trước.
- `GET /api/v1/keywords/seed-ideas`: các từ khóa gốc gợi ý từ sản phẩm đã thu thập.

### Giới hạn

- **Bộ chọn rất dễ vỡ.** `extension/search.js` đọc (a) các lựa chọn trong hộp `role="listbox"` dưới ô tìm kiếm,
  (b) mọi link `/search?...q=...` nằm dưới một tiêu đề "Others searched for" / "Related searches" (hoặc
  "Người khác cũng tìm kiếm" / "Tìm kiếm liên quan"). Từ khóa lấy từ tham số `q` của link. Các selector và
  tiêu đề là phỏng đoán, được kiểm thử trên trang HTML viết tay (`extension/tests/fixtures/search-suggestions.html`),
  **chưa chạy trên TikTok thật**; khi TikTok đổi giao diện cần sửa `search.js`.
- Hộp gợi ý có thể đóng lại khi cửa sổ extension lấy tiêu điểm; nếu không thấy gợi ý "Search box", các mục
  related và others searched vẫn đọc được. Chưa kiểm chứng điều này trên trang thật.
- Bình luận không phải dữ liệu thị trường: số liệu ở đây chỉ cho biết người ta *đang tìm gì*, không cho biết
  có bao nhiêu người.

## B. Bình luận dưới video của bạn

### Cách dùng

1. Thêm video vào trang **Results** như thường lệ (để bình luận được gắn vào bài đăng). Có thể đọc bình luận
   trước khi thêm: chúng được tìm lại theo mã video khi bạn mở bảng bình luận.
2. Mở **video của chính bạn** trên `tiktok.com` (`.../@you/video/...`) hoặc trang bình luận của **TikTok
   Studio** (`tiktokstudio/comment`), cuộn tới khi bình luận hiện ra, bấm **"Send these comments"** trong
   extension (mục 7). Trang Studio thường không có mã video trong địa chỉ: extension thử tham số `item_id` /
   `video_id` / `aweme_id`, nếu không có sẽ yêu cầu dán link video vào ô "Video link" của mục 7.
3. Trên trang Results, mở mục **Comments** của bài đăng: số bình luận, số câu hỏi và số chưa trả lời, số bình
   luận nghi ngờ, đếm theo chủ đề, **top câu hỏi chưa trả lời** (nhiều lượt thích nhất trước) và bình luận
   nghi ngờ sản phẩm chưa trả lời.
4. Mỗi dòng có hai nút:
   - **Make a reply video**: mở trang Studio của video (`/studio/{mã dự án}`) với bình luận điền sẵn trong ô
     "Question from a comment" của mục "Answer a comment with a video" (quy trình trả lời bình luận có sẵn,
     xem `docs/video-ads-pipeline.md`). Nội dung bình luận đi qua trạng thái điều hướng của trình duyệt, không
     nằm trong địa chỉ. Không có nút này với video dub (không có dự án Studio). Cần có video đã tạo cảnh thì
     mục trả lời mới hiện.
   - **Use as pinned comment**: chép `Hỏi: <câu hỏi>` và dòng `Đáp: ` để trống. Công cụ **không tự viết câu
     trả lời**: bạn điền câu trả lời mà bạn biết là đúng rồi mới ghim.

### Phân loại bằng từ khóa (không dùng mô hình)

- **Câu hỏi**: có dấu `?` hoặc chứa từ hỏi. Chủ đề (một câu có thể thuộc nhiều chủ đề): giá (`giá`,
  `bao nhiêu`, `bn`), vận chuyển (`ship`, `giao hàng`, `bao lâu`, `cod`), size (`size`, `cỡ`, `kích thước`),
  màu (`màu`), cách dùng (`dùng sao`, `cách dùng`, `dùng được`), mua ở đâu (`link`, `ở đâu`, `mua ở`) và
  có/không (`có ... không`, `ko`). Dấu `?` mà không khớp chủ đề nào vào nhóm "Other questions".
- **Nghi ngờ / chê**: `lừa`, `lừa đảo`, `scam`, `fake`, `giả`, `hàng giả`, `dỏm`, `không tốt`, `thật không`,
  `có thật`, `chất lượng kém`, `thất vọng`, `dị ứng`, `nổi mụn`, `không hiệu quả`... (danh sách ở
  `comments.py`).
- Khớp có dấu và không dấu (nhiều người gõ không dấu), theo ranh giới từ. `giả` chỉ khớp khi có dấu, vì
  `gia` không dấu cũng là `giá`; `gia đình` được loại trừ.
- **Chưa trả lời** = không có phản hồi nào của chủ video trong các phản hồi dưới bình luận (ô "Creator").
- Đây là heuristic: `giá` hay `link` cũng xuất hiện trong câu không hỏi gì, và câu hỏi viết lách khéo có
  thể lọt. Dùng như danh sách để lướt, không phải kết luận.

### Lưu trữ và quyền riêng tư

- `marketing.post_comments`: một bình luận được giữ **một lần mỗi video** (khóa: mã video + nội dung đã chuẩn
  hóa); đọc lại thì cập nhật lượt thích, trạng thái đã trả lời và thời điểm đọc, không nhân đôi.
  `post_id` trỏ tới `published_posts` khi có bài khớp theo mã video hoặc địa chỉ; xóa bài đăng thì
  `post_id` về rỗng, bình luận vẫn còn.
- **Tên người bình luận không được đọc và không được gửi**; chỉ có nội dung, lượt thích, chữ thời gian
  ("2d ago") và có/không phản hồi của bạn.
- API: `POST /api/v1/comments/capture` `{video_url, comments: [{text, likes, author_replied, time_text}]}`;
  `GET /api/v1/comments/posts/{post_id}`.

### Giới hạn

- **Bộ chọn rất dễ vỡ.** `extension/comments.js` dùng các thuộc tính `data-e2e` (`comment-level-1`,
  `comment-level-2`, `comment-like-count`, `comment-time`) và vài lớp CSS dự phòng, đều là phỏng đoán,
  kiểm thử trên `extension/tests/fixtures/video-comments.html` viết tay, **chưa chạy trên TikTok thật**,
  đặc biệt là trang bình luận của Studio. Bước đọc DOM thật không được kiểm thử tự động.
- Chỉ đọc các bình luận đã hiện trên trang (TikTok tải thêm khi cuộn) và chỉ phản hồi đã hiện; "đã trả lời"
  có thể sai nếu phản hồi chưa được mở ra.

## C. Câu hỏi của người xem thành ý tưởng video

Video trả lời bình luận là cách kéo view tự nhiên đã được kiểm chứng. Trong bước **Idea** của Studio, thẻ
**"Viewer questions to answer"** liệt kê tối đa 5 câu hỏi **chưa được trả lời** dưới mọi video của sản phẩm
đó (video, hook, reply, silent; không tính dub và LIVE).

- Các bình luận hỏi cùng một việc được gộp thành một thẻ: so sánh sau khi bỏ dấu, hoa thường, dấu câu, thứ tự
  từ và từ đệm ("shop", "vậy", "nha"...); NFC/NFD không ảnh hưởng. Chữ hiển thị là bình luận nhiều lượt thích nhất
  trong nhóm. Mỗi thẻ có `likes` (tổng lượt thích của nhóm) và `count` (số bình luận hỏi giống nhau); xếp theo
  `likes + count`, giảm dần.
- Nút **Make a video** điền sẵn ô "Anything else?" bằng `Reply to this viewer question as the hook: <câu hỏi>`
  và chọn loại hook "Question". Bạn vẫn bấm tạo video như bình thường; không có lệnh gọi mô hình nào thêm.
- API: `GET /api/v1/products/{product_id}/comment-ideas` trả `[{question, likes, count, seed}]`. Không có bảng
  hay migration mới.
- Vẫn là heuristic từ khóa như mục B: chỉ nhóm các câu gần như giống hệt, không hiểu nghĩa.
