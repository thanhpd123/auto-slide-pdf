import { useEffect, useRef, useState } from "react";
import { createJob, getConfig, type Config } from "../api";

const LANGS: [string, string][] = [
  ["", "Giữ nguyên ngôn ngữ của slide gốc"],
  ["vi", "Tiếng Việt"],
  ["en", "Tiếng Anh"],
  ["fr", "Tiếng Pháp"],
  ["de", "Tiếng Đức"],
  ["es", "Tiếng Tây Ban Nha"],
  ["ja", "Tiếng Nhật"],
  ["ko", "Tiếng Hàn"],
  ["zh", "Tiếng Trung"],
];

const KEY_STORE = "autoslide.claudeKey";

function readKey(): string {
  try {
    return localStorage.getItem(KEY_STORE) ?? "";
  } catch {
    return "";
  }
}

function writeKey(key: string | null) {
  try {
    if (key) localStorage.setItem(KEY_STORE, key);
    else localStorage.removeItem(KEY_STORE);
  } catch {
    /* trình duyệt chặn lưu: bỏ qua */
  }
}

export default function Restyle() {
  const [config, setConfig] = useState<Config | null>(null);
  const [source, setSource] = useState<File | null>(null);
  const [template, setTemplate] = useState<File | null>(null);
  const [lang, setLang] = useState("");
  const [terms, setTerms] = useState("");
  const [images, setImages] = useState(true);
  const [pdf, setPdf] = useState(false);
  const [ai, setAi] = useState<"free" | "claude">("free");
  const [key, setKey] = useState(readKey);
  const [remember, setRemember] = useState(() => readKey() !== "");
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    getConfig()
      .then((c) => {
        setConfig(c);
        if (!c.free_available) setAi("claude");
      })
      .catch(() => setError("Chưa kết nối được tới máy xử lý. Hãy chắc rằng đã chạy npm run dev."));
  }, []);

  const keyMissing = ai === "claude" && !key.trim();
  // bước đang chờ người dùng: 1, 2, rồi 4 nếu còn thiếu key (bước 3 không bắt buộc)
  const step = !source ? 1 : !template ? 2 : keyMissing ? 4 : 0;
  const ready = source && template && !keyMissing && !sending;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!source || !template) return;
    setError(null);
    setSending(true);
    writeKey(ai === "claude" && remember ? key.trim() : null);
    try {
      const id = await createJob(
        source,
        template,
        {
          target_lang: lang || null,
          keep_terms: terms.split(/[\n,;]/).map((t) => t.trim()).filter(Boolean),
          add_images: images,
          export_pdf: pdf,
        },
        ai,
        key.trim(),
      );
      location.hash = `/viec/${id}`;
    } catch (err) {
      setError((err as Error).message);
      setSending(false);
    }
  }

  return (
    <form className="page wizard" onSubmit={submit}>
      <h1>Làm đẹp slide cũ</h1>
      <p className="lead">Bốn bước, rồi bấm nút ở cuối trang. Máy sẽ làm phần còn lại.</p>

      <Step n={1} title="Tải lên bộ slide cũ" current={step === 1} done={!!source}>
        <FileDrop
          accept=".pptx"
          file={source}
          onFile={setSource}
          empty="Kéo file .pptx vào đây, hoặc bấm để chọn"
          note={config ? `Tối đa ${config.max_mb} MB. File .ppt đời cũ: mở bằng PowerPoint rồi lưu lại thành .pptx.` : undefined}
        />
      </Step>

      <Step n={2} title="Chọn mẫu thiết kế (template)" current={step === 2} done={!!template}>
        <FileDrop
          accept=".pptx,.potx"
          file={template}
          onFile={setTemplate}
          empty="Kéo file mẫu .pptx hoặc .potx vào đây"
          note="Mẫu của hội nghị, công ty, trường học hay bất kỳ mẫu nào bạn thích."
        />
        <p className="aside">
          Chưa có mẫu? <a href="#/tim-template">Xem nơi tải mẫu đẹp, miễn phí</a>.
        </p>
      </Step>

      <Step n={3} title="Tuỳ chọn" current={false} done={false}>
        <label className="field">
          <span>Ngôn ngữ của slide mới</span>
          <select value={lang} onChange={(e) => setLang(e.target.value)}>
            {LANGS.map(([v, label]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </select>
        </label>
        {lang && (
          <label className="field">
            <span>Những từ không được dịch (mỗi dòng một từ)</span>
            <textarea
              rows={3}
              value={terms}
              onChange={(e) => setTerms(e.target.value)}
              placeholder={"Tên riêng, tên sản phẩm, từ viết tắt…"}
            />
            <small>Số liệu, tên người và trích dẫn luôn được giữ nguyên. Bạn sẽ nhận thêm một file đối chiếu song ngữ.</small>
          </label>
        )}
        <label className="check">
          <input type="checkbox" checked={images} onChange={(e) => setImages(e.target.checked)} />
          <span>
            Thêm ảnh minh hoạ cho slide ít chữ
            <small>Ảnh lấy từ Wikimedia Commons, được phép dùng, có ghi nguồn.</small>
          </span>
        </label>
        <label className="check">
          <input type="checkbox" checked={pdf} onChange={(e) => setPdf(e.target.checked)} />
          <span>Xuất thêm file PDF</span>
        </label>
      </Step>

      <Step n={4} title="Chọn AI sẽ giúp xếp bố cục" current={step === 4} done={false}>
        <div className="ai-options" role="radiogroup">
          <label className={`ai-card ${ai === "free" ? "on" : ""} ${config && !config.free_available ? "off" : ""}`}>
            <input
              type="radio"
              name="ai"
              checked={ai === "free"}
              disabled={!!config && !config.free_available}
              onChange={() => setAi("free")}
            />
            <span className="ai-name">Miễn phí</span>
            <span className="ai-desc">
              {config && !config.free_available
                ? "Đang tạm đóng."
                : `Dùng AI Gemma của Google. ${config ? `Tối đa ${config.free_per_day} lần mỗi ngày.` : ""} Chậm hơn, khoảng 1 phút mỗi slide.`}
            </span>
          </label>
          <label className={`ai-card ${ai === "claude" ? "on" : ""}`}>
            <input type="radio" name="ai" checked={ai === "claude"} onChange={() => setAi("claude")} />
            <span className="ai-name">Dùng key Claude của tôi</span>
            <span className="ai-desc">Nhanh và khéo hơn. Bạn tự trả tiền cho Anthropic, thường vài nghìn đến vài chục nghìn đồng cho một bộ slide.</span>
          </label>
        </div>

        {ai === "free" && (
          <p className="warn">
            Bản miễn phí gửi chữ trên slide sang Google, và Google có thể dùng dữ liệu này để cải thiện AI của họ. Đừng
            dùng bản miễn phí cho slide có thông tin riêng tư như tên, hồ sơ bệnh nhân hay số liệu mật.
          </p>
        )}

        {ai === "claude" && (
          <div className="keybox">
            <label className="field">
              <span>
                Key Claude <small>(một dãy ký tự bắt đầu bằng sk-ant-, giống như mật khẩu để dùng AI)</small>
              </span>
              <input
                type="password"
                autoComplete="off"
                spellCheck={false}
                value={key}
                onChange={(e) => setKey(e.target.value)}
                placeholder="sk-ant-..."
              />
            </label>
            <label className="check">
              <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
              <span>
                Nhớ key trên máy này
                <small>Key chỉ lưu trong trình duyệt của bạn, máy chủ không lưu.</small>
              </span>
            </label>
            <p className="aside">
              Chưa có key? <a href="#/huong-dan-key">Xem cách lấy key trong 5 phút</a>.
            </p>
          </div>
        )}
      </Step>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <div className="submit-row">
        <button className="btn btn-primary btn-lg" type="submit" disabled={!ready}>
          {sending ? "Đang gửi file…" : "Tạo slide mới"}
        </button>
        {!ready && !sending && (
          <span className="hint">
            {!source ? "Cần tải slide cũ ở bước 1." : !template ? "Cần chọn mẫu ở bước 2." : "Cần dán key Claude ở bước 4."}
          </span>
        )}
      </div>
    </form>
  );
}

function Step(props: { n: number; title: string; current: boolean; done: boolean; children: React.ReactNode }) {
  return (
    <section className={`step ${props.current ? "current" : ""} ${props.done ? "done" : ""}`}>
      <h2>
        <span className="step-n">{props.done ? "✓" : props.n}</span>
        {props.title}
      </h2>
      <div className="step-body">{props.children}</div>
    </section>
  );
}

function size(bytes: number): string {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function FileDrop(props: {
  accept: string;
  file: File | null;
  onFile: (f: File) => void;
  empty: string;
  note?: string;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const exts = props.accept.split(",");
  const [bad, setBad] = useState<string | null>(null);

  function take(f: File | undefined) {
    if (!f) return;
    if (!exts.some((x) => f.name.toLowerCase().endsWith(x))) {
      setBad(`File "${f.name}" không phải ${exts.join(" hoặc ")}.`);
      return;
    }
    setBad(null);
    props.onFile(f);
  }

  return (
    <div>
      <button
        type="button"
        className={`drop ${over ? "over" : ""} ${props.file ? "has" : ""}`}
        onClick={() => input.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          take(e.dataTransfer.files[0]);
        }}
      >
        {props.file ? (
          <>
            <span className="drop-file">{props.file.name}</span>
            <span className="drop-sub">
              {size(props.file.size)} · bấm để đổi file khác
            </span>
          </>
        ) : (
          <span>{props.empty}</span>
        )}
      </button>
      <input
        ref={input}
        type="file"
        accept={props.accept}
        hidden
        onChange={(e) => take(e.target.files?.[0])}
      />
      {bad && <p className="error small">{bad}</p>}
      {props.note && <p className="note">{props.note}</p>}
    </div>
  );
}
