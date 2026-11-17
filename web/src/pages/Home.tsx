export default function Home() {
  return (
    <div className="page home">
      <section className="hero">
        <div className="hero-text">
          <h1>Slide cũ của bạn, khoác áo mới.</h1>
          <p className="lead">
            Tải lên bộ slide đang có và một mẫu thiết kế bạn thích. Auto Slide xếp lại từng trang cho gọn, đẹp, đúng
            mẫu. Chữ và số liệu của bạn được giữ nguyên từng chữ.
          </p>
          <a className="btn btn-primary btn-lg" href="#/lam-dep">
            Làm đẹp slide cũ
          </a>
          <p className="hint">Không cần biết gì về AI. Mất vài phút cho một bộ 30 slide.</p>
        </div>
        <BeforeAfter />
      </section>

      <section className="choices" aria-label="Chọn việc cần làm">
        <a className="choice" href="#/lam-dep">
          <strong>Làm đẹp slide cũ</strong>
          <span>Đã có nội dung, chỉ cần đẹp hơn và theo đúng mẫu của hội nghị, công ty hay lớp học.</span>
        </a>
        <div className="choice choice-off" aria-disabled="true">
          <strong>
            Làm slide mới <em className="soon">Sắp có</em>
          </strong>
          <span>Nhập chủ đề, người nghe và thời lượng, kèm tài liệu tham khảo. Phần mềm soạn bộ slide cho bạn.</span>
        </div>
      </section>

      <section className="how">
        <h2>Bạn làm gì, máy làm gì</h2>
        <ol className="how-list">
          <li>
            <b>Bạn tải lên</b> bộ slide cũ (.pptx) và một mẫu thiết kế (.pptx hoặc .potx).
          </li>
          <li>
            <b>Máy đọc từng trang</b>, nhờ AI chọn bố cục hợp nhất, rồi chép nguyên văn chữ của bạn sang mẫu mới.
          </li>
          <li>
            <b>Trang nào quá nhiều chữ</b> sẽ được tách làm hai, không thu nhỏ chữ cho vừa.
          </li>
          <li>
            <b>Bạn xem trước</b> từng slide, tải file về và chỉnh tiếp trong PowerPoint nếu muốn.
          </li>
        </ol>
      </section>
    </div>
  );
}

const LINES = [
  "Tỉ lệ cải thiện 72% sau 6 tháng",
  "Nhóm can thiệp: 120 người",
  "Nhóm chứng: 118 người",
  "Không có tác dụng phụ nặng",
];

// cùng một nội dung, chỉ khác cách trình bày: đúng điều sản phẩm hứa
function BeforeAfter() {
  return (
    <div className="ba" aria-hidden="true">
      <div className="ba-slide ba-old">
        <div className="old-title">Kết quả nghiên cứu năm nay</div>
        <ul>
          {LINES.map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ul>
      </div>
      <div className="ba-arrow" />
      <div className="ba-slide ba-new">
        <div className="new-band" />
        <div className="new-title">Kết quả nghiên cứu năm nay</div>
        <ul className="new-body">
          {LINES.map((t) => (
            <li key={t}>{t}</li>
          ))}
        </ul>
        <div className="new-foot" />
      </div>
    </div>
  );
}
