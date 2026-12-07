# Sổ kết quả đăng

Ghi lại mỗi video (hoặc bài ảnh) đã đăng ở đâu, các con số của nó theo thời gian, và rút ra điều gì
thắng trên **chính tài khoản của bạn**. Trang: **Results** trong dashboard. API: `/api/v1/results`.

## Vì sao

- API đăng bài và số liệu của TikTok gần như đóng với một công cụ nội bộ (Display API chỉ có vài con số
  cơ bản, Business API cần tài khoản Business). TikTok Studio thì có đủ: tỷ lệ xem hết, nguồn lượt xem
  (Dành cho bạn, tìm kiếm, trang cá nhân) và xuất CSV trên máy tính (tối đa 60 ngày).
- Người làm nghề so một bài với **mức thường của chính tài khoản** (lượt xem sau 24 giờ so với trung vị
  của các bài khác), xem lại sau khoảng 1, 3 và 7 ngày, và học xem kiểu nào thắng. Các "điểm viral" không
  đáng tin; một bảng những gì thật sự thắng trên tài khoản của bạn có ích hơn.
- Không có gì được lấy tự động và không đọc số liệu của người khác: bạn nhập tay, tải file CSV của
  mình, hoặc bấm nút trong extension trên trang số liệu bài của chính bạn.

## Một bài đăng gồm

| Trường | Ý nghĩa |
|---|---|
| Thứ được đăng | Video sản phẩm, biến thể hook (`hook_N`), bài ảnh, video trả lời bình luận (`reply_N`), bản im lặng (`silent`) của một dự án trong studio (`product_briefs`), một video lồng tiếng (`dub_projects`), hoặc một clip cắt từ LIVE (`live_projects`, `variant_id` bắt buộc là `clip_N`; xem `docs/live-clips.md`) |
| Nền tảng | `tiktok`, `facebook`, `instagram`, `youtube` |
| Tài khoản | Tùy chọn: tài khoản (ví dụ `@shop_a`) đã đăng bài; phải cùng nền tảng với bài. Bỏ trống: bài chưa gán tài khoản (xem phần Tài khoản) |
| Link bài, thời điểm đăng | Link là duy nhất; với TikTok, mã video trong link được giữ để khớp CSV và extension |
| Hook | Câu mở đầu. Bỏ trống với biến thể hook: lấy từ hook đã lưu trong studio |
| Góc bán hàng | Bỏ trống: lấy `selling_angle` từ kịch bản của dự án |
| Kiểu video, kiểu hook | Bỏ trống: lấy `format` và `hook_type` từ kịch bản của dự án (xem `docs/video-ads-pipeline.md`) |
| Nhạc | Có nhạc, không nhạc, hoặc không ghi |
| Từ khóa tìm kiếm | Tùy chọn, chữ tự do |
| Độ dài | Giây, tùy chọn |

Mỗi lần đo là một **ảnh chụp số liệu** có thời điểm đo: lượt xem, thích, bình luận, chia sẻ, lưu, thời
gian xem trung bình (giây), tỷ lệ xem hết (%), tỷ lệ từ tìm kiếm (%), tỷ lệ từ Dành cho bạn (%), người
theo dõi mới, đơn hàng, GMV. Tất cả đều không bắt buộc. Không ghi dữ liệu cá nhân vào các ô chữ.

## Ba cách nhập số

1. **Biểu mẫu** trên trang Results ("Add numbers" ở mỗi bài), có ô thời điểm đo.
2. **CSV của TikTok Studio**: tải file hoặc dán nội dung. Chưa biết chính xác tên cột của file xuất, nên
   tên cột được so lỏng (tiếng Anh hoặc tiếng Việt, bỏ dấu, bỏ phần trong ngoặc), ví dụ `Video views` /
   `Lượt xem`, `Watched full video (%)` / `Đã xem hết video`, `Search` / `Tìm kiếm`, `For You` / `Dành cho
   bạn`, `Doanh thu (₫)`. Cột không biết thì bỏ qua, và kết quả cho biết cột nào đã khớp, cột nào bị bỏ.
   Số viết kiểu `12,345`, `12.345`, `1,2K`, `2,5 Tr`, `18.2%`, `0:08`, `8.4s`, `1m 5s`, `450.000₫` đều đọc
   được. Mỗi dòng phải có link hoặc mã video để khớp với một bài **đã có trong sổ**; dòng không khớp được
   liệt kê, không tự tạo bài mới. Số được lưu với thời điểm đo là lúc nhập. Danh sách tên cột nằm trong
   `domains/marketing/products/result_metrics.py`; khi biết tên cột thật thì bổ sung vào đó.
3. **Extension**: mở trang số liệu một bài của chính bạn trong TikTok Studio, chờ số hiện ra, bấm
   "Send these numbers to the ledger". Extension đọc các cặp nhãn và số đang hiển thị (chỉ khi bạn bấm)
   và gửi đến `POST /api/v1/results/capture`; bài được tìm theo mã video trong địa chỉ trang. Phần đọc
   trang được viết theo một trang HTML tự soạn, chưa chạy trên trang thật, nên có thể phải sửa
   `extension/studio.js` khi TikTok Studio đổi giao diện.

## Phân tích (code thường, không dùng AI)

- **Mức thường (baseline)** của một tài khoản = trung vị lượt xem các bài của tài khoản đó (bài chưa gán
  tài khoản thì tính theo nền tảng), mỗi bài lấy ở **lần đo đầu tiên từ 24 giờ sau khi đăng** trở đi. Lấy lần đo gần mốc một ngày để các bài được
  so ở cùng độ tuổi, nên hãy đo mỗi bài vào khoảng 1 ngày sau khi đăng.
- **Tỷ số** của một bài = lượt xem đó chia cho mức thường. Trên 1 là tốt hơn thường lệ. Mức thường dựa
  trên ít hơn 5 bài được đánh dấu là chưa đáng tin.
- **Điều gì thắng**: nhóm các bài theo từng thuộc tính (dạng bài, kiểu video, kiểu hook, hook, góc bán
  hàng, nhạc, từ khóa, độ dài, nền tảng, tài khoản), mỗi giá trị có số bài và trung vị tỷ số, xếp từ cao xuống. Nhóm có dưới 5 bài được gắn
  "few": chưa đủ để kết luận.
- **Cần làm mới**: một bài **từ 3 ngày tuổi** có tỷ số dưới 0,5, hoặc có lượt xem mỗi ngày giảm liên tục
  ba lần đo liền (lượt xem mỗi ngày tính giữa hai lần đo, bắt đầu từ 0 lúc đăng). Lượt xem giảm dần là
  chuyện thường của mọi bài, nên coi cảnh báo này là lời nhắc, không phải kết luận. Gợi ý rẻ nhất:
  - tỷ lệ xem hết dưới 30% với video sản phẩm hoặc biến thể hook: làm **biến thể hook mới** từ cùng các
    clip (không tốn tiền quay clip mới);
  - lượt xem đang giảm mà có bình luận: làm **video trả lời bình luận nổi bật nhất**;
  - còn lại: **ảnh bìa mới và từ khóa tìm kiếm trong caption** (miễn phí); nếu nền tảng không cho sửa
    bài thì dùng cho bài sau của sản phẩm.
  
  Không bao giờ gợi ý đăng lại đúng video cũ: nền tảng coi đó là nội dung trùng lặp.

- **Học từ kết quả**: nút **Learn from results** (panel "What wins", `POST /api/v1/results/learn`) đề xuất
  luật vào trang **AI memory** theo cách ở `docs/experiments.md`. Chỉ là đề xuất, chờ bạn duyệt.

Các ngưỡng (`BASELINE_AGE`, `FEW_POSTS`, `LOW_RATIO`, `REVIEW_AGE`, `FALLING_STEPS`,
`EARLY_EXIT_COMPLETION`) nằm trong `domains/marketing/products/results.py`.

## Tài khoản

Một tài khoản là một hồ sơ bạn đăng từ đó: nhãn (ví dụ `@shop_a`), nền tảng và ghi chú tùy chọn về nội dung
của nó. Quản lý trong thẻ **Accounts** của trang Results; API `/api/v1/results/accounts` (GET, POST, PATCH,
DELETE). Cặp (nền tảng, nhãn) là duy nhất; nền tảng của tài khoản không đổi được.

- Vì sao: các tài khoản có độ lớn khác nhau, nên mức thường phải tính riêng từng tài khoản, và 2-5 bài mỗi
  tuần là **trên mỗi tài khoản** (nghiên cứu Buffer). Trộn hai tài khoản làm tỷ số của tài khoản nhỏ bị
  tài khoản lớn kéo lệch.
- Bài đã đăng và bài trong lịch có cột `account_id` (rỗng được). Dữ liệu cũ giữ nguyên với `account_id`
  rỗng, nghĩa là "chưa gán": nhóm theo nền tảng như trước. Tạo bài không có tài khoản vẫn chạy bình thường.
- Mức thường, tỷ số, cờ "cần làm mới" và bảng "điều gì thắng" nhóm theo tài khoản khi bài có tài khoản,
  theo nền tảng khi chưa gán. Khóa trong `baselines` là id tài khoản, hoặc tên nền tảng cho bài chưa gán
  (mỗi mục có `label`). Gán tài khoản cho bài cũ thì mức thường của nhóm "nền tảng" và của tài khoản tách ra
  và tính lại. Tỷ số đã chia cho mức thường của từng tài khoản nên so sánh được giữa các tài khoản, vì
  vậy bảng "điều gì thắng" gộp mọi bài.
- Trang Results có bộ lọc theo tài khoản (`GET /api/v1/results?account=<id>` hoặc `unassigned`).
- Xóa một tài khoản **không** xóa bài: bài và kế hoạch của nó thành "chưa gán".
- Cảnh báo đăng cùng một thứ trên hai tài khoản nằm ở lịch đăng (`docs/today-board.md`).

## Dữ liệu

Bảng `marketing.published_posts` và `marketing.post_metrics` (migration `b3e8d1f6a9c4`). Xóa một bài thì
xóa luôn các lần đo của nó. Bảng `marketing.accounts` và cột `account_id` (khóa ngoại, xóa tài khoản
thì đặt rỗng) của hai bảng bài đăng nằm trong migration `b5c8e1a3d7f9`.

## Chi phí và lợi nhuận

Thẻ **Cost and return** của trang Results (`GET /api/v1/results/costs`) và các cột chi phí của mỗi bài
(`cost` trong `GET /api/v1/results`) ghép **cái đã tốn** (sổ chi phí AI, `docs/video-ads-pipeline.md`)
với **cái đã thu về** (số đo của bài). Code thường, không gọi mô hình, không đổi cách yêu cầu clip.

- **Chi phí của một thứ được đăng** = số tiền ghi trong sổ chi phí cho `run_id` của nó: mã dự án (video,
  biến thể hook, trả lời, bản im lặng, bài ảnh đều tính vào dự án chứa chúng) hoặc mã bản lồng tiếng.
  Sổ chỉ ghi theo dự án, không tách từng đầu ra, nên **tiền của một dự án được chia đều cho các bài đã
  đăng từ nó** (ví dụ video chính và bản im lặng, hoặc cùng một video đăng trên hai tài khoản). Tổng
  "Spent" tính mỗi dự án một lần.
- **Chỉ tính yêu cầu thành công có giá** trong `config/model_prices.json` (clip 999 đ, đọc giọng 20 đ).
  Ảnh và văn bản AI chưa có giá, nên chi phí trên trang là mức **tối thiểu** ("at least"). Dự án chưa
  có dòng nào trong sổ (làm trước khi có sổ, hoặc clip cắt từ LIVE, vì LIVE chưa ghi chi phí) hay chỉ có
  yêu cầu chưa có giá là **chi phí chưa biết**: hiện "Cost unknown", **không bị tính thành 0 đ** và bị
  loại khỏi mọi tổng và trung vị.
- **Số đo** = lần đo mới nhất từ 24 giờ sau khi đăng trở đi; chưa có thì lần đo mới nhất, ghi rõ "đo
  chưa đủ 24 giờ". Từ đó có: **chi phí mỗi 1.000 lượt xem**, **chi phí mỗi đơn** (khi có đơn),
  **GMV trừ chi phí** (khi có GMV). GMV là doanh thu bán hàng chứ không phải hoa hồng của bạn, nên "GMV
  trừ chi phí" chỉ là con số tham khảo.
- Bảng "What wins" có thêm cột **Median cost per 1,000 views** (trung vị của các bài có chi phí biết
  được trong nhóm; trống nếu không bài nào có), nhóm theo tài khoản cũng vậy.
- Thẻ **Cost and return**: tổng đã chi cho thứ đã đăng, lượt xem, chi phí mỗi 1.000 lượt xem, **thứ đã
  làm xong nhưng chưa đăng** (số đầu ra và tiền đã chi cho các dự án chưa đăng gì, theo cùng logic "sẵn
  sàng đăng" của bảng Today), và bài rẻ nhất / đắt nhất theo 1.000 lượt xem.
- **Lưu ý trung thực**: mẫu nhỏ (vài bài thì trung vị không nói lên gì), lượt xem không phải doanh số, và
  chi phí **không gồm thời gian của bạn** cũng như các cuộc gọi chưa có giá.

## Xuất CSV

Nút **Download CSV** trên trang Results (`GET /api/v1/results/export.csv`, nhận `?account=` như trang)
tải mọi bài: thời điểm đăng, nền tảng, tài khoản, thứ được đăng, link, các thuộc tính (hook, kiểu hook,
kiểu video, góc bán, nhạc, từ khóa, độ dài), số đo mới nhất, tỷ số so với mức thường, chi phí, chi phí
mỗi 1.000 lượt xem, chi phí mỗi đơn, GMV trừ chi phí. File là UTF-8 có BOM để Excel mở đúng tiếng
Việt. Ô chữ bắt đầu bằng `=`, `+`, `-`, `@` (hoặc tab, xuống dòng) được thêm dấu `'` phía trước để
Excel không chạy nó như công thức; ô số giữ nguyên là số.
