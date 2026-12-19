"use client";

import { useLayoutEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Check,
  KeyRound,
  PencilLine,
  ShieldQuestion,
  TriangleAlert,
  X,
} from "lucide-react";
import { translate as tr } from "@testos/i18n";

type Field = {
  initial?: string;
  limit?: number;
  secret?: boolean;
  multiline?: boolean;
};
type Request = {
  message: string;
  title: string;
  action: string;
  field?: Field;
  danger?: boolean;
};

function Decision({
  request,
  finish,
}: {
  request: Request;
  finish: (result: string | null) => void;
}) {
  const { message, title, action, field, danger } = request;
  const box = useRef<HTMLDialogElement>(null);
  const [value, setValue] = useState(field?.initial ?? "");
  const valid =
    !field || (!!value.trim() && (!field.limit || value.length <= field.limit));
  useLayoutEffect(() => {
    const dialog = box.current!;
    dialog.showModal();
    const input = dialog.querySelector<HTMLInputElement | HTMLTextAreaElement>(
      ".decision-input",
    );
    if (input) {
      input.focus();
      input.select();
    } else {
      dialog.querySelector<HTMLButtonElement>(".decision-cancel")?.focus();
    }
  }, []);
  const Icon = field?.secret
    ? KeyRound
    : field
      ? PencilLine
      : danger
        ? TriangleAlert
        : ShieldQuestion;
  const props = {
    id: "decision-value",
    className: "decision-input",
    value,
    maxLength: field?.limit,
    autoComplete: "off",
    spellCheck: false,
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      setValue(e.target.value),
  };
  return (
    <dialog
      className="os-decision"
      ref={box}
      data-danger={!!danger}
      aria-labelledby="decision-title"
      aria-describedby={field ? undefined : "decision-message"}
      onCancel={(e) => {
        e.preventDefault();
        finish(null);
      }}
      onKeyDown={(e) => {
        e.stopPropagation();
        if (e.key === "Escape" && !e.nativeEvent.isComposing) {
          e.preventDefault();
          finish(null);
        }
      }}
      onClick={(e) => {
        if (e.target === box.current) finish(null);
      }}
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (valid) finish(field ? value.trim() : "ok");
        }}
      >
        <header>
          <span>
            <Icon size={18} />
          </span>
          <h2 id="decision-title">{title}</h2>
          <button
            type="button"
            className="decision-close"
            aria-label={tr("关闭")}
            onClick={() => finish(null)}
          >
            <X size={18} />
          </button>
        </header>
        <div className="decision-content">
          {field ? (
            <>
              <label htmlFor="decision-value">
                {message}
                {field.limit && (
                  <small>
                    {value.length} / {field.limit}
                  </small>
                )}
              </label>
              {field.multiline ? (
                <textarea {...props} rows={4} />
              ) : (
                <input {...props} type={field.secret ? "password" : "text"} />
              )}
            </>
          ) : (
            <p id="decision-message">{message}</p>
          )}
        </div>
        <footer>
          <button
            className="button button-secondary decision-cancel"
            type="button"
            onClick={() => finish(null)}
          >
            {tr("取消")}
          </button>
          <button
            className={danger ? "button decision-accept" : "button button-primary decision-accept"}
            type="submit"
            disabled={!valid}
          >
            <Check size={16} />
            {action}
          </button>
        </footer>
      </form>
    </dialog>
  );
}

// Keep one foreground decision. A second request must never inherit an approval.
function present(request: Request): Promise<string | null> {
  if (document.querySelector("[data-decision-host]"))
    return Promise.resolve(null);
  const anchor = document.activeElement;
  const shell = document.querySelector(".os-shell") ?? document.body;
  const mount = document.createElement("div");
  mount.dataset.decisionHost = "";
  shell.appendChild(mount);
  const root = createRoot(mount);
  const url = location.href;
  return new Promise((resolve) => {
    let done = false;
    const cancel = () => finish(null);
    const watch = new MutationObserver(() => {
      if (!mount.isConnected || location.href !== url) cancel();
    });
    function finish(result: string | null) {
      if (done) return;
      done = true;
      watch.disconnect();
      window.removeEventListener("popstate", cancel);
      window.removeEventListener("pagehide", cancel);
      mount.querySelector("dialog")?.close();
      root.unmount();
      mount.remove();
      if (anchor instanceof HTMLElement && anchor.isConnected)
        anchor.focus({ preventScroll: true });
      resolve(result);
    }
    watch.observe(document.body, { childList: true, subtree: true });
    window.addEventListener("popstate", cancel);
    window.addEventListener("pagehide", cancel);
    root.render(<Decision request={request} finish={finish} />);
  });
}

export async function askConfirm(
  message: string,
  action = tr("确认"),
  danger = false,
) {
  return (
    (await present({ message, action, danger, title: tr("确认操作") })) !== null
  );
}
export function askText(label: string, title: string, field: Field = {}) {
  return present({
    message: label,
    title,
    field,
    action: tr(field.secret ? "确认" : "保存"),
  });
}
