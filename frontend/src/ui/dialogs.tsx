// Modal confirmations: forced setting changes (brief §3) and the print confirmation.
import type { ComponentChildren } from "preact";
import { useEffect, useRef } from "preact/hooks";
import { has, settingName, t } from "../i18n/index.ts";
import { useStore } from "./context.ts";
import { readable } from "./readable.ts";

interface ModalProps {
  labelledBy: string;
  onDismiss: () => void;
  children: ComponentChildren;
}

/** A native modal dialog: it keeps the focus inside and closes with Escape. */
export function Modal({ labelledBy, onDismiss, children }: ModalProps) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      class="modal"
      aria-labelledby={labelledBy}
      onCancel={(e) => {
        e.preventDefault();
        onDismiss();
      }}
    >
      {children}
    </dialog>
  );
}

export function ConfirmChange() {
  const store = useStore();
  const pending = store.editor.value.pending;
  if (!pending) return null;
  const { id, yes, no } = pending.dialog;
  const only = no === null;
  const noText = has(`dialog.${id}.no`) ? t(`dialog.${id}.no`) : t("cancel");
  return (
    <Modal key={id} labelledBy="confirm-title" onDismiss={() => store.answer(only)}>
      <h2 id="confirm-title">{t(`dialog.${id}.title`)}</h2>
      <p>{t(`dialog.${id}.text`)}</p>
      <ul class="patches">
        {yes.map((patch) => (
          <li key={patch.key}>
            <span>{settingName(patch.key)}</span>
            <strong>{readable(patch.key, patch.value)}</strong>
          </li>
        ))}
      </ul>
      <button type="button" class="button primary" onClick={() => store.answer(true)}>
        {t(only ? "ok" : "dialog_yes")}
      </button>
      {!only && (
        <button type="button" class="button" onClick={() => store.answer(false)}>
          {noText}
        </button>
      )}
    </Modal>
  );
}

export function ConfirmPrint() {
  const store = useStore();
  if (!store.confirmPrint.value) return null;
  const close = () => {
    store.confirmPrint.value = false;
  };
  const job = store.job.status.value.job;
  if (job?.state !== "done" || store.outdated()) return null;
  return (
    <Modal labelledBy="print-title" onDismiss={close}>
      <h2 id="print-title">{t("confirm_print_title")}</h2>
      <p>{t("confirm_print")}</p>
      <ul class="patches">
        <li>
          <span>{t("stat_file")}</span>
          <strong>{job.gcode_name}</strong>
        </li>
      </ul>
      <button
        type="button"
        class="button primary"
        onClick={() => {
          close();
          void store.job.send(true);
        }}
      >
        {t("confirm_print_yes")}
      </button>
      <button type="button" class="button" onClick={close}>
        {t("cancel")}
      </button>
    </Modal>
  );
}
