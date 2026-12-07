# Học từ kết quả và thử nghiệm

Hai việc cùng một mục tiêu: biết điều gì làm tăng lượt xem **trên chính tài khoản của bạn**, mà không
tự lừa mình. Dựa trên sổ kết quả (`docs/results-ledger.md`). Không dùng AI cho phần tính toán.

## 1. Học từ kết quả (đề xuất luật)

Nút **Learn from results** ở panel "What wins on your account" của trang **Results** (API:
`POST /api/v1/results/learn`).

Code tìm các giá trị của **kiểu video, kiểu hook, nhạc, độ dài** mà các bài có tỷ số (so với mức thường
của chính tài khoản đó, hoặc của nền tảng khi bài chưa gắn tài khoản; mức thường là trung vị lượt xem
của các bài cùng tài khoản đã đo từ 24 giờ sau khi đăng, `baselines` trong `results.py`) cao hơn hoặc thấp hơn rõ rệt so với **các bài còn lại**. Một giá trị chỉ được coi là quy
luật khi đủ cả bốn điều kiện (`domains/marketing/products/learning.py`):

| Điều kiện | Ngưỡng |
|---|---|
| Số bài của giá trị có tỷ số | từ 5 bài (`MIN_POSTS`) |
| Số sản phẩm khác nhau trong nhóm | từ 2 (`MIN_PRODUCTS`), để một sản phẩm không quyết định cả nhóm |
| Số bài còn lại để so | từ 5 bài |
| Trung vị tỷ số của nhóm so với trung vị các bài còn lại | gấp từ 1,3 lần trở lên hoặc bằng 1/1,3 trở xuống (`CLEAR_MARGIN`) |

Mỗi quy luật thành **một luật ở trạng thái "proposed"** trong trí nhớ AI (loại `hypothesis`, cùng đường
đi với các góp ý khác). Trang **AI memory** hiển thị luật cùng **bằng chứng** (số bài, số sản phẩm, trung
vị của nhóm và của các bài còn lại) và **lưu ý**: đây là quy luật trong các bài đã đăng, không có đối
chứng, không chứng minh giá trị đó là nguyên nhân (sản phẩm, ngày đăng, clip đều khác nhau); hãy xác nhận
bằng một thử nghiệm bên dưới.

- Không bao giờ tự duyệt: bạn bấm Approve hoặc Reject. Chỉ luật đã duyệt mới vào prompt của bước viết kịch
  bản (cùng chỗ với các luật khác).
- Chạy lại không tạo luật trùng: mã của luật cố định theo thuộc tính, giá trị và chiều (cao hơn / thấp
  hơn). Luật đang chờ thì được cập nhật bằng số liệu mới; luật đã duyệt, đã từ chối hoặc đã tắt thì giữ
  nguyên, không mở lại. Luật chờ mà quy luật không còn đúng thì vẫn nằm đó cho bạn từ chối.
- Chưa xét góc bán hàng, từ khóa và hook (chữ tự do, mỗi sản phẩm một khác).

## 2. Thử nghiệm (experiments)

Trang **Experiments** (API `/api/v1/experiments`). Một thử nghiệm là kế hoạch so **2 đến 4 phiên bản của
MỘT thuộc tính** cho một sản phẩm; mọi thứ khác giữ nguyên.

| Thuộc tính | Các phiên bản | Đầu ra dự kiến |
|---|---|---|
| Kiểu hook (`hook_type`) | shock, story, bold_claim, question, pain_point | các biến thể hook của cùng video (`hook_N`) |
| Kiểu video (`video_format`) | review, hands_on, tutorial, unboxing, before_after | mỗi kiểu một video, còn phải làm |
| Ảnh bìa (`cover`) | tự đặt tên (ví dụ cover A) | các ảnh bìa của cùng video |
| Nhạc (`music`) | `music` và `no_music` | video và bản im lặng (`silent`) hoặc bản không nhạc |
| Từ khóa tìm kiếm (`search_keyword`) | tự đặt tên | bài cùng loại, khác từ khóa trong caption |

Mỗi thử nghiệm có: giả thuyết (điền sẵn từ mẫu, ví dụ giả thuyết "shock hơn story" lấy từ dữ liệu mô tả
của Virlo ở Mỹ/Anh, chỉ là điểm xuất phát để thử trên tài khoản của bạn), sản phẩm, nền tảng, ngày bắt đầu
tùy chọn, và mỗi phiên bản có "đầu ra" (để trống nghĩa là còn phải làm).

### Lịch đăng và lịch đo

- Mỗi phiên bản đăng **vào một ngày khác nhau**, cách nhau 2 ngày (`SPACING_DAYS`), nên 4 phiên bản vẫn
  trong nhịp 2 đến 5 bài mỗi tuần. Trang hiển thị ngày dự kiến nếu có ngày bắt đầu. Ngày đăng khác nhau
  cũng là một nhiễu: lần sau hãy đảo thứ tự các phiên bản.
- **Không đăng cùng một video hai lần** trong một thử nghiệm (nền tảng coi là nội dung trùng lặp). Ngoại
  lệ duy nhất là thử ảnh bìa, vốn đăng lại video với ảnh bìa khác; cân nhắc rủi ro này.
- Đo mỗi bài sau **24 giờ, 72 giờ và 7 ngày**. Mỗi bài hiện ba mốc: xong, chưa tới hạn hoặc quá hạn. Một
  lần đo tính cho mốc gần nhất nó đã qua (24 giờ đến trước 72 giờ, 72 giờ đến trước 7 ngày, từ 7 ngày).

### Gắn bài vào phiên bản

Gắn theo mã bài trong sổ kết quả. Chỉ gắn được bài không làm đổi gì ngoài thuộc tính đang thử: cùng nền
tảng, cùng sản phẩm, và nếu bài đã ghi kiểu hook / kiểu video / nhạc / từ khóa thì phải khớp phiên bản.
Một bài thuộc nhiều nhất một phiên bản; xóa bài khỏi sổ thì tự gỡ khỏi thử nghiệm.

### Kết luận (`judge` trong `domains/marketing/products/experiments.py`)

So **trung vị tỷ số** (lượt xem ở lần đo đầu tiên từ 24 giờ sau khi đăng, chia cho mức thường của tài khoản) của các bài
đã đo của từng phiên bản. Khi mức thường được tính từ dưới 5 bài (`FEW_POSTS`), API trả `thin_baseline: true`
và giao diện hiện một ghi chú mờ: tỷ số chỉ là gợi ý.

1. **Too few data**: có phiên bản dưới 2 bài đã đo (`MIN_MEASURED`), tức bài chưa có số liệu từ 24 giờ
   sau khi đăng không được tính. Kết luận nêu rõ phiên bản nào còn thiếu.
2. **Winner**: mọi phiên bản đều đủ bài, và trung vị của phiên bản dẫn đầu **từ 1,3 lần** trở lên so với
   phiên bản đứng thứ hai (`WIN_MARGIN`). Hệ số 1,3 là mức tối thiểu chúng tôi có thể biện minh: với vài
   bài mỗi phiên bản, chênh lệch nhỏ hơn thế dễ chỉ là nhiễu của ngày đăng và của thuật toán.
3. **No clear winner**: còn lại, kể cả hòa. Thêm bài vào mỗi phiên bản hoặc coi chúng ngang nhau.

Ngay cả khi có winner, đó chỉ là một gợi ý từ vài bài, không phải bằng chứng; hãy lặp lại trước khi dựa
vào. Mức thường dựa trên dưới 5 bài thì chính nó cũng chưa đáng tin (xem sổ kết quả).

## Dữ liệu

Bảng `marketing.experiments`, `marketing.experiment_variants`, `marketing.experiment_posts` (migration
`d8a3f1c5b7e2`). Xóa thử nghiệm xóa phiên bản và liên kết, không xóa bài trong sổ.
