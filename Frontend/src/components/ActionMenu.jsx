import { Children, cloneElement, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Ellipsis } from "lucide-react";

// The first child is the trigger button; the second is the open menu panel.
export default function ActionMenu({ open, onClose, children }) {
  const [trigger, panel] = Children.toArray(children);
  const anchorRef = useRef(null);
  const menuRef = useRef(null);
  const keyboardOpenRef = useRef(false);
  const menuId = useId();
  const [position, setPosition] = useState({ left: 0, top: 0 });

  useLayoutEffect(() => {
    if (!open) return;
    const anchor = anchorRef.current;
    const menu = menuRef.current;
    const positionMenu = () => {
      const rect = anchor.getBoundingClientRect();
      if (rect.bottom < 0 || rect.top > window.innerHeight) {
        onClose();
        return;
      }
      const width = menu.offsetWidth;
      const height = menu.offsetHeight;
      const padding = 8;
      const above = rect.top - height - padding;
      const top = above >= padding ? above
        : Math.min(rect.bottom + padding, window.innerHeight - height - padding);
      const next = {
        left: Math.max(padding, Math.min(rect.right - width, window.innerWidth - width - padding)),
        top: Math.max(padding, top),
      };
      setPosition((previous) => previous.left === next.left && previous.top === next.top ? previous : next);
    };
    const outsideClick = (event) => {
      if (!anchor.contains(event.target) && !menu.contains(event.target)) onClose();
    };
    const escape = (event) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      onClose();
      anchor.querySelector("button")?.focus({ preventScroll: true });
    };
    positionMenu();
    menu.querySelectorAll('button:not([aria-label="Close actions"])').forEach((button) => button.setAttribute("role", "menuitem"));
    if (keyboardOpenRef.current) menu.querySelector('[role="menuitem"]:not(:disabled)')?.focus({ preventScroll: true });
    window.addEventListener("resize", positionMenu);
    window.addEventListener("scroll", positionMenu, true);
    document.addEventListener("pointerdown", outsideClick);
    document.addEventListener("keydown", escape);
    return () => {
      window.removeEventListener("resize", positionMenu);
      window.removeEventListener("scroll", positionMenu, true);
      document.removeEventListener("pointerdown", outsideClick);
      document.removeEventListener("keydown", escape);
    };
  }, [open, onClose]);

  const navigateMenu = (event) => {
    const buttons = [...menuRef.current.querySelectorAll('[role="menuitem"]:not(:disabled)')];
    const current = buttons.indexOf(document.activeElement);
    let next;
    if (event.key === "ArrowDown") next = (current + 1) % buttons.length;
    if (event.key === "ArrowUp") next = (current - 1 + buttons.length) % buttons.length;
    if (event.key === "Home") next = 0;
    if (event.key === "End") next = buttons.length - 1;
    if (next !== undefined) {
      event.preventDefault();
      buttons[next]?.focus({ preventScroll: true });
    }
    if (event.key === "Tab") {
      onClose();
      anchorRef.current.querySelector("button")?.focus({ preventScroll: true });
    }
  };

  return (
    <div ref={anchorRef} className="inline-block text-left" onClickCapture={(event) => {
      keyboardOpenRef.current = event.detail === 0;
    }}>
      {cloneElement(trigger, {
        className: "row-action-button",
        "aria-label": trigger.props["aria-label"] || "Row actions",
        title: trigger.props.title || "Row actions",
        "aria-haspopup": "menu",
        "aria-expanded": open,
        "aria-controls": open ? menuId : undefined,
      }, <Ellipsis size={16} />)}
      {open && panel ? createPortal(
        <div
          ref={menuRef}
          id={menuId}
          role="menu"
          aria-label="Quick actions"
          className="fixed z-[1000] min-w-[180px] max-h-[calc(100dvh-16px)] max-w-[calc(100vw-16px)] overflow-y-auto rounded-xl border border-slate-200 bg-white text-left shadow-2xl"
          style={position}
          onKeyDown={navigateMenu}
          onClick={(event) => {
            if (event.target.closest("button:not(:disabled)")) onClose();
          }}
        >
          {panel}
        </div>, document.body,
      ) : null}
    </div>
  );
}
