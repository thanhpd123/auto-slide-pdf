# STATUS — đọc file này đầu tiên mỗi phiên

Cập nhật: 2026-11-17 (phiên 2) · Nhánh làm việc: `feat/restyle-engine` (chưa push; `main` trên GitHub chỉ có tài liệu)

## Đang ở đâu
- Sản phẩm cho **mọi đối tượng**; bộ mẫu `D:\File\ppt` chỉ để tham khảo (chủ dự án chốt 2026-11-17).
- Xong **bộ máy chế độ B "Làm đẹp slide cũ"** (CLI, chưa có web). 143 test pass (`python -m pytest -q`, ~2 phút; có test render cần LibreOffice).
- Phiên 2 sửa 3 lỗi: mất bảng nằm trong placeholder, chia slide ngay sau tiêu đề, đổ thân bài vào ô chữ nhỏ.
- Bộ mẫu thật, luật dự phòng: **chữ khớp 100%**, nhưng **~12 slide tràn/đè chữ** (STATUS cũ ghi "không tràn" là sai). Nguyên nhân chính: đoán nhầm tiêu đề trên slide nhiều tầng → nhiều câu nhét vào ô tiêu đề; code chưa đo tràn ô tiêu đề. Xem `docs/sessions/2026-11-17_phien-2.md`.
- Gemma thật (`gemma-4-31b-it`): demo bộ tự sinh ~3 phút/7 slide, chữ ĐẠT. Không xem được ảnh (`supports_images=False`).

## Chờ chủ dự án quyết (đừng tự làm)
1. **Sửa chất lượng bộ máy trước (tiêu đề, tràn, đè chữ) hay làm web trước?** Đề xuất: sửa bộ máy trước.
2. **Có gửi slide thật trong bộ mẫu lên Gemma free (Google có thể dùng dữ liệu) không?** Chưa đồng ý → mọi lần chạy AI chỉ dùng dữ liệu tự sinh.
3. **Push nhánh `feat/restyle-engine` lên GitHub?** Phải hỏi trước.
4. **Cho phép thu nhỏ chữ tối đa ~10%?** (hiện cấm hẳn).

## Việc tiếp theo (theo thứ tự, nếu chủ dự án chọn sửa bộ máy trước)
1. Đoán tiêu đề: ưu tiên dòng ngắn ở trên cùng; khối nhiều đoạn không được làm `title`. Đo tràn ô tiêu đề, tràn thì đưa phần thừa xuống thân bài.
2. Chữ viết tắt trình bày thành từng chữ cái lớn: không tách thành gạch đầu dòng riêng.
3. Slide giữ bố cục sơ đồ đè lên chữ: tách vùng.
4. Sau đó: Kế hoạch 2 trang web (viết plan trước); template nhiều master; chế độ A.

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
