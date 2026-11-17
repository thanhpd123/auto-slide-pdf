export type Config = { free_available: boolean; free_per_day: number; max_mb: number; ttl_hours: number };

export type JobResult = {
  name: string;
  pptx: string;
  pdf: string | null;
  credits: string | null;
  bilingual: string | null;
  report_file: string;
  previews: string[];
  report: string;
  text_ok: boolean | null;
  split: [number, number][];
  flagged: [number, string][];
  fallback_slides: number[];
  slide_count: number;
};

export type Job = {
  id: string;
  status: "cho" | "dang-chay" | "xong" | "loi";
  steps: string[];
  error: string | null;
  result: JobResult | null;
};

export type JobOptions = {
  target_lang: string | null;
  keep_terms: string[];
  add_images: boolean;
  export_pdf: boolean;
};

async function detail(r: Response): Promise<string> {
  try {
    const body = await r.json();
    if (typeof body.detail === "string") return body.detail;
  } catch {
    /* không phải JSON */
  }
  return "Không kết nối được tới máy chủ. Hãy kiểm tra mạng rồi thử lại.";
}

export async function getConfig(): Promise<Config> {
  const r = await fetch("/api/config");
  if (!r.ok) throw new Error(await detail(r));
  return r.json();
}

export async function createJob(
  source: File,
  template: File,
  options: JobOptions,
  ai: "free" | "claude",
  key: string,
): Promise<string> {
  const form = new FormData();
  form.append("source", source);
  form.append("template", template);
  form.append("ai", ai);
  form.append("options", JSON.stringify(options));
  const headers: Record<string, string> = ai === "claude" ? { "X-Api-Key": key } : {};
  const r = await fetch("/api/jobs", { method: "POST", body: form, headers });
  if (!r.ok) throw new Error(await detail(r));
  return (await r.json()).id;
}

export async function getJob(id: string): Promise<Job> {
  const r = await fetch(`/api/jobs/${encodeURIComponent(id)}`);
  if (!r.ok) throw new Error(await detail(r));
  return r.json();
}
