import { useState, useRef, useEffect, lazy, Suspense } from "react";
import {
  useQuery,
  useInfiniteQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  ArrowUp,
  Paperclip,
  PanelLeft,
  Square,
  Files,
  FileText,
  GitCompare,
  ScanSearch,
  X,
  ChevronDown,
  ArrowUpRight,
  LoaderCircle,
  Sparkles,
  MessagesSquare,
} from "lucide-react";
import { Dialog } from "./components/ui/dialog";
import { Button } from "./components/ui/button";
import { Sidebar, Themes, type Modal } from "./Sidebar";
import { Messages } from "./Messages";
import { Hero } from "./Hero";
import {
  api,
  stream,
  upload,
  ApiError,
  type Doc,
  type Chat,
  type Message,
  type System,
  type Mode,
  type Theme,
} from "./api";
const Library = lazy(() => import("./Library"));
const ideas = [
  [
    FileText,
    "Summarize",
    "Get the key takeaways",
    "Summarize the key takeaways from my documents.",
  ],
  [
    GitCompare,
    "Compare",
    "Find similarities and differences",
    "Compare the main similarities and differences across my documents.",
  ],
  [
    ScanSearch,
    "Extract details",
    "Find specific information",
    "Find the exact passages about ",
  ],
] as const;
const mobile = () => matchMedia("(max-width: 780px)").matches;
const err = (e: unknown) =>
  e instanceof Error ? e.message : "Request failed.";
const init = () => localStorage.getItem("chat") || "";

export default function App() {
  const client = useQueryClient();
  const restored = useRef("");
  const [notice, notify] = useState("");
  const [hidden, hide] = useState(mobile),
    [active, setActive] = useState(init),
    [modal, show] = useState<Modal>(""),
    [edit, setEdit] = useState<Chat>();
  const [search, setSearch] = useState(""),
    [query, setQuery] = useState(""),
    [input, type] = useState(""),
    [mode, setMode] = useState<Mode>("documents");
  const [selected, pick] = useState<string[]>([]),
    [transfers, progress] = useState<Record<string, number>>({}),
    [drag, setDrag] = useState(false);
  const [live, setLive] = useState<Message[]>([]),
    [stage, status] = useState(""),
    [error, report] = useState(""),
    [cool, setCool] = useState(0);
  const abort = useRef<AbortController | null>(null),
    file = useRef<HTMLInputElement>(null),
    box = useRef<HTMLTextAreaElement>(null),
    scroll = useRef<HTMLDivElement>(null),
    follow = useRef(true);
  const system = useQuery({
    queryKey: ["status"],
    queryFn: () => api<System>("system/status"),
  });
  const pref = useQuery({
    queryKey: ["theme"],
    queryFn: () => api<{ theme: Theme }>("settings"),
  });
  const theme = pref.data?.theme || "system";
  const chats = useInfiniteQuery({
    queryKey: ["chats", query],
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      api<Chat[]>(
        "conversations?q=" + encodeURIComponent(query) + "&offset=" + pageParam,
      ),
    getNextPageParam: (last, pages) =>
      last.length === 30 ? pages.length * 30 : undefined,
  });
  const items = chats.data?.pages.flat() || [];
  const history = useQuery({
    queryKey: ["history", active],
    enabled: !!active && !stage,
    queryFn: () => api<Message[]>("conversations/" + active + "/messages"),
  });
  const library = useQuery({
    queryKey: ["docs"],
    queryFn: () => api<Doc[]>("documents"),
    refetchInterval: (q) =>
      q.state.data?.some((d) => !["completed", "failed"].includes(d.status))
        ? 1800
        : false,
  });
  const docs = library.data || [],
    selectedDocs = docs.filter((d) => selected.includes(d.id)),
    processing = docs.some((d) => !["completed", "failed"].includes(d.status));
  const waiting =
    !!Object.keys(transfers).length ||
    selectedDocs.some((d) => d.status !== "completed");
  const messages = live.length ? live : history.data || [],
    welcome = !messages.length && !active;
  const refresh = () =>
    Promise.all(
      ["history", "chats", "docs"].map((k) =>
        client.invalidateQueries({
          queryKey: [k],
          refetchType:
            k === "history" && localStorage.getItem("chat") !== active
              ? "none"
              : "active",
        }),
      ),
    );
  async function act(op: () => Promise<unknown>) {
    try {
      report("");
      await op();
      await refresh();
    } catch (e) {
      report(err(e));
    }
  }
  function select(id: string) {
    if (abort.current) return;
    restored.current = "";
    notify("");
    setActive(id);
    localStorage.setItem("chat", id);
    setLive([]);
    type("");
    report("");
    pick([]);
    setMode("documents");
    follow.current = true;
    if (mobile()) hide(true);
  }
  useEffect(() => {
    if (history.error instanceof ApiError && history.error.code === 404)
      select("");
  }, [history.error]);
  useEffect(() => {
    if (
      !active ||
      restored.current === active ||
      !history.data ||
      !library.data
    )
      return;
    restored.current = active;
    const last = history.data.at(-1);
    if (!last) return;
    setMode(last.mode);
    const ids = (last.scope || []).filter((id) =>
      library.data.some((d) => d.id === id),
    );
    pick(ids);
    if (ids.length !== (last.scope || []).length)
      notify("The previous selection changed. Check your document scope.");
  }, [active, history.data, library.data]);
  useEffect(() => {
    const media = matchMedia("(max-width: 780px)");
    const update = () => hide(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  useEffect(() => {
    const t = setTimeout(() => setQuery(search), 220);
    return () => clearTimeout(t);
  }, [search]);
  useEffect(() => {
    if (cool) {
      const t = setTimeout(() => setCool(cool - 1), 1000);
      return () => clearTimeout(t);
    }
  }, [cool]);
  useEffect(() => {
    const media = matchMedia("(prefers-color-scheme: dark)");
    const apply = () =>
      document.documentElement.classList.toggle(
        "dark",
        theme === "dark" || (theme === "system" && media.matches),
      );
    apply();
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [theme]);
  useEffect(() => {
    if (!processing) return;
    let disposed = false,
      timer = 0;
    async function work() {
      let delay = 8000;
      try {
        const r = await api<{ worked: boolean }>("jobs/next", "POST");
        if (r.worked) delay = 350;
        await client.invalidateQueries({ queryKey: ["docs"] });
      } catch (e) {
        report(err(e));
        delay = 30000;
      }
      if (!disposed) timer = window.setTimeout(work, delay);
    }
    void work();
    return () => {
      disposed = true;
      clearTimeout(timer);
    };
  }, [processing, client]);
  useEffect(() => {
    const el = scroll.current;
    if (!el || !follow.current) return;
    el.scrollTop = el.scrollHeight;
  }, [messages, stage]);
  useEffect(() => {
    if (box.current) {
      box.current.style.height = "auto";
      box.current.style.height = box.current.scrollHeight + "px";
    }
  }, [input]);
  function setTheme(t: Theme) {
    client.setQueryData(["theme"], { theme: t });
    void act(() => api("settings", "PATCH", { theme: t }));
  }
  function toggle(id: string) {
    setMode("documents");
    pick((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    );
  }
  async function files(list: FileList | null) {
    if (!list) return;
    show("");
    report("");
    setMode("documents");
    for (const f of Array.from(list)) {
      const k = f.name;
      try {
        progress((p) => ({ ...p, [k]: 0 }));
        if (!f.size) throw Error("This file is empty.");
        if (system.data && f.size > system.data.max_mb * 1048576)
          throw Error("File exceeds the " + system.data.max_mb + " MB limit.");
        const doc = await upload(f, (n) => progress((p) => ({ ...p, [k]: n })));
        pick((p) => [...new Set([...p, doc.id])]);
        await client.invalidateQueries({ queryKey: ["docs"] });
      } catch (e) {
        report(k + " · " + err(e));
      } finally {
        progress((p) => {
          const n = { ...p };
          delete n[k];
          return n;
        });
      }
    }
  }
  async function send() {
    const q = input.trim();
    if (!q || stage || waiting || cool || abort.current) return;
    const ctrl = (abort.current = new AbortController());
    let id = active;
    follow.current = true;
    type("");
    report("");
    notify("");
    status("Preparing your question…");
    const answer: Message = {
      id: "stream",
      role: "assistant",
      mode,
      content: "",
      status: "streaming",
    };
    const prior: Message[] = [
      ...(history.data || []),
      { id: "pending", role: "user", mode, content: q, status: "completed" },
    ];
    setLive(prior);
    try {
      if (!id) {
        const c = await api<Chat>("conversations", "POST", {
          title: q.slice(0, 72),
        });
        id = c.id;
        setActive(id);
        localStorage.setItem("chat", id);
        void client.invalidateQueries({ queryKey: ["chats"] });
      }
      await stream(
        { question: q, conversation_id: id, document_ids: selected, mode },
        ctrl.signal,
        (event, d) => {
          if (event === "status") {
            status(d.message!);
            if (d.stage === "degraded") notify(d.message!);
          }
          if (event === "token") answer.content += d.text;
          if (event === "sources") answer.sources = d.sources;
          if (event === "done") {
            answer.id = d.message_id!;
            answer.status = "completed";
          }
          if (answer.content) setLive([...prior, { ...answer }]);
        },
      );
    } catch (e) {
      report(ctrl.signal.aborted ? "Generation stopped." : err(e));
      type(q);
      if (e instanceof ApiError) setCool(e.retry || 0);
    } finally {
      if (id)
        try {
          await client.fetchQuery({
            queryKey: ["history", id],
            queryFn: () => api<Message[]>("conversations/" + id + "/messages"),
          });
          setLive([]);
        } catch (e) {
          report(err(e));
        }
      else setLive([]);
      status("");
      abort.current = null;
      void client.invalidateQueries({ queryKey: ["chats"] });
    }
  }
  const problem =
    error ||
    [system, pref, chats, history, library].find((q) => q.error)?.error
      ?.message;
  const problemBox = problem && (
    <div className="error" role="alert">
      {problem}{" "}
      {cool > 0
        ? "Retry in " + cool + "s"
        : input.trim() && !modal && <button onClick={send}>Retry</button>}
      <button aria-label="Dismiss" onClick={() => report("")}>
        <X />
      </button>
    </div>
  );
  return (
    <div
      className={"shell " + (hidden ? "closed" : "")}
      onDragOver={(e) => {
        e.preventDefault();
        setDrag(true);
      }}
      onDrop={(e) => {
        e.preventDefault();
        setDrag(false);
        void files(e.dataTransfer.files);
      }}
    >
      {drag && (
        <div className="drop" onDragLeave={() => setDrag(false)}>
          Drop documents here
        </div>
      )}
      <Sidebar
        {...{ hidden, active, show, theme, setTheme, items, select }}
        collapse={() => hide(!hidden)}
        count={docs.length}
        query={search}
        search={setSearch}
        more={chats.hasNextPage ? () => void chats.fetchNextPage() : undefined}
        edit={(c, action) => {
          if (action === "pin")
            void act(() =>
              api("conversations/" + c.id + "/pin", "POST", {
                is_pinned: !c.is_pinned,
              }),
            );
          else {
            setEdit(c);
            show(action);
          }
        }}
      />
      <main>
        <header>
          {hidden && (
            <Button
              variant="ghost"
              size="icon"
              aria-label="Open sidebar"
              onClick={() => hide(false)}
            >
              <PanelLeft />
            </Button>
          )}
          <span className="truncate">
            {active
              ? items.find((c) => c.id === active)?.title || "Conversation"
              : "New chat"}
          </span>
          <button className="model" onClick={() => show("settings")}>
            <Sparkles />
            {system.data?.model
              .replace(/^gemini-/, "Gemini ")
              .replaceAll("-", " ") || "Gemini"}
            <ChevronDown />
          </button>
        </header>
        <div
          className={"canvas " + (welcome ? "welcome" : "")}
          ref={scroll}
          onScroll={(e) => {
            const el = e.currentTarget;
            follow.current =
              el.scrollHeight - el.scrollTop - el.clientHeight < 90;
          }}
        >
          {welcome ? (
            <div className="center">
              <Hero />
              <h1>Ask your documents</h1>
              <p className="subtitle">
                Upload files and get answers backed by sources.
              </p>
            </div>
          ) : (
            <section className="thread">
              <Messages messages={messages} act={act} />
              {stage && (
                <div className="flex gap-2 items-center muted" role="status">
                  <LoaderCircle className="spin" />
                  {stage}
                </div>
              )}
              {history.isFetching && !messages.length && (
                <LoaderCircle className="spin" />
              )}
            </section>
          )}
          {welcome && composer()}
        </div>
        {!welcome && composer()}
        <footer>
          IntelliRAG can make mistakes. Check important answers against your
          sources.
        </footer>
      </main>
      <input
        ref={file}
        hidden
        type="file"
        multiple
        accept={system.data?.extensions.map((x) => "." + x).join(",")}
        onChange={(e) => {
          void files(e.target.files);
          e.target.value = "";
        }}
      />
      {modal && (
        <Dialog
          title={
            {
              library: "Document library",
              settings: "Settings",
              about: "About IntelliRAG",
              rename: "Rename conversation",
              delete: "Delete conversation",
            }[modal]
          }
          close={() => show("")}
        >
          {problemBox}
          {modal === "library" && (
            <Suspense fallback="Loading…">
              <Library
                maxMb={system.data?.max_mb}
                docs={docs}
                selected={selected}
                toggle={toggle}
                choose={() => file.current?.click()}
                act={act}
                remove={(d) =>
                  void act(async () => {
                    await api("documents/" + d.id, "DELETE");
                    pick((p) => p.filter((i) => i !== d.id));
                  })
                }
                close={() => show("")}
              />
            </Suspense>
          )}
          {modal === "about" && (
            <p>
              IntelliRAG searches your documents by meaning and keyword,
              combines the rankings and uses Gemini to answer with sources. Your
              library and chats are tied to this browser. Clearing site data
              removes your access. Only upload files you can share with the
              configured providers.
            </p>
          )}
          {modal === "settings" && (
            <>
              <h3>Appearance</h3>
              <Themes {...{ theme, setTheme }} />
              <h3 className="mt-6">Configured services</h3>
              <p className="muted mb-3">
                Configuration only · {system.data?.max_mb} MB per file
              </p>
              {Object.entries(system.data?.services || {}).map(([k, v]) => (
                <div key={k} className="flex justify-between mb-1 capitalize">
                  {k === "reranker" ? "Reranker" : k.replace("_", " ")}
                  <span className="muted">{v ? "Configured" : "Not set"}</span>
                </div>
              ))}
              {system.data?.rerank_model && (
                <p className="muted mt-3 text-xs">
                  Reranking uses{" "}
                  <span className="capitalize">
                    {system.data.rerank_provider}
                  </span>
                  {" · "}
                  {system.data.rerank_model}
                </p>
              )}
              <Button
                variant="outline"
                className="mt-4"
                onClick={() => show("about")}
              >
                About IntelliRAG
              </Button>
            </>
          )}
          {modal === "rename" && edit && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void act(() =>
                  api("conversations/" + edit.id, "PATCH", {
                    title: edit.title,
                  }),
                );
                show("");
              }}
            >
              <input
                className="rename"
                value={edit.title}
                maxLength={100}
                onChange={(e) => setEdit({ ...edit, title: e.target.value })}
              />
              <Button disabled={!edit.title.trim()}>Save</Button>
            </form>
          )}
          {modal === "delete" && edit && (
            <>
              <p className="mb-5">
                Permanently delete “{edit.title}” and all its messages?
              </p>
              <Button
                disabled={!!stage}
                variant="destructive"
                onClick={() =>
                  void act(async () => {
                    await api("conversations/" + edit.id, "DELETE");
                    if (active === edit.id) select("");
                    show("");
                  })
                }
              >
                Delete permanently
              </Button>
            </>
          )}
        </Dialog>
      )}
    </div>
  );
  function composer() {
    return (
      <div className="compose-area">
        {!modal && problemBox}
        {notice && (
          <div className="muted text-xs mb-2" role="status">
            {notice}
          </div>
        )}
        <div className="composer">
          {(selected.length > 0 || Object.keys(transfers).length > 0) && (
            <div className="chips">
              {selectedDocs.map((d) => (
                <span key={d.id}>
                  <button onClick={() => show("library")}>
                    {d.filename} · {d.status}
                  </button>
                  <button
                    aria-label="Remove attachment"
                    onClick={() => toggle(d.id)}
                  >
                    <X />
                  </button>
                </span>
              ))}
              {Object.entries(transfers).map(([k, v]) => (
                <span key={k}>
                  {k} · {v === 100 ? "Extracting text..." : v + "%"}
                </span>
              ))}
            </div>
          )}
          <textarea
            ref={box}
            value={input}
            rows={1}
            maxLength={4000}
            disabled={!!stage}
            placeholder={
              mode === "general"
                ? "Ask a general question…"
                : "Ask a question about your documents…"
            }
            aria-label="Question"
            onChange={(e) => type(e.target.value)}
            onKeyDown={(e) => {
              if (
                e.key === "Enter" &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing
              ) {
                e.preventDefault();
                void send();
              }
            }}
          />
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              className="upload"
              onClick={() => file.current?.click()}
            >
              <Paperclip />
              Upload
            </Button>
            <label className="scope">
              {mode === "general" ? <MessagesSquare /> : <Files />}
              {mode === "general"
                ? "General chat"
                : selected.length
                  ? selected.length + " selected"
                  : "All documents"}
              <ChevronDown />
              <select
                aria-label="Search scope"
                value={
                  mode === "general"
                    ? "general"
                    : selected.length
                      ? "selected"
                      : "all"
                }
                onChange={(e) => {
                  const v = e.target.value;
                  if (v === "choose") show("library");
                  else {
                    pick([]);
                    setMode(v === "general" ? "general" : "documents");
                  }
                }}
              >
                <option value="all">All documents</option>
                {!!selected.length && (
                  <option value="selected">Selected documents</option>
                )}
                <option value="choose">Choose documents…</option>
                <option value="general">General chat</option>
              </select>
            </label>
            <Button
              size="icon"
              className="send ml-auto"
              aria-label={stage ? "Stop generation" : "Send question"}
              disabled={
                !stage &&
                (!input.trim() || waiting || cool > 0 || history.isLoading)
              }
              onClick={() => (stage ? abort.current?.abort() : void send())}
            >
              {stage ? <Square fill="currentColor" /> : <ArrowUp />}
            </Button>
          </div>
        </div>
        {welcome && (
          <div className="ideas">
            {ideas.map(([Icon, title, desc, prompt]) => (
              <button
                key={title}
                onClick={() => {
                  type(prompt);
                  box.current?.focus();
                }}
              >
                <span>
                  <Icon />
                </span>
                <ArrowUpRight />
                <strong>{title}</strong>
                <small>{desc}</small>
              </button>
            ))}
          </div>
        )}
      </div>
    );
  }
}
