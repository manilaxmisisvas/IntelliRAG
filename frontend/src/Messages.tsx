import { lazy, Suspense, useState } from "react";
import { Check, Copy, ThumbsDown, ThumbsUp } from "lucide-react";
import { type Message, api } from "./api";
import { Button } from "./components/ui/button";
const Answer = lazy(() => import("./Answer"));
export function Messages({
  messages,
  act,
}: {
  messages: Message[];
  act: (f: () => Promise<unknown>) => void;
}) {
  const [copied, setCopied] = useState("");
  return messages.map((m) =>
    m.role === "user" ? (
      <div className="question" key={m.id}>
        {m.content}
      </div>
    ) : (
      <article key={m.id}>
        <div className="flex items-center gap-2 font-semibold mb-2">
          <img src="/mark.svg" width="23" />
          IntelliRAG{" "}
          {m.mode === "general" && <span className="tag">General chat</span>}
        </div>
        <Suspense
          fallback={<div className="whitespace-pre-wrap">{m.content}</div>}
        >
          <Answer text={m.content} />
        </Suspense>
        {m.sources?.map((s) => (
          <details className="source" key={s.position}>
            <summary>
              [{s.position}] {s.filename}
              {!!s.page_number && " · p. " + s.page_number} {s.section_heading}
            </summary>
            <p className="mt-2 whitespace-pre-wrap">{s.source_excerpt}</p>
          </details>
        ))}
        {m.status === "completed" && (
          <div className="flex mt-2 muted">
            {[ThumbsUp, ThumbsDown].map((Icon, i) => (
              <Button
                key={i}
                size="icon"
                variant="ghost"
                aria-label={i ? "Dislike" : "Like"}
                aria-pressed={m.rating === (i ? -1 : 1)}
                onClick={() =>
                  act(() =>
                    api("messages/" + m.id + "/feedback", "POST", {
                      rating: i ? -1 : 1,
                    }),
                  )
                }
              >
                <Icon />
              </Button>
            ))}
            <Button
              size="icon"
              variant="ghost"
              aria-label="Copy answer"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(m.content);
                  setCopied(m.id);
                  setTimeout(() => setCopied(""), 1600);
                } catch {
                  setCopied("error");
                }
              }}
            >
              {copied === m.id ? <Check /> : <Copy />}
            </Button>
            {copied === "error" && "Clipboard access denied"}
          </div>
        )}
      </article>
    ),
  );
}
