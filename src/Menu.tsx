import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type MouseEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { ChevronRight, Check, Ellipsis, Undo2 } from "lucide-react";

export type Item = {
  label: string;
  icon?: ReactNode;
  children?: Item[];
  run?: () => void;
  danger?: boolean;
  split?: boolean;
  checked?: boolean;
};
type Popup = {
  caption: string;
  items: Item[];
  x: number;
  y: number;
  anchor: HTMLElement;
};
function focusAt(box: HTMLElement, index: number) {
  const buttons = box.querySelectorAll("button");
  buttons[(index + buttons.length) % buttons.length]?.focus();
}
function Menu({
  popup,
  close,
}: {
  popup: Popup;
  close: (focus?: boolean) => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const child = useRef<HTMLDivElement>(null);
  const [branch, set] = useState<{
    item: Item;
    button: HTMLElement;
    focus: boolean;
  } | null>(null);
  useLayoutEffect(() => {
    const box = root.current!;
    function position() {
      const x = Math.max(
        6,
        Math.min(popup.x, innerWidth - box.offsetWidth - 6),
      );
      box.style.left = x + "px";
      box.style.top =
        Math.max(6, Math.min(popup.y, innerHeight - box.offsetHeight - 6)) +
        "px";
      const sub = child.current;
      if (branch && sub) {
        const rect = branch.button.getBoundingClientRect();
        const left =
          x + box.offsetWidth + sub.offsetWidth + 6 <= innerWidth
            ? x + box.offsetWidth
            : x - sub.offsetWidth;
        sub.style.left =
          Math.max(6, Math.min(left, innerWidth - sub.offsetWidth - 6)) + "px";
        sub.style.top =
          Math.max(
            6,
            Math.min(rect.top - 6, innerHeight - sub.offsetHeight - 6),
          ) + "px";
      }
    }
    position();
    if (branch?.focus && child.current) focusAt(child.current, 0);
    window.addEventListener("resize", position);
    return () => window.removeEventListener("resize", position);
  }, [popup, branch]);
  useLayoutEffect(() => {
    focusAt(root.current!, 0);
  }, [popup]);
  useEffect(() => {
    function outside(e: PointerEvent) {
      if (
        !root.current?.contains(e.target as Node) &&
        !child.current?.contains(e.target as Node)
      )
        close(false);
    }
    document.addEventListener("pointerdown", outside, true);
    return () => document.removeEventListener("pointerdown", outside, true);
  }, [close]);
  function panel(items: Item[], sub = false) {
    return (
      <div
        role="menu"
        aria-label={sub ? branch?.item.label : popup.caption}
        className="popup"
        ref={sub ? child : root}
        onContextMenu={(e) => e.preventDefault()}
        onKeyDown={(e) => {
          const box = e.currentTarget;
          const i = Array.from(box.querySelectorAll("button")).indexOf(
            e.target as HTMLButtonElement,
          );
          if (e.key === "ArrowDown" || e.key === "ArrowUp")
            focusAt(box, i + (e.key === "ArrowDown" ? 1 : -1));
          else if (e.key === "Home" || e.key === "End")
            focusAt(box, e.key === "Home" ? 0 : -1);
          else if (e.key === "ArrowRight" && items[i]?.children)
            set({
              item: items[i],
              button: e.target as HTMLElement,
              focus: true,
            });
          else if (sub && (e.key === "ArrowLeft" || e.key === "Escape")) {
            branch?.button.focus();
            set(null);
          } else if (e.key === "Escape" || e.key === "Tab") close();
          else return;
          e.preventDefault();
        }}
      >
        {!sub && (
          <div className="caption" title={popup.caption}>
            {popup.caption}
          </div>
        )}
        {items.map((item, i) => (
          <div key={i}>
            {item.split && <hr />}
            <button
              role="menuitem"
              tabIndex={-1}
              className={item.danger ? "danger" : ""}
              aria-haspopup={item.children ? "menu" : undefined}
              aria-expanded={item.children ? branch?.item === item : undefined}
              onMouseEnter={(e) => {
                if (!sub)
                  set(
                    item.children
                      ? { item, button: e.currentTarget, focus: false }
                      : null,
                  );
              }}
              onClick={(e) => {
                if (item.children)
                  set({ item, button: e.currentTarget, focus: true });
                else {
                  close();
                  item.run?.();
                }
              }}
            >
              {item.icon}
              <span title={item.label}>{item.label}</span>
              {item.children ? (
                <ChevronRight />
              ) : item.checked ? (
                <Check />
              ) : null}
            </button>
          </div>
        ))}
      </div>
    );
  }
  return createPortal(
    <>
      {panel(popup.items)}
      {branch && panel(branch.item.children!, true)}
    </>,
    document.body,
  );
}
export function useMenu() {
  const [popup, set] = useState<Popup | null>(null);
  function show(e: MouseEvent<HTMLElement>, caption: string, items: Item[]) {
    if (
      (e.target as HTMLElement).closest("input,textarea,[contenteditable=true]")
    )
      return;
    e.preventDefault();
    const anchor =
      e.currentTarget.querySelector<HTMLElement>(".dots") || e.currentTarget;
    const rect = anchor.getBoundingClientRect();
    const mouse = e.type === "contextmenu" && (e.clientX || e.clientY);
    set({
      caption,
      items,
      anchor,
      x: mouse ? e.clientX : rect.left,
      y: mouse ? e.clientY : rect.bottom + 3,
    });
  }
  return {
    show,
    button: (caption: string, items: () => Item[], disabled = false) => (
      <button
        className="dots"
        disabled={disabled}
        aria-label={caption + " 메뉴"}
        aria-haspopup="menu"
        onClick={(e) => show(e, caption, items())}
      >
        <Ellipsis />
      </button>
    ),
    panel: popup && (
      <Menu
        popup={popup}
        close={(focus = true) => {
          set(null);
          if (focus) popup.anchor.focus({ preventScroll: true });
        }}
      />
    ),
  };
}

type Notice = { id: string; label: string; run: () => void };
export function useUndo() {
  const [notices, set] = useState<Notice[]>([]);
  const timers = useRef(new Set<number>());
  useEffect(() => () => timers.current.forEach((id) => clearTimeout(id)), []);
  function remove(id: string) {
    set((old) => old.filter((n) => n.id !== id));
  }
  function notify(label: string, run: () => void) {
    const id = crypto.randomUUID();
    set((old) => [...old, { id, label, run }]);
    const timer = window.setTimeout(() => {
      remove(id);
      timers.current.delete(timer);
    }, 5000);
    timers.current.add(timer);
  }
  return {
    notify,
    panel: createPortal(
      <div className="notices" role="status">
        {notices.map((n) => (
          <div key={n.id}>
            <span>{n.label} · 휴지통 이동</span>
            <button
              onClick={() => {
                remove(n.id);
                n.run();
              }}
            >
              <Undo2 />
              실행 취소
            </button>
          </div>
        ))}
      </div>,
      document.body,
    ),
  };
}
