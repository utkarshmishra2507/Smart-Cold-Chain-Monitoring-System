import type { ReactNode } from "react";
import { useState } from "react";
import { useAction } from "../hooks/useApi";
import { ErrorBanner, Field, Modal } from "./ui";

export interface FieldSpec {
  name: string;
  label: string;
  type?: "text" | "number" | "select" | "textarea" | "date" | "datetime-local" | "checkbox" | "password" | "email";
  options?: Array<[string, string]>;
  required?: boolean;
  hint?: string;
  placeholder?: string;
  step?: string;
  wide?: boolean;
}

export type FormValues = Record<string, string | boolean>;

/** Generic create/edit dialog. With `reason`, an audit reason (≥3 chars) is required and passed as `values.reason`. */
export function FormModal({
  title, fields, initial, submitLabel = "Save", reason, reasonHint, onClose, onSubmit, intro, wide,
}: {
  title: string; fields: FieldSpec[]; initial?: FormValues; submitLabel?: string; reason?: boolean; reasonHint?: string;
  onClose: () => void; onSubmit: (values: FormValues) => Promise<unknown>; intro?: ReactNode; wide?: boolean;
}) {
  const [values, setValues] = useState<FormValues>(() => ({ ...Object.fromEntries(fields.map((f) => [f.name, f.type === "checkbox" ? false : ""])), ...initial, ...(reason ? { reason: "" } : {}) }));
  const { busy, error, run } = useAction();
  const missing = fields.some((f) => f.required && f.type !== "checkbox" && !String(values[f.name] ?? "").trim());
  const reasonMissing = reason && String(values.reason ?? "").trim().length < 3;

  async function submit() {
    const ok = await run(async () => {
      await onSubmit(values);
      return true;
    });
    if (ok) onClose();
  }

  return (
    <Modal
      open
      title={title}
      onClose={onClose}
      wide={wide}
      footer={
        <>
          <button className="btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button className="btn-primary" disabled={busy || missing || reasonMissing} onClick={submit}>
            {busy ? "Saving…" : submitLabel}
          </button>
        </>
      }
    >
      {intro}
      <ErrorBanner message={error} />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {fields.map((f) => {
          const v = values[f.name];
          const set = (value: string | boolean) => setValues((s) => ({ ...s, [f.name]: value }));
          if (f.type === "checkbox") {
            return (
              <label key={f.name} className="flex items-center gap-2 text-sm sm:col-span-2">
                <input type="checkbox" checked={Boolean(v)} onChange={(e) => set(e.target.checked)} />
                {f.label}
              </label>
            );
          }
          return (
            <div key={f.name} className={f.wide || f.type === "textarea" ? "sm:col-span-2" : ""}>
              <Field label={`${f.label}${f.required ? " *" : ""}`} hint={f.hint}>
                {(id) =>
                  f.type === "select" ? (
                    <select id={id} className="input" value={String(v ?? "")} onChange={(e) => set(e.target.value)}>
                      {!f.required && <option value="">—</option>}
                      {f.required && !v && <option value="">— select —</option>}
                      {f.options?.map(([val, label]) => (
                        <option key={val} value={val}>
                          {label}
                        </option>
                      ))}
                    </select>
                  ) : f.type === "textarea" ? (
                    <textarea id={id} className="input min-h-16" value={String(v ?? "")} onChange={(e) => set(e.target.value)} placeholder={f.placeholder} />
                  ) : (
                    <input id={id} className="input" type={f.type ?? "text"} step={f.step} value={String(v ?? "")} onChange={(e) => set(e.target.value)} placeholder={f.placeholder} />
                  )
                }
              </Field>
            </div>
          );
        })}
      </div>
      {reason && (
        <Field label="Reason for change *" hint={reasonHint ?? "Required. Recorded in the audit trail."}>
          {(id) => <textarea id={id} className="input min-h-16" value={String(values.reason ?? "")} onChange={(e) => setValues((s) => ({ ...s, reason: e.target.value }))} />}
        </Field>
      )}
    </Modal>
  );
}

/** "" → null, other strings trimmed. */
export function nullable(v: string | boolean | undefined): string | null {
  if (typeof v !== "string") return null;
  const t = v.trim();
  return t ? t : null;
}

export function numberOrNull(v: string | boolean | undefined): number | null {
  if (typeof v !== "string" || v.trim() === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}
