export default function KeyGuide() {
  return (
    <div className="page guide">
      <h1>Cách lấy key Claude</h1>
      <p className="lead">
        Key là một dãy ký tự giống mật khẩu, cho phép phần mềm dùng AI Claude thay bạn. Tiền dùng AI trừ thẳng vào tài
        khoản của bạn ở Anthropic (công ty làm ra Claude), không qua Auto Slide.
      </p>

      <ol className="guide-steps">
        <li>
          <h2>Tạo tài khoản</h2>
          <p>
            Mở <a href="https://platform.claude.com/" target="_blank" rel="noreferrer">platform.claude.com</a> và đăng
            ký bằng email hoặc tài khoản Google.
          </p>
        </li>
        <li>
          <h2>Nạp tiền</h2>
          <p>
            Vào trang <a href="https://platform.claude.com/settings/billing" target="_blank" rel="noreferrer">Billing</a>,
            thêm thẻ Visa hoặc Mastercard rồi nạp số tiền nhỏ nhất (khoảng 5 USD). Một bộ 30 slide thường tốn chưa tới
            một phần mười số đó.
          </p>
        </li>
        <li>
          <h2>Tạo key</h2>
          <p>
            Vào trang <a href="https://platform.claude.com/settings/keys" target="_blank" rel="noreferrer">API keys</a>,
            bấm <b>Create Key</b>, đặt tên bất kỳ (ví dụ "auto-slide"), rồi bấm <b>Copy</b>. Key chỉ hiện một lần, hãy
            dán ngay ở bước sau.
          </p>
        </li>
        <li>
          <h2>Dán key vào Auto Slide</h2>
          <p>
            Ở bước 4 của trang <a href="#/lam-dep">Làm đẹp slide cũ</a>, chọn <b>Dùng key Claude của tôi</b> và dán key
            vào ô. Tick <b>Nhớ key trên máy này</b> nếu không muốn dán lại lần sau.
          </p>
        </li>
      </ol>

      <section className="safety">
        <h2>Giữ key an toàn</h2>
        <ul>
          <li>Không gửi key cho người khác. Ai có key đều tiêu được tiền trong tài khoản của bạn.</li>
          <li>Auto Slide chỉ dùng key trong lúc làm slide cho bạn, không lưu key trên máy chủ.</li>
          <li>Nghi bị lộ key thì vào trang API keys để xoá key cũ và tạo key mới.</li>
        </ul>
      </section>
    </div>
  );
}
