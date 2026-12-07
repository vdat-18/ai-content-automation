# "Sẵn sàng đăng chưa?" (pre-flight) trước khi đăng

Ngay dưới các nút tải và ghi chú kiểm tra trùng lặp, thẻ **Ready to post?** liệt kê các việc nên
đúng trước khi bấm đăng, mỗi việc là **đạt**, **cảnh báo** hoặc **lỗi**, kèm lý do ngắn và chỗ để sửa.
Kết quả chung là một trong ba:

| Kết quả | Khi nào |
|---|---|
| **Ready** | Mọi mục đều đạt |
| **Ready with warnings** | Có cảnh báo, không có lỗi |
| **Fix first** | Có ít nhất một lỗi |

Đây chỉ là **cảnh báo**, nút tải không bao giờ bị khoá. Không gọi mô hình AI, không giải mã lại video:
mọi mục đọc từ dữ liệu đã lưu (kịch bản, gói đăng bài, `video.json`, dấu vân tay của bộ kiểm tra trùng lặp).

## Các mục kiểm tra

Lỗi là thứ TikTok hoặc luật yêu cầu mà đang thiếu; cảnh báo là tín hiệu yếu hơn cho lượt xem.

| Mục | Đạt khi | Mức nếu không đạt |
|---|---|---|
| Search phrase set | Gói đăng bài có cụm từ khoá người mua gõ tìm | Lỗi |
| Search phrase ở cảnh 1, câu đầu mỗi caption, chữ bìa, bình luận ghim | Cụm từ xuất hiện đúng chỗ (dùng lại `search_problems`); chữ bìa không quá 6 từ | Cảnh báo |
| Hook said in about 3 seconds | Câu lời đọc đầu nói trong khoảng 4 giây trở xuống. Dùng thời gian đã đo khi đọc giọng; chưa có thì ước tính theo số từ (3,5 từ/giây, như `dubbing.WORDS_PER_SECOND`) | Cảnh báo |
| Text on screen in shot 1 | Cảnh 1 có chữ trên màn hình | Cảnh báo |
| Shot 1 shows a result, not a promise | Cảnh 1 không mở bằng lời hứa hiệu quả ("trắng da sau", "hết mụn", "đảm bảo", "chữa", "khỏi"...) hay từ cấm trong `config/flagged_words.json` ("100%", "cam kết"...) | Cảnh báo |
| 3-5 hashtags with #quangcao | 3 đến 5 hashtag và có `#quangcao` | Thiếu `#quangcao`: lỗi; sai số lượng: cảnh báo |
| No banned words | Không còn từ cấm (`config/flagged_words.json`) trong kịch bản, caption, chữ bìa, bình luận ghim, câu hook | Lỗi |
| Cover chosen | Đã chọn một bìa trong "Cover picker", hoặc video có ảnh bìa `cover.jpg` | Đã tạo các bìa nhưng chưa chọn: cảnh báo; không có ảnh bìa: lỗi |
| AI mark in the file | Tệp có dấu AI (`disclosure.py`) và nhãn "Quảng cáo" trên hình | Không có dấu: lỗi; video cũ chưa lưu dấu hoặc thiếu nhãn: cảnh báo |
| Music licence known | Không có nhạc, hoặc nhạc có giấy phép rõ | Giấy phép `unknown`: cảnh báo (đăng bản không nhạc) |
| Not a duplicate | Kiểm tra trùng lặp ra "khác biệt" | "Trùng": lỗi; "gần giống" hoặc chưa so: cảnh báo |
| Series playlist set | Video thuộc loạt đánh số thì tên danh sách phát đã có trên bài | Cảnh báo |

Mục nào không hợp với loại sản phẩm thì bỏ qua:

- **Bản hook**: như video chính, câu hook thay cho lời đọc đầu của cảnh 1.
- **Bản im lặng**: không kiểm tra thời lượng hook (không có giọng); chữ đầu là chữ của cảnh đầu trong bản này.
- **Video trả lời bình luận**: chỉ kiểm tra từ cấm trong câu trả lời, bìa, dấu AI, nhạc, trùng lặp (video trả lời không có gói đăng bài riêng).
- **Bài ảnh**: không kiểm tra giọng, nhạc, bìa, dấu trong tệp.

Mục "Not a duplicate" chỉ đọc dấu vân tay đã lưu. Thẻ chờ ghi chú kiểm tra trùng lặp chạy xong
(lần đầu mở trang) rồi mới tải; nếu chưa có dấu vân tay thì ghi "Not compared yet" (cảnh báo).

## Video lồng tiếng

Trang Dub có thẻ nhỏ cùng kiểu, với các mục: đã xác nhận quyền dùng lại (khi tải lên), dòng ghi nguồn
trong mọi caption, đã thêm đoạn của riêng bạn (thiếu là lỗi), hashtag có `#quangcao`, không có từ cấm
trong các dòng tiếng Việt và caption, có bản chép lời, các dòng không bị đọc quá nhanh, dấu AI, ảnh bìa
và kiểm tra trùng lặp.

## Xem ở đâu

- Dashboard: thẻ **Ready to post?** dưới nút tải của video chính (mục sửa trong script có đường dẫn thẳng
  về bước "Idea") và trang Dub.
- Gói tải về: `checklist.txt` trong zip bài ảnh và zip video lồng tiếng có thêm dòng "Kiểm tra trước khi đăng"
  (kết quả chung và các mục cần xem), cạnh dòng kiểm tra trùng lặp.
- API: `GET /api/v1/products/{project_id}/preflight?output=video|hook_<n>|reply_<n>|photos|silent` và
  `GET /api/v1/dubs/{dub_id}/preflight`. Kết quả: `verdict`, `counts` (`pass`, `warn`, `fail`) và `checks`,
  mỗi mục có `id`, `label`, `status`, `reason`, `fix_step` (`idea`, `images` hoặc rỗng) và `fix_where`.
  Trả 404 khi sản phẩm đó chưa làm.

## Giới hạn

- Danh sách lời hứa hiệu quả (`EFFECT_CLAIMS` trong `domains/marketing/products/preflight.py`) ngắn và chỉ
  khớp nguyên từ; chỉ cảnh báo, không thay cho việc tự đọc lại. Từ cấm vẫn lấy từ `config/flagged_words.json`.
- Ngưỡng 4 giây và 3-5 hashtag là ước lượng từ khuyến nghị của TikTok Shop Academy và Facebook, chưa đo trên dữ liệu thật.
- Bảng Today hiện huy hiệu "Fix first" trên các mục "Ready to post" (tối đa 8), xem `docs/today-board.md`;
  kế hoạch trong lịch, video lồng tiếng và clip LIVE chưa có huy hiệu.
- Thẻ không kiểm tra các cài đặt chỉ bật được trong ứng dụng TikTok (nhãn "Nội dung do AI tạo", nội dung thương hiệu);
  chúng nằm trong checklist đăng bài.
