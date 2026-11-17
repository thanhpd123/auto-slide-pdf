# Auto Slide — quy tắc cho Claude

## Dự án là gì
Trang web (giao diện **tiếng Việt**) giúp **mọi người**, kể cả người **không biết gì về AI hay prompt**, làm slide đẹp. Không nhắm riêng ngành nào. Người dùng điền vài thứ, tải file lên, bấm một nút và nhận `.pptx`. Phần mềm tự ghép prompt và tự chạy AI.

- Thiết kế đầy đủ: `docs/superpowers/specs/2026-11-12-auto-slide-design.md`. **Đọc file này trước khi làm bất cứ việc gì.**
- Bộ mẫu riêng của chủ dự án (slide cũ, template, kết quả làm tay, prompt gốc) nằm **ngoài repo** ở `D:\File\ppt`. Đây là tài liệu độc quyền của một bác sĩ, **chỉ dùng để tham khảo và học cách làm**, đọc trên máy để thử nghiệm (xem quy tắc 8). Đừng thiết kế sản phẩm riêng cho bác sĩ.
- Quy trình làm đẹp slide: skill `restyling-pptx-with-template` (trong `.claude/skills/`).

## Đã chốt với chủ dự án
- Hai chế độ: **B "Làm đẹp slide cũ" làm trước**, A "Làm slide mới" (chủ đề, đối tượng nghe, thời lượng, tài liệu tham khảo) làm sau.
- Ngôn ngữ slide do người dùng chọn. **Chế độ B cũng dịch được** (mặc định giữ nguyên ngôn ngữ gốc). Giao diện web bằng tiếng Việt.
- Bán cho bất kỳ ai. **Người dùng tự trả tiền AI bằng key của mình**, phần mềm hướng dẫn đăng ký, dẫn link thẳng tới trang thanh toán và trang lấy key. Mặc định có bản miễn phí dùng Gemini API free của chủ dự án, model **Gemma 4 31B**.
- Template: kết hợp (1) thư viện tự làm, (2) nguồn có giấy phép cho phép thương mại và phân phối lại, (3) dẫn link để người dùng tự tải. **Không crawl** template từ các trang cấm phân phối lại.
- Chủ dự án muốn xem mockup giao diện **sau**, đừng tự đề xuất lại lúc này.

## Quy tắc bắt buộc
1. **Không bao giờ để AI viết lại, bịa hoặc sửa câu chữ, số liệu hay trích dẫn của người dùng.** Ở chế độ B, AI chỉ trả về JSON (mã khối, layout, chỗ chia). Code mới là bên chép chữ gốc. Luôn có bước code so khớp chữ cũ với chữ mới. **Ngoại lệ duy nhất: dịch** khi người dùng chọn ngôn ngữ khác. Khi đó dịch sát, giữ nguyên số liệu, tên riêng (thuốc, người, tổ chức…) và trích dẫn, và code kiểm chứng những thứ này còn đủ (spec mục 2.1).
2. **Code làm việc máy móc, AI làm việc cần suy nghĩ.** Code lo đọc, đổ, đo tràn, render, crop. AI lo hiểu vai trò khối chữ, chọn layout, chọn chỗ chia, gợi ý ảnh. Mọi tính năng phải chạy được với model nhỏ miễn phí (Gemma), không chỉ với Claude.
3. Không thu nhỏ chữ để nhét vừa khung. Nếu tràn thì chia slide.
4. Ảnh và template phải rõ giấy phép, kèm `credits.txt`.
5. Không lưu tài liệu người dùng lâu dài. Không lưu key AI trên server.
6. Chữ người dùng nhìn thấy phải là tiếng Việt dễ hiểu, không dùng thuật ngữ kỹ thuật trần như "prompt", "token", "API" mà không giải thích.
7. Không sửa các file gốc trong `D:\File\ppt`.
8. **Tuyệt đối không đưa bất cứ thứ gì trong bộ mẫu `D:\File\ppt` lên git hay GitHub**: slide, template của hội nghị, ảnh, kết quả, prompt có tên file, và cả **tên bài, tên hội nghị, tên bệnh viện, chữ hoặc số liệu trích từ slide** trong code, tài liệu, test, commit message. Test và ví dụ chỉ dùng dữ liệu tự tạo. Muốn thử bằng bộ mẫu thật thì đọc trực tiếp từ `D:\File\ppt` hoặc biến môi trường, không chép vào repo.

## Làm việc nhiều phiên (bắt buộc)
- **Đầu phiên:** đọc `docs/STATUS.md` trước tiên. Chỉ mở spec/plan/nhật ký cũ khi cần cho việc đang làm, và chỉ đọc đoạn liên quan.
- **Cuối mỗi phiên, kể cả phiên ngắn hoặc bị dừng giữa chừng:**
  1. Ghi `docs/sessions/YYYY-MM-DD_phien-N.md`, tối đa ~40 dòng: kết quả, quyết định của chủ dự án, quyết định kỹ thuật tự đưa ra, bài học, việc dở dang.
  2. Cập nhật `docs/STATUS.md`: trạng thái, câu hỏi chờ chủ dự án, việc tiếp theo.
  3. Commit cả hai.
- Chủ dự án báo sắp tắt máy hoặc hết giờ thì **ghi tài liệu ngay** trước khi làm gì khác.
- **Tiết kiệm token mà không giảm chất lượng:**
  - Chạy test theo file hoặc `-k`. Chỉ chạy cả bộ (~2 phút) trước khi commit.
  - Output dài thì ghi ra file rồi đọc phần cuối.
  - Đọc file bằng offset/limit hoặc Grep, không đọc lại cả file vừa sửa.
  - Patch dài thì ghi script ra thư mục nháp rồi chạy, tránh heredoc dài.
  - Nghiệm thu bằng `scripts/accept_local.py`, không viết script mới.
- Vẫn giữ kỷ luật: test hỏng trước rồi mới sửa (TDD). Xem ảnh render khi đụng tới bố cục.

## Cách làm việc với chủ dự án
- Trả lời bằng **tiếng Việt**, ngắn gọn, ít thuật ngữ, **không giải thích lan man**: nói kết quả, việc còn lại, câu cần chủ dự án trả lời.
- Chủ dự án hay gõ tiếng Việt không dấu, nên hiểu theo ngữ cảnh.
- Commit thì được. **Hỏi trước khi push** lên GitHub (`origin` = https://github.com/thanhpd123/auto-slide-pdf.git).
