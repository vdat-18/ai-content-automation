# Cắt clip từ LIVE của chính bạn

Trang **LIVE clips** trên dashboard, API `/api/v1/lives`. Bạn tải lên bản ghi một buổi LIVE do chính bạn
phát; app chép lời, tìm những đoạn bạn nói về từng sản phẩm đã thu thập, bạn chọn đoạn nào muốn cắt, và
app cắt thành clip dọc 9:16 kèm caption chạy theo lời, nhãn “Quảng cáo” và một gói để đăng.

Đây là hình thức nội dung nguyên bản nhất: mặt và giọng của bạn, cảnh quay thật. TikTok Shop coi video dùng
lại nội dung của người khác là “không nguyên bản”, nên **chỉ dùng LIVE của chính bạn**, không bao giờ dùng
LIVE của người khác (có ô xác nhận bắt buộc khi tải lên).

## Các bước

1. **Tải bản ghi** (`PUT /upload?own_live=confirmed&title=…`). Phải tick “Đây là LIVE của tôi” (422 nếu
   thiếu). Giới hạn (hằng số trong `lives.py`): dài 30 giây đến 3 giờ 10 phút, tối đa 4 GB, định dạng mp4,
   mov hoặc webm, bắt buộc có tiếng. File được ghi thẳng xuống đĩa khi đang tải lên (không giữ trong bộ nhớ)
   và nằm ở `media/lives/<id>/source.mp4`. Bản gốc chỉ ở đĩa máy này, không đẩy lên kho ngoài; clip cắt
   ra thì có. Nếu chạy sau nginx, vị trí `/api/v1/lives/upload` đã được nới giới hạn kích thước.
2. **Nghe và tìm đoạn** (`POST /{id}/analyze`, chạy nền, trang tự cập nhật trạng thái). Tách tiếng, chép lời
   bằng faster-whisper (cùng mã với phần Dub), lưu lời có mốc thời gian, rồi tìm đoạn. Một buổi 3 giờ chép
   khá lâu trên máy không có card đồ họa; có thể rời trang. Mỗi lúc chỉ xử lý một bản ghi, các bản khác
   hiện “Waiting”. Chạy lại bước này không chép lời lần nữa: chỉ tìm lại theo danh sách sản phẩm hiện có.
3. **Chọn đoạn.** Danh sách chia theo sản phẩm, mỗi đoạn hiện lời đã nói để bạn tự đánh giá, và nút xem
   đoạn đó ngay trong bản ghi. Bạn tick đoạn muốn cắt. Có thể thêm đoạn bằng tay (`POST /{id}/candidates`
   với `start`, `end` từ 5 đến 90 giây, tùy chọn `product_id`); đoạn thêm tay bắt đầu và kết thúc đúng chỗ bạn
   ghi, không căn theo câu.
4. **Cắt** (`POST /{id}/cut`, chạy nền). Mỗi đoạn ra một clip 1080x1920. Tùy chọn: caption từng chữ (mặc
   định bật), nhãn “Quảng cáo” và `#quangcao` (mặc định bật), sticker giá lấy từ dữ liệu sản phẩm (mặc định
   tắt), nhạc nền có bản quyền của app (mặc định tắt). Tiếng LIVE luôn được giữ. Cắt lại cùng một đoạn
   thì thay clip cũ.
5. **Đăng.** Mỗi clip có video tải riêng và một gói zip (`GET /{id}/clips/{n}/package`) gồm `video.mp4`,
   `cover.jpg`, `caption.txt`, `checklist.txt`. Không có gì được đăng thay bạn.

## Cách tìm đoạn (không dùng mô hình, không chấm “điểm viral”)

Chỉ dùng mã thuần trên lời đã chép và tên sản phẩm (`marketplace_products.title`), trong `live_clips.py`:

- So khớp không phân biệt hoa thường và dấu tiếng Việt (“Áo khoác” khớp “ao khoac”), vì lời chép có thể bỏ
  dấu.
- Một sản phẩm được coi là “được nhắc” khi người nói gọi đúng cụm hai từ liền nhau trong tên sản phẩm, hoặc
  một từ chỉ riêng nó có (tên thương hiệu, mã như “SPF50”). Từ tiếng Việt thông thường đứng một mình
  (“nắng”, “khoác”), từ chung (“nữ”, “combo”, “chính hãng”) và từ/cụm trùng ở hơn một phần tư số sản phẩm
  thì không tính. Các từ liền nhau cùng khớp chỉ tính một lần nhắc.
- Cần ít nhất 2 lần nhắc (“nói đi nói lại”). Các lần nhắc cách nhau không quá 20 giây thì gộp thành một đoạn.
- Cửa sổ dài 20 đến 60 giây. Đoạn dài hơn 60 giây được cắt tại chỗ có nhiều lần nhắc nhất; đoạn ngắn hơn
  20 giây được nới thêm các câu kề bên. Đầu và cuối luôn rơi vào ranh giới câu của lời chép: một câu bị chia
  làm hai thì giữ trọn cả hai nửa nếu quãng nghỉ giữa chúng ngắn.
- Xếp hạng theo **mật độ nhắc**: số lần nhắc trên 100 từ trong đoạn (và hiện thêm tỷ lệ câu có nhắc
  sản phẩm). Đây chỉ là mức độ đoạn đó nói về sản phẩm, không dự đoán lượt xem.
- Bỏ đoạn mà phần lớn là im lặng (dưới một nửa thời gian có người nói), phần lớn là từ đệm (“dạ”, “vâng”,
  “alo”, “ok”…), hoặc có dưới 20 từ có nội dung.
- Hai đoạn của cùng một sản phẩm không chồng lên nhau; một đoạn có thể xuất hiện ở hai sản phẩm nếu bạn nói
  về cả hai.

Hạn chế: chỉ biết lời được nhắc, không biết sản phẩm nào đang cầm trên tay; nếu bạn gọi sản phẩm bằng tên
gọi khác với tên trên shop, hãy thêm đoạn bằng tay. Lời chép có thể sai tên thương hiệu.

## Clip

- **Khung hình**: bản ghi 9:16 chỉ phóng về 1080x1920. Bản ghi ngang hoặc vuông được đặt vừa trọn trong
  khung, đặt trên bản mờ phóng to của chính nó (khác phần Dub, vốn đệm viền đen).
- **Caption**: chữ chạy từng từ theo mốc thời gian của từng câu trong lời chép (mã `spoken_cues` của Dub);
  vì lời chép chỉ có mốc theo câu, các từ trong một câu được chia theo độ dài chữ, nên có thể lệch nhẹ.
- **Công khai**: đây là cảnh quay thật nên **không** gắn nhãn AI và không ghi dấu AI vào metadata (khác
  `disclose()` của video AI). Chỉ có nhãn “Quảng cáo” trên hình và `#quangcao` trong caption khi bật.
- **Caption đăng** (`caption.txt`) viết bằng mã từ dữ liệu sản phẩm, không bịa: dòng đầu là từ khóa tìm kiếm
  trong brief của sản phẩm (nếu có) hoặc tên sản phẩm rút gọn, rồi giá nếu có, rồi hashtag. Đoạn không gắn
  sản phẩm chỉ có hashtag.
- **Từ bị cấm**: lời trong clip được dò theo `config/flagged_words.json` (cam kết tuyệt đối, hứa hẹn y tế…);
  nếu có, clip hiện đỏ và danh sách việc cần làm đứng đầu bằng “Sửa trước khi đăng”. App không tự sửa video.
- **Danh sách việc** (`checklist.txt`): giữ nhãn “Quảng cáo”, bật “Nội dung thương hiệu”, gắn đúng sản phẩm,
  kiểm tra giá nếu có sticker giá, và kết quả kiểm tra trùng lặp. Không có bước bật nhãn AI.

## Kiểm tra trùng lặp và sổ kết quả

- Mỗi clip được đăng ký với `originality guard` với loại `live` (mã `live:<id>/clip_<n>`), nguồn là đoạn
  `live:<id>@<giây đầu>-<giây cuối>`. Hai clip chồng nhau trên cùng một buổi LIVE sẽ bị báo gần giống, kèm
  cách sửa rẻ nhất. Chỉ là cảnh báo, không chặn. Xem `docs/originality-guard.md`.
- Sổ kết quả nhận `source_kind: "live"` với `source_id` là id bản ghi và `variant_id: "clip_<n>"` (bắt buộc),
  chọn được trong form “Add a post” ở trang Results. Xem `docs/results-ledger.md`.

## Dữ liệu

Bảng `marketing.live_projects` (migration `c6e8f0a2b4d6`, cũng mở rộng ràng buộc `kind` của
`output_fingerprints` và `source_kind` của `published_posts` thêm `live`): trạng thái, thông báo, tên, độ dài,
ngôn ngữ, `transcript` (start, end, text), `candidates` và `clips`. Danh sách và chi tiết không trả lời đã chép
(lớn); chỉ cờ `transcribed`. File ở `media/lives/<id>/`: `source.mp4`, `clip_<n>/clip.mp4`, `clip_<n>/cover.jpg`.
Bước đang chạy khi máy chủ dừng sẽ được đánh dấu lỗi ở lần khởi động sau; chạy lại là được.

## Chi phí

Không gọi mô hình video hay mô hình văn bản nào: chép lời chạy ngay trên máy (faster-whisper), tìm đoạn và
cắt là mã thuần và ffmpeg, nên không có khoản nào ghi vào sổ chi phí AI.
