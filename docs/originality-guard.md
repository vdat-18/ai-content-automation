# Kiểm tra trùng lặp trước khi tải (originality guard)

Trước khi bạn tải một video hay bài ảnh, ứng dụng so nó với mọi video và bài ảnh bạn đã làm, rồi nói
bằng tiếng Việt nó **khác biệt**, **gần giống** hay **trùng** với cái nào, vì sao, và cách sửa rẻ
nhất. Đây chỉ là **cảnh báo**: nút tải không bao giờ bị khoá vì nó. Quy định riêng vẫn giữ nguyên
(video lồng tiếng vẫn phải có đoạn của riêng bạn mới tải được).

## Vì sao cần

- Quy tắc cộng đồng TikTok (hiệu lực từ tháng 9/2026) không đưa lên For You nội dung "không nguyên bản
  hoặc dùng lại mà không thêm gì mới".
- TikTok Shop tính là đăng lại cả khi video chỉ "sửa nhỏ", kể cả khi bạn đăng lại video cũ của chính
  mình.
- Meta (từ 7/2025) giảm phân phối của **cả tài khoản** khi dùng lại nội dung nhiều lần; quy định
  Douyin 2025 nêu rõ các loạt video gần giống nhau làm theo khuôn và các mạng lưới tài khoản.

Ứng dụng này làm ra các bản gần giống rất rẻ: bản hook, video trả lời bình luận, bản im lặng và bài ảnh đều dùng
lại clip hoặc ảnh cảnh của video chính. Vì vậy cần một bước kiểm tra.

## Kiểm tra những gì

Mỗi sản phẩm làm xong (video chính, bản hook, video trả lời, bản im lặng, bài ảnh, video lồng tiếng, clip cắt từ LIVE của bạn) được lấy
"dấu vân tay" gồm:

| Tín hiệu | Cách đo |
|---|---|
| Cảnh dùng lại | Mã của clip (`clips/<dự án>/shot_<n>.mp4#<lần làm>`), ảnh cảnh (`keyframes/...#<lần làm>`) hoặc, với video lồng tiếng, mã sha256 của video nguồn và đoạn của riêng bạn. Tỉ lệ cảnh của sản phẩm này có trong sản phẩm kia |
| Hình | Mã băm chênh lệch (dHash 64 bit) của **một khung hình mỗi giây** (bài ảnh: mỗi ảnh). Hai khung khác nhau không quá 10/64 bit coi là cùng hình; khung một màu bị bỏ qua. Bắt được cả clip dùng lại ở loại sản phẩm khác |
| Lời đọc | Lời đọc (bài ảnh: chữ trên ảnh) viết thường, bỏ dấu câu, giữ dấu tiếng Việt, so theo thứ tự từ |
| Câu mở đầu | Chữ mở đầu trên màn hình có giống hệt không |

Điểm = 60% hình (lấy cao hơn giữa "cảnh dùng lại" và "hình") + 30% lời đọc + 10% câu mở đầu.

- Dưới 50%: **Khác biệt**.
- Từ 50%: **Gần giống video X (n%)**.
- Từ 90%: **Trùng với video X (n%)**.

Ví dụ: bản hook dùng đủ clip của video chính, chỉ đổi câu đầu, nên thường ra "gần giống" khoảng 80%.
Nếu đổi cả cảnh mở đầu, giọng đọc và chữ thì thường xuống dưới 50%.

Dấu vân tay được lưu trong bảng `marketing.output_fingerprints` và chỉ lấy lại khi tệp video hoặc ảnh
thay đổi (so bằng sha256), nên lần so sau chỉ đọc mã băm, không giải mã lại video cũ. Dấu vân tay của
video đã xoá hoặc đã làm lại vẫn được giữ, vì có thể bạn đã đăng nó.

## Cách sửa, rẻ nhất trước

1. Viết câu mở đầu và lời đọc mới (chỉ tốn một lần đọc giọng, không tốn clip). Bài ảnh: viết chữ mới,
   nhất là ảnh đầu.
2. Thay cảnh mở đầu bằng một clip mới (một lần gọi video, giá theo lượt). Bài ảnh: đổi ảnh đầu.
3. Tự quay một đoạn của riêng bạn (mặt, giọng hoặc sản phẩm thật) và đặt ở đầu.
4. Nếu vẫn giữ cả hai: đừng đăng cả hai trên cùng một tài khoản trong thời gian ngắn (cùng ngày, cùng
   tuần).

**Bản hook** sinh ra để dùng chung clip. Đừng đăng tất cả các bản trên cùng một tài khoản trong thời
gian ngắn; nếu muốn đăng cùng tài khoản thì mỗi bản phải khác cả cảnh mở đầu, giọng đọc và chữ trên
màn hình.

## Xem ở đâu

- Dashboard: ngay dưới các nút tải của video chính, từng bản hook, từng video trả lời, bài ảnh và gói
  video lồng tiếng.
- Gói tải về: `checklist.txt` trong zip bài ảnh và zip video lồng tiếng có thêm dòng
  "Kiểm tra trùng lặp" và cách sửa rẻ nhất.
- API: `GET /api/v1/products/{project_id}/originality?output=video|hook_<n>|reply_<n>|photos` và
  `GET /api/v1/dubs/{dub_id}/originality`, `GET /api/v1/lives/{live_id}/clips/{n}/originality`. Kết quả có `level` (`different`, `near`, `duplicate`),
  `verdict`, `percent`, `match`, `reasons`, `fixes` (rẻ nhất trước), `hook_note`, `compared`.

## Giới hạn

- Chỉ so với những gì ứng dụng này đã làm. Không so với video trên TikTok hay của người khác.
- Một sản phẩm được lấy dấu vân tay khi bạn mở trang có nút tải của nó (mọi sản phẩm cùng một mặt hàng
  được lấy cùng lúc). Video làm trước tính năng này, chưa mở lại lần nào, thì chưa có trong phép so.
- Ngưỡng 50%/90% và các trọng số là ước lượng ban đầu, chưa đo trên dữ liệu thật của TikTok. Chúng
  nằm trong `domains/marketing/products/originality.py` (`NEAR`, `SAME`, `FRAME_MATCH_BITS`).
- Cần ffmpeg để đọc khung hình. Nếu không đọc được, trang báo "could not run" và gói zip vẫn tải được,
  chỉ thiếu dòng kiểm tra.
