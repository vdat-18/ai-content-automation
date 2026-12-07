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
| Your posting rhythm | Số bài đăng 7 ngày qua trên mỗi nền tảng so với 2-5 bài mỗi tuần | Videos, Products hoặc Results |
| Ready to post | Video, bài ảnh, bản im lặng, biến thể hook, video trả lời đã xong mà **chưa có bài đăng nào** và chưa có trong lịch | Studio |
| Next in your series | Phần đầu tiên của một series đánh số mà chưa có video; khi mọi phần đã xong và đã đăng thì phần kế tiếp | Studio hoặc Products |
| Worth a video | Tối đa 3 sản phẩm đã thu thập có điểm cơ hội từ 50 trở lên mà chưa có kịch bản nào | Studio |

**Mốc đo.** Mỗi mốc có một cửa sổ: 24 giờ (từ 24 đến 68 giờ sau khi đăng), 3 ngày (72 đến 164 giờ), 7 ngày
(168 đến 336 giờ). Ảnh chụp số liệu nằm trong cửa sổ, kể cả sớm tới 4 giờ trước mốc, thì tính là đã đo. Quá
cửa sổ thì không nhắc nữa. Mỗi bài chỉ có một việc đo tại một thời điểm, việc sắp hết hạn nhất xếp trước.

**Nhịp đăng.** Tính theo nền tảng (một nền tảng coi như một tài khoản). TikTok luôn có; các nền tảng khác
chỉ khi đã có bài hoặc lịch trong tuần. Số bài = bài đã đăng 7 ngày qua + bài trong lịch 7 ngày tới.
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
| `same_output` | Thứ này đã đăng hoặc đã có trong lịch (trên nền tảng nào cũng vậy): đăng cùng một video hai lần hay trên nhiều tài khoản làm chia nhỏ lượt xem |
| `cadence` | Có 7 ngày liên tiếp chứa kế hoạch này mà có hơn 5 bài trên cùng nền tảng (bài đã đăng cộng bài trong lịch) |
| `silent_same_day` | Bản im lặng và video chính của cùng một dự án cách nhau dưới 24 giờ trên cùng nền tảng |
| `too_similar` | Giống hoặc gần giống (điểm từ 50%) một thứ khác của cùng sản phẩm, trên cùng nền tảng, đã đăng hoặc đã có lịch trong vòng 3 ngày |

`too_similar` dùng dấu vân tay mà bộ kiểm tra trùng lặp đã lưu (xem `docs/originality-guard.md`), nên chỉ so
được những thứ đã được kiểm tra, tức là đã mở trang tải gói đăng của chúng. Thứ chưa có dấu vân tay thì
không so (không đoán).

## Giới hạn

- Danh sách "Ready to post" đọc các tệp trong kho media của từng dự án (`video.mp4`, `hooks.json`,
  `replies.json`, bản im lặng, `photos/<dự án>/post.json`), tối đa 8 việc, thứ chính của dự án trước.
- Một nền tảng coi là một tài khoản; app chưa phân biệt nhiều tài khoản trên cùng nền tảng.
- Không có nhắc qua thông báo đẩy; lịch chỉ hiện trên trang này.
