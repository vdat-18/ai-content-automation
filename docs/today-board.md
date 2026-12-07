# Trang Hôm nay và lịch đăng

Một danh sách việc cần làm, xếp theo độ gấp, lấy từ những sổ đã có (sổ kết quả, sổ mẫu, điểm cơ hội,
xưởng làm video), cùng một lịch đăng đơn giản. Trang: **Today** trong dashboard (mục đầu tiên sau Home).
API: `/api/v1/today`.

## Vì sao

- Nghiên cứu 11,4 triệu bài của Buffer cho thấy đăng **2-5 bài mỗi tuần** trên một tài khoản
  được nhiều lượt xem hơn khoảng 17% mỗi bài so với 1 bài mỗi tuần, và 6-10 bài mỗi tuần được hơn khoảng
  29%. Mức tăng đến từ việc có nhiều bài bứt phá hơn. Vì vậy cái khó là đều tay, không phải làm thêm.
- Số liệu nên đo khoảng 24 giờ, 72 giờ và 7 ngày sau khi đăng, và so với mức thường của chính tài khoản.
  Dễ quên, nên trang này nhắc.
- TikTok không mở API đăng bài cho công cụ nội bộ. Trang này **không đăng gì thay bạn**: lịch chỉ nhắc, bạn
  tự đăng rồi dán link bài vào.

## Danh sách việc

Mỗi việc có loại, tiêu đề ngắn, lý do và một link tới trang hoặc bước làm việc đó. Thứ tự từ gấp nhất:

| Loại | Khi nào xuất hiện | Link |
|---|---|---|
| Sample deadlines | Mẫu đã nhận mà còn 3 ngày hoặc ít hơn tới hạn đăng, hoặc đã quá hạn (quá hạn xếp trước mọi thứ) | Samples |
| Due from your calendar | Bài trong lịch đã tới giờ (trong 24 giờ tới, hoặc đã qua) mà chưa đánh dấu xong hay bỏ qua | Today |
| Add the numbers | Bài đã đăng được 24 giờ, 3 ngày hoặc 7 ngày mà chưa có ảnh chụp số liệu nào gần mốc đó (xem bên dưới) | Results |
| Give these another chance | Bài mà sổ kết quả đánh dấu (thấp hơn nửa mức thường, hoặc lượt xem giảm đều), kèm cách làm lại rẻ nhất | Studio hoặc Results |
| Your posting rhythm | Số bài đăng 7 ngày qua trên mỗi tài khoản (mỗi nền tảng với bài chưa gán tài khoản) so với 2-5 bài mỗi tuần | Videos, Products hoặc Results |
| Ready to post | Video, bài ảnh, bản im lặng, biến thể hook, video trả lời đã xong mà **chưa có bài đăng nào** và chưa có trong lịch | Studio |
| Next in your series | Phần đầu tiên của một series đánh số mà chưa có video; khi mọi phần đã xong và đã đăng thì phần kế tiếp | Studio hoặc Products |
| Worth a video | Tối đa 3 sản phẩm đã thu thập có điểm cơ hội từ 50 trở lên mà chưa có kịch bản nào | Studio |

**Mốc đo.** Mỗi mốc có một cửa sổ: 24 giờ (từ 24 đến 68 giờ sau khi đăng), 3 ngày (72 đến 164 giờ), 7 ngày
(168 đến 336 giờ). Ảnh chụp số liệu nằm trong cửa sổ, kể cả sớm tới 4 giờ trước mốc, thì tính là đã đo. Quá
cửa sổ thì không nhắc nữa. Mỗi bài chỉ có một việc đo tại một thời điểm, việc sắp hết hạn nhất xếp trước.

**Nhịp đăng.** Tính theo tài khoản (xem phần Tài khoản); bài chưa gán tài khoản thì tính theo nền tảng.
Mọi tài khoản đã khai báo đều có dòng, kể cả khi chưa có bài nào. TikTok (chưa gán) luôn có, trừ khi đã khai
báo một tài khoản TikTok và không còn bài hay lịch nào chưa gán; các nền tảng khác chỉ khi đã có bài hoặc
lịch trong tuần. Số bài = bài đã đăng 7 ngày qua + bài trong lịch 7 ngày tới.
Dưới 2: nhắc nhẹ, nói cần thêm mấy bài để tới mức tối thiểu, không hơn. Từ 5 trở lên: báo "đủ rồi",
**ngừng gợi ý đăng thêm** (mục Ready to post ẩn đi khi mọi nền tảng đang dùng đã đủ), và dành thời gian
nhập số liệu.

Các quy tắc không phá: một video **không** được gợi ý đăng hai lần (chỉ liệt kê thứ chưa có bài đăng nào,
trên bất kỳ nền tảng nào) và không gợi ý đăng trên nhiều tài khoản; bản im lặng và video chính nằm trên
những ngày khác nhau (xem cảnh báo bên dưới). Video lồng tiếng không nằm trong danh sách "Ready to post"
vì có gói đăng riêng, nhưng vẫn có thể lên lịch qua API và vẫn được nhắc đo số liệu.

## Lịch đăng

Chọn một thứ đã làm xong, nền tảng và giờ: "tôi sẽ đăng cái này, trên nền tảng này, vào giờ này". Bảng
`marketing.planned_posts` (migration `a9e4b7c2d6f8`) giữ thứ cần đăng (loại và id giống `published_posts`),
nền tảng, giờ, trạng thái `planned`, `done` hoặc `skipped`.

- Thứ đã có trong lịch (chưa đăng) không còn nằm trong "Ready to post".
- **Đã đăng** (nút "I posted it"): dán link bài; hệ thống tạo dòng `published_posts` qua đúng đoạn mã của sổ
  kết quả (cùng kiểm tra: link không trùng, thứ đăng phải tồn tại), giờ đăng là lúc bấm, và nối dòng đó
  vào kế hoạch. Link đã có trong sổ thì báo lỗi và kế hoạch vẫn giữ nguyên.
- **Bỏ qua**, hoặc **xóa**. Kế hoạch đã xong hay bỏ qua hiện trong lịch thêm 14 ngày.
- Lịch hiện theo ngày (giờ máy của bạn).

### Cảnh báo khi lên lịch

Cảnh báo, không bao giờ chặn (giống bộ kiểm tra trùng lặp). Có trên kế hoạch đang chờ, tính lại mỗi lần mở:

| Mã | Khi nào |
|---|---|
| `same_output` | Thứ này đã đăng hoặc đã có trong lịch (trên nền tảng hay tài khoản nào cũng vậy): đăng cùng một video hai lần hay trên nhiều tài khoản làm chia nhỏ lượt xem. Nếu là tài khoản khác, lời nhắc nói rõ "cùng một video trên hai tài khoản bị phạt" (nền tảng coi là nội dung không gốc) |
| `cadence` | Có 7 ngày liên tiếp chứa kế hoạch này mà có hơn 5 bài trên cùng tài khoản (cùng nền tảng nếu chưa gán tài khoản), tính cả bài đã đăng và bài trong lịch |
| `silent_same_day` | Bản im lặng và video chính của cùng một dự án cách nhau dưới 24 giờ trên cùng nền tảng |
| `too_similar` | Giống hoặc gần giống (điểm từ 50%) một thứ khác của cùng sản phẩm, trên cùng tài khoản (cùng nền tảng nếu chưa gán), đã đăng hoặc đã có lịch trong vòng 3 ngày |
| `similar_other_account` | Như `too_similar` nhưng với một **tài khoản khác** cùng nền tảng (cả hai bên đều đã gán tài khoản): hai tài khoản đăng video gần giống nhau của một sản phẩm trông như một mạng tài khoản. Bên chưa gán tài khoản thì không so, vì không biết có phải tài khoản khác hay không |

`too_similar` dùng dấu vân tay mà bộ kiểm tra trùng lặp đã lưu (xem `docs/originality-guard.md`), nên chỉ so
được những thứ đã được kiểm tra, tức là đã mở trang tải gói đăng của chúng. Thứ chưa có dấu vân tay thì
không so (không đoán).

## Tài khoản

Lịch đăng và sổ kết quả dùng chung danh sách tài khoản (thẻ **Accounts** trên trang Results, xem
`docs/results-ledger.md`). Kế hoạch có thể chọn tài khoản (ô chọn trong biểu mẫu lịch, chỉ hiện tài khoản cùng
nền tảng; API `account_id`). Khi bấm "I posted it", bài trong sổ kết quả mang theo tài khoản của kế hoạch.
Kế hoạch không có tài khoản vẫn dùng được và được nhóm theo nền tảng.

## Tuần này (bản xem lại tuần)

Phần **This week** trên trang Today; API `GET /api/v1/today/week`. Chỉ là mã thông thường đọc các sổ có sẵn,
không gọi mô hình và không đoán: chỗ nào dữ liệu mỏng thì ghi vào `notes`.

Cho mỗi tài khoản (hoặc nền tảng với bài chưa gán), trong 7 ngày qua:

- số bài đã đăng so với mức 2-5 bài (`low` dưới 2, `on_track`, `high` trên 5), số bài trong lịch 7 ngày tới,
  số ngày từ bài gần nhất;
- bài **tốt nhất** và **kém nhất** so với mức thường của chính tài khoản, kèm thuộc tính (kiểu video, kiểu
  hook, hook, nhạc). Chỉ tính bài có số liệu từ 24 giờ sau khi đăng; ít hơn 2 bài thì không có "kém nhất";
- mức thường của tài khoản và số bài dựng nên nó (dưới 5 bài thì ghi "too few to trust").

Chung cho mọi tài khoản:

- **kiểu video và kiểu hook** có trung vị tỷ số cao nhất trong các bài đã đo của tuần, kèm số bài. Chỉ so
  nhóm có ít nhất 2 bài đã đo; dưới 5 bài thì gắn `few` và lời nhắc "gợi ý, chưa phải kết quả". Một tuần ít
  bài nên gần như luôn là gợi ý; kết quả đáng tin nằm ở bảng "điều gì thắng" của trang Results;
- **câu hỏi đang chờ trong bình luận**: số câu hỏi chưa được tác giả trả lời, và tối đa 3 câu nhiều lượt thích
  nhất, dưới các bài đăng trong 14 ngày qua (từ bình luận đã đọc bằng extension, xem
  `docs/keyword-and-comments.md`; nhóm bằng danh sách từ chứ không phải mô hình);
- **mẫu sắp hết hạn hoặc quá hạn** (cùng quy tắc với danh sách việc), và số bài cần nhập số liệu.

**Tuần sau** là danh sách tối đa 5 việc, mỗi việc xuất phát từ một con số ở trên, theo thứ tự:

1. mẫu quá hạn hoặc sắp hết hạn;
2. nhập số liệu cho các bài đã tới mốc đo;
3. tài khoản dưới 2 bài trong 7 ngày: "không có bài nào suốt N ngày trên @shop_a" (hoặc "chưa có bài nào"), tối đa 2 tài khoản;
4. làm video trả lời cho câu hỏi chưa trả lời nhiều lượt thích nhất;
5. đăng bản im lặng của một video đã đăng (bản im lặng đã làm xong, chưa đăng, chưa có lịch) vào một ngày khác;
6. làm mới bài bị đánh dấu trong sổ kết quả.

Có ít hơn 3 việc thì chỉ hiện những việc có căn cứ, không độn thêm. Khi tuần không có bài nào, bản xem lại nói
thẳng là chưa có gì để so.

## Giới hạn

- Danh sách "Ready to post" đọc các tệp trong kho media của từng dự án (`video.mp4`, `hooks.json`,
  `replies.json`, bản im lặng, `photos/<dự án>/post.json`), tối đa 8 việc, thứ chính của dự án trước.
- Đổi tài khoản của một kế hoạch được (PATCH), nhưng không bỏ gán được; muốn bỏ thì xóa kế hoạch và tạo lại.
- Không có nhắc qua thông báo đẩy; lịch chỉ hiện trên trang này.
