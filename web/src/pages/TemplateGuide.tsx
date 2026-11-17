const SOURCES = [
  {
    name: "Microsoft Create",
    url: "https://create.microsoft.com/en-us/search?filters=powerpoint",
    note: "Mẫu chính chủ của PowerPoint, nhiều kiểu trang trọng. Có mẫu miễn phí và mẫu cho người dùng Microsoft 365.",
  },
  {
    name: "SlidesCarnival",
    url: "https://www.slidescarnival.com/",
    note: "Mẫu miễn phí, không cần đăng ký, tải về dạng PowerPoint. Đọc điều khoản của trang trước khi dùng.",
  },
  {
    name: "Slidesgo",
    url: "https://slidesgo.com/",
    note: "Rất nhiều mẫu đẹp. Bản miễn phí có điều kiện riêng, ví dụ phải ghi nguồn hoặc giới hạn lượt tải.",
  },
];

export default function TemplateGuide() {
  return (
    <div className="page guide">
      <h1>Tìm mẫu slide đẹp ở đâu</h1>
      <p className="lead">
        Nếu hội nghị, công ty hay trường học đã có mẫu riêng, hãy dùng mẫu đó. Nếu chưa, bạn có thể tải mẫu miễn phí ở
        các trang dưới đây rồi tải lên ở bước 2.
      </p>

      <ul className="sources">
        {SOURCES.map((s) => (
          <li key={s.name}>
            <a href={s.url} target="_blank" rel="noreferrer">
              {s.name}
            </a>
            <p>{s.note}</p>
          </li>
        ))}
      </ul>

      <section className="safety">
        <h2>Mẹo chọn mẫu</h2>
        <ul>
          <li>Chọn file PowerPoint (.pptx hoặc .potx). File Google Slides thì tải về dưới dạng PowerPoint trước.</li>
          <li>Mẫu nên có sẵn trang tiêu đề, trang nội dung có ô chữ lớn, và trang có ô ảnh.</li>
          <li>Mỗi trang web có điều khoản sử dụng riêng. Bạn tự tải về nên hãy làm đúng điều khoản của họ, ví dụ ghi nguồn.</li>
        </ul>
        <p className="aside">
          <a href="#/lam-dep">Quay lại làm slide</a>
        </p>
      </section>
    </div>
  );
}
