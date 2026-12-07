# Tín hiệu xu hướng và điểm cơ hội

Gom các tín hiệu xu hướng từ những trang **bạn đang mở**, rồi xếp hạng sản phẩm bằng một điểm cơ hội
đơn giản, có công thức công khai, để chọn sản phẩm **trước khi** tốn tiền làm video. Trang: **Trends**
trong dashboard. API: `/api/v1/trends`.

## Nguồn

| Nguồn | Đọc được gì | Ghi chú |
|---|---|---|
| FastMoss (`fastmoss.com`) | Danh sách hoặc trang một sản phẩm: tên, link/mã sản phẩm TikTok, giá, hoa hồng, bán 7/30 ngày, tăng trưởng, số video, số nhà sáng tạo, số livestream | Có Việt Nam; dữ liệu 12 tháng trở lên |
| Kalodata (`kalodata.com`) | Như trên | Có Việt Nam; giữ khoảng 30 ngày. Cột "Sales" không ghi kỳ: kỳ lấy từ bộ lọc trên trang ("Last 7 days" / "Last 30 days") |
| TikTok Creative Center (`ads.tiktok.com/business/creativecenter`) | Hashtag thịnh hành (tên, số bài đăng), bảng từ khóa (từ khóa, độ phổ biến, thay đổi) | Không có API hay nút xuất |
| Creator Search Insights (`www.tiktok.com/inspiration`, `www.tiktok.com/tiktokstudio/inspiration`) | Chủ đề, nhãn độ phổ biến, cờ "Content gap" | Chưa xác nhận có ở Việt Nam và có bản web; địa chỉ trang là phỏng đoán |

**Số liệu của FastMoss và Kalodata là ước tính**, không phải số của TikTok. Điểm chỉ dùng để biết nên
xem sản phẩm nào trước.

## Cách dùng

1. Mở một trang ở trên, đăng nhập nếu cần, chờ danh sách tải xong (cuộn để hiện thêm dòng nếu muốn).
2. Bấm **"Send these trends to the tool"** trong extension (mục 5). Chỉ những dòng đang hiện trên trang
   được đọc, chỉ khi bạn bấm; extension không tự mở trang, không tự cuộn, không chạy nền.
3. Mở trang **Trends**: sản phẩm được xếp theo điểm, mỗi phần của điểm có số điểm và lý do. Sản phẩm
   đã thu thập trong công cụ (khớp theo mã sản phẩm TikTok Shop trong link của dòng) có nhãn
   **Collected**. Dòng có nhãn này có nút **Make a video**: chọn sản phẩm rồi mở xưởng video như nút bắt đầu
   ở trang Products. Dòng chưa khớp sản phẩm đã thu thập thì nút bị tắt, kèm lý do.
4. Ở bảng từ khóa, chọn một video (dự án có kịch bản) rồi bấm **"Use this keyword"**: từ khóa đó thành
   `search_keyword` của kịch bản qua API cập nhật kịch bản có sẵn (`PUT /api/v1/products/{id}/brief`),
   giữ nguyên trạng thái duyệt; phần khác của kịch bản không đổi. Dấu `#` của hashtag được bỏ.

Tự động cào các trang này có rủi ro vi phạm điều khoản sử dụng; đọc trang bạn đang mở, khi bạn bấm, rủi
ro thấp. Công cụ không làm gì hơn thế.

## Lưu trữ

Bảng `marketing.trend_signals` (migration `c4f7a2e9b1d6`): mỗi dòng có nguồn, thời điểm đọc, link
trang, tên, link và mã sản phẩm TikTok nếu có, các con số đã đọc được, và **nguyên văn mọi cột** như
trang hiển thị (`raw`). Giá trị không đọc được (ví dụ `--`) để trống. Mỗi lần bấm thêm dòng mới, không
ghi đè; trang Trends dùng dòng mới nhất của mỗi sản phẩm trong mỗi nguồn, và mỗi con số lấy từ lần đọc
mới nhất có số đó. Việc khớp với sản phẩm đã thu thập làm lúc xem, nên sản phẩm thu thập sau vẫn khớp.

Trọng số nằm trong một dòng của bảng `marketing.trend_settings`.

## Công thức điểm cơ hội

```
điểm = 100 × Σ(trọng số × phần) ÷ Σ(trọng số)        mỗi phần từ 0 đến 1
```

| Phần | Cách tính | Trọng số mặc định |
|---|---|---|
| Room (dư địa) | Bán mỗi tuần ÷ (số nhà sáng tạo + 1). Thiếu số nhà sáng tạo thì dùng số video; thiếu bán 7 ngày thì dùng bán 30 ngày × 7 ÷ 30. Thang log: 500 đơn/tuần/nhà sáng tạo trở lên = 1. Tức là nhu cầu lớn mà ít người đang bán | 40 |
| Growth (tăng trưởng) | Tỷ lệ tăng trưởng công cụ hiển thị, hoặc nhịp bán 7 ngày so với nhịp 30 ngày. −50% = 0, +100% = 1 | 20 |
| Commission (hoa hồng) | Tỷ lệ hoa hồng ÷ 20%, tối đa 1 | 20 |
| Price band (khoảng giá) | 1 nếu giá nằm trong khoảng giá của bạn (mặc định 100.000–500.000 đ), ngược lại 0. Giá dạng khoảng lấy số đầu | 10 |
| Free sample (mẫu thử) | 1 nếu trang Samples có mẫu thử của sản phẩm (đã xin, đã nhận hoặc đã đăng) hoặc công cụ ghi có mẫu miễn phí | 10 |

Phần thiếu số liệu tính 0 điểm và ghi "unknown", để sản phẩm ít dữ liệu không được điểm cao nhờ may
mắn. Trọng số (0–100 mỗi phần) và khoảng giá sửa trong mục "How the score is worked out" trên trang
Trends. Hãy để công cụ hiển thị giá bằng đồng; giá đô-la sẽ bị so như số đồng.

## Giới hạn

- **Bộ chọn và nhãn cột rất dễ vỡ.** Các parser trong `extension/trends.js` (mỗi trang một hàm) được
  viết và kiểm thử trên các trang HTML viết tay (`extension/tests/fixtures/`), **chưa chạy trên trang
  thật**. Chúng đọc bảng (`<table>` hoặc lưới `role="row"`) và khớp tên cột tiếng Anh/tiếng Việt một cách
  lỏng; khi trang đổi giao diện hoặc tên cột, cần sửa `trends.js`. Bước đọc DOM của trang thật không
  được kiểm thử tự động.
- Creator Search Insights: chủ đề được nhận ra theo thứ tự tên → nhãn độ phổ biến (`Low`/`Medium`/
  `High`/`Very high`, `Thấp`/`Trung bình`/`Cao`/`Rất cao`) → cờ `Content gap`; trang thật có thể khác.
- Không lưu lịch sử thay đổi của điểm; điểm tính lại mỗi lần mở trang từ dữ liệu đã lưu.
