import { Children, cloneElement, useEffect, useLayoutEffect, useRef } from "react";
import { createPortal } from "react-dom";

const stack = [];
let previousOverflow;
let previousInert;

/** One scroll surface, focus containment and restoration for existing forms. */
export default function ModalFrame({ label, onClose, children, managed = false }) {
  const dialog = useRef(null);
  const close = useRef(onClose);
  useLayoutEffect(() => { close.current = onClose; }, [onClose]);
  useEffect(() => {
    const element = dialog.current;
    const previousFocus = document.activeElement;
    const root = document.getElementById("root");
    if (!stack.length) {
      previousOverflow = document.body.style.overflow;
      previousInert = root?.inert;
      document.body.style.overflow = "hidden";
      if (root) root.inert = true;
    } else stack[stack.length - 1].inert = true;
    stack.push(element);
    const controls = () => [...element.querySelectorAll('button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),textarea:not(:disabled),[tabindex="0"]')].filter(node => node.getClientRects().length);
    (element.querySelector('input:not(:disabled),select:not(:disabled),textarea:not(:disabled)') || controls()[0] || element).focus({ preventScroll: true });
    const keydown = event => {
      if (stack[stack.length - 1] !== element) return;
      if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); close.current?.(); }
      if (event.key === "Tab") {
        const nodes = controls(), first = nodes[0], last = nodes[nodes.length - 1];
        if (!nodes.length) { event.preventDefault(); element.focus(); }
        else if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener("keydown", keydown, true);
    return () => {
      document.removeEventListener("keydown", keydown, true);
      stack.splice(stack.indexOf(element), 1);
      if (stack.length) stack[stack.length - 1].inert = false;
      else {
        document.body.style.overflow = previousOverflow;
        if (root) root.inert = previousInert;
      }
      if (previousFocus?.isConnected) previousFocus.focus({ preventScroll: true });
    };
  }, []);
  const child = Children.only(children);
  return createPortal(<div className="modal-overlay">{cloneElement(child, { ref: dialog, role: "dialog", "aria-modal": "true", "aria-label": label, tabIndex: -1,
    className: `${child.props.className || ""} erp-dialog ${managed ? "dialog-managed" : "dialog-scroll"}` })}</div>, document.body);
}
