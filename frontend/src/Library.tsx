import {
  FileText,
  Trash2,
  RefreshCw,
  Upload,
  Check,
  LoaderCircle,
} from "lucide-react";
import { Button } from "./components/ui/button";
import { api, type Doc } from "./api";
import { useState } from "react";
export const busy = (d: Doc) => !["failed", "completed"].includes(d.status);
export default function Library({
  docs,
  maxMb,
  selected,
  toggle,
  choose,
  act,
  remove,
  close,
}: {
  docs: Doc[];
  maxMb?: number;
  selected: string[];
  toggle: (id: string) => void;
  choose: () => void;
  act: (op: () => Promise<unknown>) => void;
  remove: (d: Doc) => void;
  close: () => void;
}) {
  const [confirm, setConfirm] = useState("");
  return (
    <>
      <p className="muted">
        Select files to limit the next question. With no selection, all indexed
        files are searched.
      </p>
      <p className="muted mt-2 text-xs">
        We keep extracted text and metadata. Original files are discarded after
        processing. {maxMb && "Up to " + maxMb + " MB per file."}
      </p>
      <div className="my-5 space-y-2">
        {!docs.length && (
          <div className="empty">
            <FileText />
            <strong>Your library is empty</strong>
            <span>Upload a document to get started.</span>
          </div>
        )}
        {docs.map((d) => (
          <div className="file" key={d.id}>
            <div className="flex items-center gap-3">
              <button
                aria-label={"Select " + d.filename}
                aria-pressed={selected.includes(d.id)}
                className="selectfile"
                disabled={d.status !== "completed"}
                onClick={() => toggle(d.id)}
              >
                {selected.includes(d.id) ? <Check /> : <FileText />}
              </button>
              <details className="grow min-w-0">
                <summary>
                  <b className="break-all">{d.filename}</b>
                  <span className="text-xs muted flex items-center gap-1 mt-1">
                    {d.file_type.toUpperCase()} ·{" "}
                    {Math.ceil(d.file_size / 1024)} KB ·{" "}
                    {busy(d) && <LoaderCircle className="spin" />}
                    {d.status} · {d.chunk_count} chunks
                  </span>
                </summary>
                <p className="mt-2 muted">
                  Uploaded {new Date(d.created_at).toLocaleString()} ·{" "}
                  {d.file_size.toLocaleString()} bytes
                </p>
              </details>
              {d.status === "failed" && (
                <Button
                  size="icon"
                  variant="ghost"
                  aria-label="Retry"
                  onClick={() =>
                    act(() => api("documents/" + d.id + "/retry", "POST"))
                  }
                >
                  <RefreshCw />
                </Button>
              )}
              <Button
                variant="ghost"
                size="icon"
                aria-label="Delete document"
                onClick={() => setConfirm(d.id)}
              >
                <Trash2 />
              </Button>
            </div>
            {d.error_message && <p className="error">{d.error_message}</p>}
            {confirm === d.id && (
              <div className="mt-3">
                Permanently delete extracted text, metadata, vectors and source
                excerpts?
                <div className="flex justify-end gap-2 mt-2">
                  <Button variant="ghost" onClick={() => setConfirm("")}>
                    Cancel
                  </Button>
                  <Button
                    variant="destructive"
                    onClick={() => {
                      remove(d);
                      setConfirm("");
                    }}
                  >
                    Delete
                  </Button>
                </div>
              </div>
            )}
          </div>
        ))}
      </div>
      <div className="flex justify-between">
        <Button variant="outline" onClick={choose}>
          <Upload />
          Upload files
        </Button>
        <Button onClick={close}>Done</Button>
      </div>
    </>
  );
}
