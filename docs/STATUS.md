# STATUS — đọc file này đầu tiên mỗi phiên

Cập nhật: 2026-11-28 (phiên 3) · Nhánh làm việc: `feat/restyle-engine` (đã push lên GitHub)

## Đang ở đâu
- Sản phẩm cho **mọi đối tượng**; bộ mẫu riêng của bác sĩ chỉ để tham khảo (chủ dự án chốt 2026-11-17).
- Xong **bộ máy chế độ B "Làm đẹp slide cũ"** + **trang web chạy trên máy** (`cd web && npm run dev`, mở http://localhost:5173). **165 test pass** (`.venv/bin/pytest -q`, ~47 giây trên Linux; đã có LibreOffice `/usr/bin/soffice`).
- Phiên 2 sửa 3 lỗi: mất bảng nằm trong placeholder, chia slide ngay sau tiêu đề, đổ thân bài vào ô chữ nhỏ.
- Phiên 3 sửa xong 3 lỗi bố cục từ phiên 2: (1) đoán tiêu đề ưu tiên dòng ngắn ở đầu slide, chặn khối nhiều đoạn làm `title`, đo tràn ô tiêu đề và đẩy phần thừa xuống thân bài; (2) gộp chữ viết tắt dạng từng chữ cái lớn kèm kiểm chứng `joined_pieces` trong `verify_text`; (3) tách vùng sơ đồ `DRAWING` khỏi thân bài/chú thích/tiêu đề và gỡ `<p:ph>` đúng chuẩn cho shape bên trong nhóm. Xem `docs/sessions/2026-11-28_phien-3.md`.
- Gemma thật (`gemma-4-31b-it`): demo bộ tự sinh ~3 phút/7 slide, chữ ĐẠT. Không xem được ảnh (`supports_images=False`).

## Chờ chủ dự án quyết (đừng tự làm)
1. **Chủ dự án chạy thử trang web và góp ý giao diện** (đây cũng là bản mockup).
2. **Có gửi slide thật trong bộ mẫu lên Gemma free (Google có thể dùng dữ liệu) không?** Chưa đồng ý → mọi lần chạy AI chỉ dùng dữ liệu tự sinh.
3. **Cho phép thu nhỏ chữ tối đa ~10%?** (hiện cấm hẳn).

## Việc tiếp theo
1. Nghiệm thu lại bằng bộ mẫu thật (không AI, `accept_local.py`) khi chủ dự án chỉ định đường dẫn bộ mẫu trên Linux, so số slide tràn trước/sau phiên 3.
2. Web còn thiếu: thư viện template tự làm, Docker, giới hạn lượt bền hơn (hiện trong bộ nhớ). Sau đó: template nhiều master; chế độ A.

## Cách chạy nhanh
- Cài (Linux): `.venv/bin/pip install -e ".[dev]"`; key trong `.env` (xem `.env.example`; `.env` bị gitignore).
- CLI: `.venv/bin/python -m autoslide restyle --source CU.pptx --template MAU.pptx --out THU_MUC --ai gemini|claude [--model M] [--lang en] [--pdf] [--no-images] [--workers 3] [--no-cache]`
- Nghiệm thu không AI trên máy: `.venv/bin/python scripts/accept_local.py --source <pptx> --template <pptx> --out <thư mục ngoài repo>`
- LibreOffice: `/usr/bin/soffice` (Arch Linux, đã cài sẵn).

## Bản đồ code (`src/autoslide/`)
| File | Việc |
|---|---|
| `extract.py` | đọc slide cũ → khối (`s{slide}b{n}`), thứ tự đọc theo hàng, a:br/a:fld, SmartArt |
| `template.py` | đọc layout, font/giãn dòng/khoảng đoạn, mở .potx |
| `analyze.py` | đoán vai trò, dựng ≤3 phương án (thường / rải đều / thẻ / giữ bố cục sơ đồ `-2`), xếp theo số slide; AI chỉ chọn (`PlanChoice`) |
| `fit.py` | đo chữ (đã hiệu chỉnh với render), chia theo đoạn rồi theo câu |
| `build.py`, `build_media.py` | dựng slide, chia trang, slide chương, ảnh/bảng/nhóm/SmartArt, ô trích dẫn |
| `verify.py` | so chữ cũ/mới (cả chế độ dịch) |
| `render.py` | PDF, ảnh xem trước, `find_overflows` |
| `pipeline.py`, `__main__.py` | nối các bước, dựng lại slide tràn 1 lần, báo cáo tiếng Việt |
| `ai/` | `claude.py`, `gemini.py`, `fake.py`, `factory.py`, `schema.py`; `cache.py` lưu kế hoạch (không lưu chữ) |

## Tài liệu khác
- Spec: `docs/superpowers/specs/2026-11-12-auto-slide-design.md` · Plan 1: `docs/superpowers/plans/2026-11-12-restyle-engine.md`
- Nhật ký từng phiên: `docs/sessions/` (mới nhất ở cuối danh sách)
