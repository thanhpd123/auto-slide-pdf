# Auto Slide

Làm đẹp slide cũ theo một template mới mà **giữ nguyên chữ** (hoặc dịch sang ngôn ngữ khác nếu muốn).
Phần mềm lo hết việc đổ chữ, chia slide khi quá dài, chèn ảnh minh hoạ có giấy phép, và kiểm tra lại
xem có mất hay thừa chữ nào không.

Đây là bộ máy chạy bằng dòng lệnh. Trang web sẽ có ở bản sau.

## Cài đặt

```bash
pip install -e ".[dev]"
```

Để xuất PDF và ảnh xem trước, máy cần có **LibreOffice**:

- Windows: `winget install TheDocumentFoundation.LibreOffice`
- Ubuntu/Docker: `apt-get install -y libreoffice-impress`

Nếu `soffice` không nằm trong PATH, đặt biến `AUTOSLIDE_SOFFICE` trỏ tới file `soffice`.

## Key AI

Chép `.env.example` thành `.env` (nằm ở thư mục bạn chạy lệnh) rồi điền key. Lệnh sẽ tự đọc file này;
biến môi trường hệ thống (nếu có) được ưu tiên hơn. **Không bao giờ commit file `.env`.**

| Biến môi trường | Dùng cho |
|---|---|
| `GEMINI_API_KEY` | Bản miễn phí (Gemini API). Model mặc định: `gemma-4-31b-it` |
| `AUTOSLIDE_GEMINI_MODEL` | Đổi model Gemini/Gemma (tuỳ chọn) |
| `ANTHROPIC_API_KEY` | Bản chất lượng cao hơn, dùng Claude bằng key của bạn |
| `AUTOSLIDE_CLAUDE_MODEL` | Đổi model Claude (tuỳ chọn). Mặc định `claude-opus-5-5` |

> **Chưa xác minh:** tên model `gemma-4-31b-it` và việc Gemma nhận ảnh qua Gemini API chưa được kiểm
> tra bằng key thật. Hãy chạy thử một lần và sửa lại dòng này.

> **Quyền riêng tư:** ở bản miễn phí, Google có thể dùng dữ liệu gửi lên để cải thiện model của họ.
> Đừng đưa thông tin nhận dạng bệnh nhân vào slide khi dùng bản miễn phí.

## Cách dùng

```bash
python -m autoslide restyle --source slide-cu.pptx --template template.pptx --out ket-qua --ai gemini --pdf
```

Các tuỳ chọn:

- `--ai claude`: dùng Claude thay cho Gemma.
- `--model TÊN`: chọn model cụ thể, ví dụ `gemini-flash-latest` hoặc `claude-sonnet-5-5`. Tuỳ chọn này ưu tiên hơn biến môi trường.
- `--lang en`: dịch sang tiếng Anh (`vi` là tiếng Việt). Bỏ trống thì giữ nguyên ngôn ngữ gốc.
- `--keep-term XYZ`: thuật ngữ không được dịch. Lặp lại được nhiều lần.
- `--no-images`: không tự thêm ảnh minh hoạ.
- `--pdf`: xuất thêm PDF.
- `--workers N`: số slide gửi AI cùng lúc (mặc định 3). Giảm xuống nếu bản miễn phí báo hết lượt.
- `--no-cache`: không dùng kết quả AI đã lưu. Mặc định, kế hoạch bố cục AI đã chọn được lưu ở
  `~/.autoslide/cache` (chỉ lưu mã khối và số layout, **không lưu chữ của slide**), nên chạy lại
  cùng slide + template + model sẽ nhanh hơn nhiều.

Thư mục kết quả gồm:

- `<tên>-moi.pptx`: file slide mới.
- `report.txt`: báo cáo tiếng Việt (slide nào bị chia, bố cục đã chọn, những chỗ cần xem lại).
- `xem-truoc/`: ảnh từng slide (khi có LibreOffice).
- `images/credits.txt`: nguồn và giấy phép của ảnh minh hoạ.
- `doi-chieu-ban-dich.html`: bảng đối chiếu bản gốc và bản dịch (khi dùng `--lang`).

Mã thoát: `0` là xong; `1` là lỗi đầu vào hoặc lỗi AI; `2` là đã tạo file nhưng kiểm tra chữ chưa đạt
(xem `report.txt`).

## Phát triển

```bash
python -m pytest
```

Test chỉ dùng file `.pptx` tự sinh (`tests/fixtures_builder.py`). **Không bao giờ** đưa slide,
template hay nội dung của người dùng vào repo.
