[English](README.md) · **Tiếng Việt**

# AI Content Automation

Tạo video quảng cáo TikTok Shop Việt Nam từ một sản phẩm: kịch bản, ảnh từng cảnh, clip, giọng đọc,
video ghép hoàn chỉnh và caption. Người dùng đọc **kịch bản** và duyệt từng **ảnh** trước khi tốn tiền làm video.

## Luồng làm một video

1. **Thu thập** (extension Chrome trong `extension/`): sản phẩm TikTok Shop và ảnh tham chiếu Pinterest
   gửi về `POST /api/v1/products/ingest`.
2. **Idea → Script**: chọn kiểu video (review cá nhân, tay dùng sản phẩm, hướng dẫn từng bước, mở
   hộp, hoặc trước và sau khi sản phẩm cho kết quả nhìn thấy được) và có thể chọn kiểu hook; mọi kiểu
   đều mở bằng một kết quả nhìn thấy được. Các video của một sản phẩm có thể thành loạt đánh số
   (Phần 1, 2, 3...) trong một danh sách phát TikTok. Mỗi video theo **một người** trong thư viện người (ảnh tải lên một lần, dùng cho mọi
   sản phẩm; một người là mặc định, đổi được bất cứ lúc nào; bắt buộc có ảnh). Mặt trong ảnh sinh ra khớp
   ảnh đó, quần áo và bối cảnh đổi theo từng cảnh; video giữ người nó được viết cho dù mặc định đổi.
   AI viết kịch bản (brief). Các quy tắc đã duyệt trong `config/creative_knowledge/product_ad.json` dặn AI
   tránh từ cấm của TikTok Shop và chỉ dùng số liệu, khẳng định có trong dữ liệu sản phẩm. Không có code nào
   kiểm tra lại văn bản sau đó, nên hãy đọc kỹ: từng câu kịch bản hiện trên thẻ ảnh ở bước Images; API có
   thể dừng sau kịch bản (`until=script`) hoặc sửa nó (`PUT .../brief`).
3. **Images**: ảnh master trước, các cảnh còn lại sau. Mỗi ảnh được kiểm tra với ảnh sản phẩm thật và ảnh
   người mẫu. Pipeline luôn dừng sau ảnh master cho tới khi bạn duyệt; ảnh bị kiểm tra đánh dấu sẽ hiện
   cảnh báo, ảnh chưa kiểm tra được hiện là "Not checked".
4. **Finish**: clip (ảnh → video), giọng đọc, ghép video 9:16, caption và hashtag. Clip lỗi hoặc bị đánh dấu
   nằm trong danh sách "Scenes that need a look" để làm lại hoặc dùng luôn. Gói đăng bài lặp lại một
   cụm từ khoá người mua hay tìm ở cảnh đầu, caption, chữ bìa và bình luận ghim, kèm nội dung cho
   Facebook/Instagram Reels và YouTube Shorts.

Pipeline chạy nền trên server, kết quả và lý do dừng được lưu (xem `product_pipeline_runs`) và có thông báo
khi xong. Chạy lại luôn tiếp tục từ phần đã làm, không làm lại phần đã có.

## Lồng tiếng lại một video

Luồng thứ hai: tải lên một video bạn được phép dùng lại (hoặc gửi từ `douyin.com` bằng extension), app
chép lời, viết câu tiếng Việt, đọc khớp với hình, thêm caption và dòng ghi nguồn, rồi cho bạn một file zip để
đăng. Bạn phải xác nhận có quyền dùng lại, địa chỉ nguồn là bắt buộc, và backend không tải video từ trang
khác. Xem `docs/dub-pipeline.md`. Ghi nguồn không phải là giấy phép: chỉ lồng tiếng video của bạn, video được
cấp phép dùng lại, hoặc được tác giả đồng ý.

## Clip từ LIVE của bạn

Luồng thứ ba: tải lên bản ghi một buổi LIVE do chính bạn phát (có xác nhận đây là LIVE của bạn), app chép lời
ngay trên máy, tìm những đoạn nhắc đi nhắc lại từng sản phẩm đã thu thập (mã thuần, không chấm điểm viral),
hiện lời để bạn tự đánh giá, rồi cắt các đoạn bạn chọn thành clip 9:16 có caption chạy theo lời, nhãn “Quảng
cáo” và file zip để đăng. Đây là mặt và giọng của bạn nên không gắn nhãn AI. Xem `docs/live-clips.md`.

## Chạy

Yêu cầu: Python 3.11+, [uv](https://docs.astral.sh/uv/), Node + pnpm, ffmpeg (ghép video, giọng, kiểm tra)
và một database PostgreSQL (`AIC_AI_DATABASE_URL`; chạy `uv run alembic upgrade head` một lần). Chạy bằng
Docker bên dưới là dễ nhất vì đã có sẵn PostgreSQL.

```bash
uv sync --extra dev
uv run uvicorn ai_content.entrypoints.api.app:app --reload   # API: http://127.0.0.1:8000
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend dev -- --port 4174                         # http://localhost:4174/dashboard/
```

Docker (PostgreSQL, SeaweedFS, API, dashboard): sao chép `deploy/.env.example` thành `deploy/.env`, điền khoá
rồi dùng `just up`. Dashboard và API **không có đăng nhập**, nên mặc định chỉ nghe trên `127.0.0.1`
(`AIC_HTTP_BIND_ADDRESS`). Muốn mở ra ngoài thì bật đăng nhập nginx bằng `deploy/nginx/auth.example.conf`
(hướng dẫn trong file) hoặc đặt sau VPN.

## Cấu hình chính (`deploy/.env.example`)

| Biến | Dùng cho |
|---|---|
| `AIC_SCREENING_BASE_URL`, `AIC_SCREENING_API_KEY` | Endpoint OpenAI-compatible cho mọi bước LLM; không có key thì mọi bước LLM tắt |
| `AIC_WRITER_MODEL` | Model viết brief, hook, caption, rút gọn lời thoại và quy tắc (bắt buộc) |
| `AIC_REVIEW_MODEL` | Model kiểm tra ảnh, keyframe, clip, chọn ảnh tham chiếu và giọng (bắt buộc) |
| `AIC_IMAGE_*`, `AIC_IMAGE_API` | Model tạo ảnh (`chat` hoặc `edits`) |
| `AIC_VIDEO_*` | Model ảnh → video; `AIC_VIDEO_FRAME_FIELDS` chọn trường nhận khung hình đầu (mặc định `image`, đã thử thật) |
| `AIC_TTS_*` | Giọng đọc |
| `AIC_TEXT_EMBEDDING_MODEL` | Ghép ảnh tham chiếu cho từng cảnh (để trống thì tắt) |
| `AIC_EMBEDDING_MODEL` | Model ảnh chạy local để loại ảnh tham chiếu trùng (`dinov3-vits16`, `dinov2-small`; để trống thì tắt và không lưu được ảnh tham chiếu nào) |
| `AIC_TTS_SPEED`, `AIC_CLIP_SPEED`, `AIC_DUPLICATE_SIMILARITY` | Tốc độ giọng đọc (mặc định 1.1), tốc độ phát clip (1.1), ngưỡng trùng ảnh (0.80) |
| `AIC_BGM_PATH`, `AIC_CAPTION_FONT` | Nhạc nền và font caption tuỳ chọn (mặc định `config/default_bgm.wav`, DejaVu Sans) |
| `AIC_AI_DATABASE_URL` | URL PostgreSQL (`postgresql+psycopg://...`); chỉ hỗ trợ PostgreSQL |

Quy tắc mặc định cho quảng cáo nằm trong `config/creative_knowledge/product_ad.json`. Server nạp chúng khi
khởi động. Sửa nội dung file thì phải đổi `bootstrap_id`, test sẽ nhắc.

## Backup và khôi phục

`just backup` (hoặc `just backup-server` trên máy Linux) tạm dừng API và dashboard, ghi một bộ backup đã
kiểm tra gồm bản dump PostgreSQL và mọi object trong bucket vào `.backups/<id>`, rồi chép ra ngoài khi
`AIC_BACKUP_OFFSITE_ENABLED` bật. `just deploy-safe` backup trước, sau đó pull, build lại và chạy smoke test.
`deploy/scripts/restore-drill.sh <bộ backup>` khôi phục thử vào một stack dùng một lần để chứng minh dùng được.
`deploy/systemd/` có timer chạy hằng ngày cho server.

## Kiểm tra

Chạy trong Docker (có sẵn ffmpeg và font, giống mọi máy; không cần cài gì trên máy):

```bash
just test            # hoặc: just test tests/test_stickers.py
just lint
```

Chạy thẳng trên máy: cần một database PostgreSQL rỗng dùng một lần trong `AIC_AI_DATABASE_URL` (mỗi test
xoá sạch nó; không chạy hai phiên test cùng một database) và ffmpeg (test cần ffmpeg bị bỏ qua nếu máy không có):

```bash
uv run ruff check .
uv run pytest
pnpm --dir frontend lint && pnpm --dir frontend test && pnpm --dir frontend build
```

Sau khi sửa `baml_src/`, sinh lại client: `uv run baml-cli generate` (không sửa tay `adapters/baml_client`).
Migration PostgreSQL nằm trong `migrations/`. Test cần PostgreSQL nên chạy bằng `just test` (Docker tự bật
một database dùng một lần).

## Tài liệu

- `docs/video-ads-pipeline.md`: thiết kế gốc của luồng ảnh → clip → video.
- `docs/dub-pipeline.md`: lồng tiếng một video sang tiếng Việt, có ghi nguồn.
- `docs/live-clips.md`: cắt clip từ bản ghi LIVE của chính bạn, theo sản phẩm bạn nhắc tới.
- `docs/sample-ledger.md`: sổ mẫu thử nhận từ người bán và hạn đăng video.
- `docs/originality-guard.md`: kiểm tra trùng lặp trước khi tải và cách sửa rẻ nhất.
- `docs/preflight.md`: danh sách "Sẵn sàng đăng chưa?" cho từng sản phẩm, kết quả Ready / Ready with warnings / Fix first.
- `docs/results-ledger.md`: sổ kết quả đăng: mỗi video đăng ở đâu, số liệu theo thời gian và điều gì thắng trên tài khoản của bạn.
- `docs/experiments.md`: lập kế hoạch thử một thứ (kiểu hook, kiểu video, ảnh bìa, nhạc, từ khóa), gắn các bài đã đăng và đọc kết luận thận trọng; và biến các quy luật trong kết quả thành luật chờ bạn duyệt.
- `docs/winning-hooks.md`: hook thắng và hook nên tránh từ sổ kết quả (nút Copy trên trang Results), và gợi ý kiểu hook + kiểu video cho bước viết kịch bản.
- `docs/trend-signals.md`: tín hiệu xu hướng từ FastMoss, Kalodata, TikTok Creative Center, Search Insights và điểm cơ hội của sản phẩm.
- `docs/keyword-and-comments.md`: gợi ý tìm kiếm của TikTok làm từ khóa, và câu hỏi/nghi ngờ trong bình luận dưới video của bạn (video trả lời, bình luận ghim).
- `docs/daily-workflow.md`: quy trình mỗi ngày nối các công cụ: chọn sản phẩm, làm, kiểm tra, đăng, đo, học.
- `docs/today-board.md`: trang Hôm nay (việc cần làm tiếp theo: số liệu cần nhập, hạn đăng mẫu, video đã xong chưa đăng, 2-5 bài mỗi tuần trên mỗi tài khoản), lịch đăng và bản xem lại tuần.
- `docs/README.md`: mục lục tài liệu và thứ tự đọc hằng ngày.
- `docs/model-limits.md`, `docs/reference-corpus-and-content-plan.md`.
- `frontend/DEVELOPMENT.md`, `extension/README.md`.
