# STATUS — đọc file này đầu tiên mỗi phiên

Cập nhật: 2026-11-17 · Nhánh làm việc: `feat/restyle-engine` (chưa push; `main` trên GitHub chỉ có tài liệu)

## Đang ở đâu
- Xong **bộ máy chế độ B "Làm đẹp slide cũ"** (CLI, chưa có web). 139 test pass (`python -m pytest -q`, ~2 phút; có test render cần LibreOffice).
- Nghiệm thu trên bộ mẫu thật **chỉ bằng luật dự phòng (không AI)**: 30 slide gốc → 48 slide (gồm 5 slide chương), chữ khớp 100%, render không tràn.
- Gemma thật (`gemma-4-31b-it`, đã xác minh tồn tại) chỉ mới thử với dữ liệu tự sinh: đúng nhưng chậm 40–75 s/slide; không xem được ảnh (để `supports_images=False`).

## Chờ chủ dự án quyết (đừng tự làm)
1. **Có gửi slide thật của bác sĩ lên Gemma free (Google có thể dùng dữ liệu) không?** Chưa đồng ý → mọi lần chạy AI chỉ dùng dữ liệu tự sinh.
2. **Push nhánh `feat/restyle-engine` lên GitHub?** Phải hỏi trước.
3. **Cho phép thu nhỏ chữ tối đa ~10%?** (hiện cấm hẳn; bản làm tay ~31 slide vs máy 43 slide nội dung).

## Việc tiếp theo (theo thứ tự)
1. Chạy demo CLI với Gemma trên bộ slide tự sinh (`scripts/accept_local.py --ai gemini --synthetic`) và cho chủ dự án xem.
2. Kế hoạch 2: trang web (giao diện tiếng Việt, upload, hàng đợi, trang hướng dẫn lấy key, thư viện template, Docker) — viết plan trước.
3. Chưa hỗ trợ: template nhiều slide master; chế độ A "Làm slide mới".

## Cách chạy nhanh
- Cài: `pip install -e ".[dev]"`; key trong `.env` (xem `.env.example`; `.env` bị gitignore).
- CLI: `python -m autoslide restyle --source CU.pptx --template MAU.pptx --out THU_MUC --ai gemini|claude [--model M] [--lang en] [--pdf] [--no-images] [--workers 3] [--no-cache]`
- Nghiệm thu không AI trên máy: `python scripts/accept_local.py --source <pptx> --template <pptx> --out <thư mục ngoài repo>`
- LibreOffice: `C:\Program Files\LibreOffice\program\soffice.exe` (đã cài).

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
