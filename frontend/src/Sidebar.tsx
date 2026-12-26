import * as Menu from "@radix-ui/react-dropdown-menu";
import {
  Ellipsis,
  MessageSquare,
  Pin,
  PinOff,
  Pencil,
  Trash2,
  Plus,
  LibraryBig,
  Settings2,
  Search,
  PanelLeft,
  Sun,
  Moon,
  Monitor,
  Info,
} from "lucide-react";
import { Button } from "./components/ui/button";
import type { Chat, Theme } from "./api";
export type Modal = "library" | "settings" | "about" | "rename" | "delete" | "";
type Props = {
  hidden: boolean;
  collapse: () => void;
  select: (id: string) => void;
  edit: (c: Chat, action: "pin" | "rename" | "delete") => void;
  show: (m: Modal) => void;
  theme: Theme;
  setTheme: (t: Theme) => void;
  query: string;
  search: (s: string) => void;
  items: Chat[];
  active: string;
  count: number;
  more?: () => void;
};
export function Themes({ theme, setTheme }: Pick<Props, "theme" | "setTheme">) {
  return (
    <div className="themes">
      {(
        [
          ["light", Sun],
          ["dark", Moon],
          ["system", Monitor],
        ] as const
      ).map(([t, Icon]) => (
        <button key={t} aria-pressed={theme === t} onClick={() => setTheme(t)}>
          <Icon />
          {t}
        </button>
      ))}
    </div>
  );
}
export function Sidebar(p: Props) {
  return (
    <>
      <div className="scrim" onClick={p.collapse} />
      <aside aria-hidden={p.hidden} inert={p.hidden}>
        <div className="logo">
          <img width="34" src="/mark.svg" />
          IntelliRAG
          <Button
            size="icon"
            className="ml-auto muted"
            variant="ghost"
            aria-label="Collapse sidebar"
            onClick={p.collapse}
          >
            <PanelLeft />
          </Button>
        </div>
        <Button className="w-full h-11 shadow-sm" onClick={() => p.select("")}>
          <Plus />
          New chat
        </Button>
        <label className="search">
          <Search />
          <input
            placeholder="Search conversations"
            type="search"
            value={p.query}
            onChange={(e) => p.search(e.target.value)}
          />
        </label>
        <Button
          variant="ghost"
          className="w-full justify-start px-2.5 gap-3"
          onClick={() => p.show("library")}
        >
          <LibraryBig />
          Document library<span className="count">{p.count}</span>
        </Button>
        <div className="history">
          {[true, false].map((pin) => {
            const chats = p.items.filter((c) => !!c.is_pinned === pin);
            if (!chats.length && pin) return null;
            return (
              <div key={String(pin)}>
                <h4>{pin ? "Pinned" : "Recent chats"}</h4>
                {!p.items.length && (
                  <p className="nohistory">
                    {p.query ? "No matching chats" : "No conversations yet"}
                  </p>
                )}
                {chats.map((c) => (
                  <div
                    key={c.id}
                    className={"chatrow " + (p.active === c.id ? "active" : "")}
                  >
                    <button
                      className="flex grow items-center gap-2 min-w-0"
                      onClick={() => p.select(c.id)}
                    >
                      {pin ? <Pin /> : <MessageSquare />}
                      <span className="truncate">{c.title}</span>
                    </button>
                    <Menu.Root>
                      <Menu.Trigger aria-label={"Options for " + c.title}>
                        <Ellipsis />
                      </Menu.Trigger>
                      <Menu.Portal>
                        <Menu.Content className="menu" align="start">
                          <Menu.Item onSelect={() => p.edit(c, "rename")}>
                            <Pencil />
                            Rename
                          </Menu.Item>
                          <Menu.Item onSelect={() => p.edit(c, "pin")}>
                            {pin ? <PinOff /> : <Pin />}
                            {pin ? "Unpin" : "Pin"}
                          </Menu.Item>
                          <Menu.Item onSelect={() => p.edit(c, "delete")}>
                            <Trash2 />
                            Delete
                          </Menu.Item>
                        </Menu.Content>
                      </Menu.Portal>
                    </Menu.Root>
                  </div>
                ))}
              </div>
            );
          })}
          {p.more && (
            <Button variant="ghost" onClick={p.more}>
              Load more
            </Button>
          )}
        </div>
        <div className="border-t border-[var(--line)] pt-3 flex justify-between">
          <Button
            variant="ghost"
            className="px-2.5 gap-3"
            onClick={() => p.show("settings")}
          >
            <Settings2 />
            Settings
          </Button>
          <Button
            size="icon"
            variant="ghost"
            aria-label="About IntelliRAG"
            onClick={() => p.show("about")}
          >
            <Info />
          </Button>
        </div>
        <Themes {...p} />
      </aside>
    </>
  );
}
