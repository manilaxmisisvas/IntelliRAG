export type Chat = { id: string; title: string; is_pinned: boolean };
export type Doc = {
  id: string;
  filename: string;
  file_type: string;
  file_size: number;
  created_at: number;
  status: string;
  error_message: string | null;
  chunk_count: number;
};
export type Source = {
  position: number;
  filename: string;
  section_heading: string;
  page_number: number;
  source_excerpt: string;
};
export type Mode = "documents" | "general";
export type Message = {
  id: string;
  role: "assistant" | "user";
  content: string;
  status: string;
  sources?: Source[];
  rating?: number;
  mode: Mode;
  scope?: string[];
};
export type Theme = "light" | "dark" | "system";
export type System = {
  services: Record<string, boolean>;
  model: string;
  rerank_provider: "pinecone" | "cohere" | "none";
  rerank_model: string | null;
  extensions: string[];
  max_mb: number;
};
export type Prompt = {
  conversation_id: string;
  question: string;
  document_ids: string[];
  mode: Mode;
};
const key = "intellirag.session";
const sid =
  localStorage.getItem(key) ||
  Array.from(crypto.getRandomValues(new Uint8Array(32)), (n) =>
    n.toString(16).padStart(2, "0"),
  ).join("");
localStorage.setItem(key, sid);
export class ApiError extends Error {
  constructor(
    message: string,
    public code: number,
    public retry = 0,
  ) {
    super(message);
  }
}
async function request(
  path: string,
  method: string,
  data?: unknown,
  signal?: AbortSignal,
) {
  const r = await fetch("/api/v1/" + path, {
    method,
    headers: { "Content-Type": "application/json", "X-Session-ID": sid },
    body: JSON.stringify(data),
    signal,
  });
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw new ApiError(
      e.message || "The server could not complete the request.",
      r.status,
      e.retry_after,
    );
  }
  return r;
}
export async function api<T = unknown>(
  path: string,
  method = "GET",
  data?: unknown,
): Promise<T> {
  return (await request(path, method, data)).json();
}
export async function stream(
  prompt: Prompt,
  signal: AbortSignal,
  update: (
    event: string,
    data: {
      stage?: string;
      text?: string;
      message?: string;
      sources?: Source[];
      message_id?: string;
    },
  ) => void,
) {
  const res = await request("chat/stream", "POST", prompt, signal);
  if (!res.body) throw Error("Streaming is unavailable in this browser.");
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) throw Error("The stream was interrupted.");
      buffer += value;
      const parts = buffer.split(/\r?\n\r?\n/);
      buffer = parts.pop()!;
      for (const part of parts) {
        const [name, line] = part.split(/\r?\n/);
        if (!line?.startsWith("data:")) continue;
        const data = JSON.parse(line.slice(5)),
          event = name.slice(6).trim();
        if (event === "error")
          throw new ApiError(data.message, data.status, data.retry_after);
        update(event, data);
        if (event === "done") return;
      }
    }
  } finally {
    await reader.cancel().catch(() => undefined);
  }
}
export async function upload(file: File, onProgress: (p: number) => void) {
  return new Promise<Doc>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/v1/documents/upload");
    xhr.timeout = 280000;
    xhr.responseType = "json";
    xhr.setRequestHeader("X-Session-ID", sid);
    xhr.setRequestHeader("X-File-Name", encodeURIComponent(file.name));
    xhr.setRequestHeader(
      "Content-Type",
      file.type || "application/octet-stream",
    );
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable)
        onProgress(Math.floor((100 * event.loaded) / event.total));
    };
    xhr.upload.onload = () => onProgress(100);
    xhr.onerror = () =>
      reject(
        Error("Connection lost. Check your library before uploading again."),
      );
    xhr.ontimeout = () =>
      reject(Error("Extraction timed out. Try uploading a smaller file."));
    xhr.onload = () => {
      if (xhr.status === 202 && xhr.response?.id) resolve(xhr.response);
      else
        reject(
          new ApiError(
            xhr.response?.message ||
              (xhr.status === 413
                ? "File exceeds the upload limit."
                : "Unable to process this file."),
            xhr.status,
          ),
        );
    };
    xhr.send(file);
  });
}
