# Hook thắng (winning hooks)

Gom lại câu mở đầu của các bài đã đăng **vượt mức thường của chính tài khoản** để bạn dùng lại làm ý
tưởng, và gợi ý cho bước viết kịch bản. Dựa trên sổ kết quả (`docs/results-ledger.md`); không thêm bảng
mới, không dùng AI cho phần tính toán.

## Thế nào là thắng, thế nào là nên tránh

Dùng tỷ số của bài (lượt xem sau 24 giờ chia mức thường của tài khoản, xem sổ kết quả):

| Nhóm | Điều kiện |
|---|---|
| Thắng | tỷ số từ 1,5 trở lên (`WIN_RATIO`) |
| Nên tránh | tỷ số dưới 0,5 (`LOW_RATIO` của sổ kết quả) |

Chỉ tính bài có chữ hook và đã có tỷ số. Cùng một câu hook (không phân biệt hoa thường) chỉ hiện một
lần, với bài tốt nhất (hoặc tệ nhất, ở danh sách tránh). Mỗi danh sách tối đa 10 câu, xếp theo tỷ số.

## Xem ở đâu

- Trang **Results**, thẻ **Winning hooks**: câu hook, tỷ số, kiểu hook, kiểu video, tên sản phẩm, nút
  **Copy**. Danh sách "Hooks to avoid" nằm trong mục mở rộng bên dưới.
- API: `GET /api/v1/results/hooks` trả `wins`, `avoid` (mỗi mục: `text`, `hook_type`, `format`,
  `ratio`, `product_title`) và `rules` (hai ngưỡng).

## Gợi ý cho bước viết kịch bản

Khi viết kịch bản (`create_brief`), cùng chỗ với các luật đã duyệt trong trí nhớ AI, một dòng gợi ý được
thêm vào prompt: tối đa **3 cặp kiểu hook + kiểu video** có trung vị tỷ số cao nhất trong các bài thắng.
Chỉ gửi kiểu, **không gửi chữ hook**, để mô hình viết hook mới thay vì chép lại. Chưa có bài thắng nào
thì không thêm gì. Dòng này ghi rõ là gợi ý để thử, không phải bằng chứng; luật chính thức vẫn đi qua
**Learn from results** và bạn duyệt (`docs/experiments.md`).

## Lưu ý

- Mẫu nhỏ, các bài không được làm như một so sánh có đối chứng: hook thắng có thể nhờ sản phẩm, ngày
  đăng hay clip. Hãy coi là ý tưởng để thử, và xác nhận bằng một thử nghiệm.
- Mã nguồn: `domains/marketing/products/winning_hooks.py`.
