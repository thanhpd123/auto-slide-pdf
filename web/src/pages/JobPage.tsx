import { useEffect, useState } from "react";
import { getJob, type Job, type JobResult } from "../api";

// "Đã chọn bố cục 3/7 slide…" → [3, 7]
function fraction(steps: string[]): [number, number] | null {
  for (let i = steps.length - 1; i >= 0; i--) {
    const m = steps[i].match(/(\d+)\/(\d+)/);
    if (m) return [Number(m[1]), Number(m[2])];
  }
  return null;
}

export default function JobPage({ id }: { id: string }) {
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let stop = false;
    let timer: number | undefined;
    async function tick() {
      try {
        const j = await getJob(id);
        if (stop) return;
        setJob(j);
        setError(null);
        if (j.status === "cho" || j.status === "dang-chay") timer = window.setTimeout(tick, 1500);
      } catch (e) {
        if (stop) return;
        setError((e as Error).message);
        timer = window.setTimeout(tick, 4000);
      }
    }
    tick();
    return () => {
      stop = true;
      window.clearTimeout(timer);
    };
  }, [id]);

  if (!job) {
    return (
      <div className="page">
        <h1>Đang mở…</h1>
        {error && <p className="error">{error}</p>}
      </div>
    );
  }

  if (job.status === "loi") {
    return (
      <div className="page">
        <h1>Chưa làm được bộ slide này</h1>
        <p className="error" role="alert">
          {job.error}
        </p>
        <a className="btn btn-primary" href="#/lam-dep">
          Thử lại với file khác
        </a>
      </div>
    );
  }

  if (job.status === "xong" && job.result) return <Result result={job.result} />;

  const frac = fraction(job.steps);
  const pct = frac ? Math.round((frac[0] / frac[1]) * 100) : null;
  return (
    <div className="page working" aria-live="polite">
      <h1>{job.status === "cho" ? "Đang xếp hàng…" : "Đang làm slide…"}</h1>
      <p className="lead">
        Bạn có thể để trang này mở và làm việc khác. Khi xong, kết quả hiện ngay tại đây.
      </p>
      <div className="meter" role="progressbar" aria-valuenow={pct ?? undefined} aria-valuemin={0} aria-valuemax={100}>
        <div className={`meter-fill ${pct === null ? "indeterminate" : ""}`} style={pct !== null ? { width: `${pct}%` } : undefined} />
      </div>
      <ol className="steps-log">
        {collapse(job.steps).map((s, i, all) => (
          <li key={i} className={i === all.length - 1 ? "now" : ""}>
            {s}
          </li>
        ))}
      </ol>
      {error && <p className="note">Mất kết nối, đang thử lại…</p>}
    </div>
  );
}

// gộp các dòng "Đã chọn bố cục x/y" liên tiếp thành dòng mới nhất
function collapse(steps: string[]): string[] {
  const out: string[] = [];
  for (const s of steps) {
    const prev = out[out.length - 1];
    if (prev && /\d+\/\d+/.test(prev) && /\d+\/\d+/.test(s) && prev.replace(/\d+/g, "") === s.replace(/\d+/g, "")) {
      out[out.length - 1] = s;
    } else out.push(s);
  }
  return out;
}

function Result({ result: r }: { result: JobResult }) {
  const [open, setOpen] = useState<number | null>(null);
  useEffect(() => {
    if (open === null) return;
    const last = r.previews.length - 1;
    const on = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(null);
      else if (e.key === "ArrowLeft") setOpen(Math.max(0, open - 1));
      else if (e.key === "ArrowRight") setOpen(Math.min(last, open + 1));
    };
    addEventListener("keydown", on);
    return () => removeEventListener("keydown", on);
  }, [open, r.previews.length]);
  const issues = r.flagged.filter(([no]) => no > 0);
  const general = r.flagged.filter(([no]) => no === 0);
  const allFallback = r.fallback_slides.length > 0 && r.fallback_slides.length === r.slide_count;

  return (
    <div className="page result">
      <h1>Xong rồi</h1>
      <p className="lead">
        {r.previews.length} slide mới từ {r.slide_count} slide gốc.
        {r.text_ok === true && " Máy đã so lại: không mất, không thêm, không đổi chữ nào."}
        {r.text_ok === false && " Máy phát hiện có chữ bị lệch so với bản gốc, hãy xem báo cáo bên dưới."}
        {r.text_ok === null && " Bản dịch đi kèm file đối chiếu song ngữ để bạn soát lại."}
      </p>

      <div className="downloads">
        <a className="btn btn-primary btn-lg" href={r.pptx} download={`${r.name}-moi.pptx`}>
          Tải file PowerPoint
        </a>
        {r.pdf && (
          <a className="btn" href={r.pdf} download={`${r.name}-moi.pdf`}>
            Tải PDF
          </a>
        )}
        {r.bilingual && (
          <a className="btn" href={r.bilingual} target="_blank" rel="noreferrer">
            Xem đối chiếu song ngữ
          </a>
        )}
        {r.credits && (
          <a className="btn" href={r.credits} target="_blank" rel="noreferrer">
            Nguồn ảnh
          </a>
        )}
      </div>

      {allFallback && (
        <p className="warn">
          AI không trả lời được (key sai, hết tiền hoặc hết lượt), nên máy đã tự xếp bố cục theo cách đơn giản. Kết quả
          vẫn dùng được, nhưng có thể chưa đẹp bằng.
        </p>
      )}

      {(issues.length > 0 || general.length > 0) && (
        <section className="review">
          <h2>Nên xem lại</h2>
          <ul>
            {general.map(([, msg], i) => (
              <li key={`g${i}`}>{msg}</li>
            ))}
            {issues.map(([no, msg], i) => (
              <li key={i}>
                <b>Slide gốc {no}:</b> {msg}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <h2>Xem trước</h2>
        <div className="previews">
          {r.previews.map((src, i) => (
            <button key={src} type="button" className="thumb" onClick={() => setOpen(i)} aria-label={`Phóng to slide ${i + 1}`}>
              <img src={src} alt={`Slide ${i + 1}`} loading="lazy" />
              <span>{i + 1}</span>
            </button>
          ))}
        </div>
      </section>

      <details className="report">
        <summary>Báo cáo chi tiết</summary>
        <pre>{r.report}</pre>
      </details>

      <p className="aside">
        File được giữ 24 giờ rồi tự xoá. <a href="#/lam-dep">Làm bộ slide khác</a>
      </p>

      {open !== null && (
        <div className="lightbox" role="dialog" aria-modal="true" onClick={() => setOpen(null)}>
          <img src={r.previews[open]} alt={`Slide ${open + 1}`} />
          <div className="lb-bar" onClick={(e) => e.stopPropagation()}>
            <button type="button" className="btn" disabled={open === 0} onClick={() => setOpen(open - 1)}>
              Slide trước
            </button>
            <span>
              {open + 1} / {r.previews.length}
            </span>
            <button
              type="button"
              className="btn"
              disabled={open === r.previews.length - 1}
              onClick={() => setOpen(open + 1)}
            >
              Slide sau
            </button>
            <button type="button" className="btn" onClick={() => setOpen(null)}>
              Đóng
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
