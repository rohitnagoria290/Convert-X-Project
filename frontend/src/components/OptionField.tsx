import { useId } from "react";
import type { Choice, OptionSpec } from "../lib/types";

interface OptionFieldProps {
  option: OptionSpec;
  value: string | boolean;
  onChange: (value: string | boolean) => void;
  /** Choices loaded from the uploaded file (for options with a `source`). */
  dynamicChoices?: Choice[] | null;
  disabled?: boolean;
}

const FIELD =
  "h-11 w-full rounded-(--radius-field) border border-line-strong bg-paper px-3 text-[0.9375rem] transition-colors " +
  "hover:border-accent-500 disabled:cursor-not-allowed disabled:bg-wash disabled:opacity-60";

export function OptionField({ option, value, onChange, dynamicChoices, disabled = false }: OptionFieldProps) {
  const id = useId();
  const helpId = `${id}-help`;
  const describedBy = option.help ? helpId : undefined;

  if (option.type === "checkbox") {
    return (
      <div className="sm:col-span-2">
        <label className="flex cursor-pointer items-start gap-3">
          <input
            type="checkbox"
            checked={Boolean(value)}
            disabled={disabled}
            aria-describedby={describedBy}
            onChange={(event) => onChange(event.target.checked)}
            className="mt-1 size-4 accent-accent-600"
          />
          <span className="font-medium">{option.label}</span>
        </label>
        {option.help && <p id={helpId} className="mt-1 pl-7 text-sm text-ink-soft">{option.help}</p>}
      </div>
    );
  }

  const choices = option.source ? dynamicChoices : option.choices;
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-sm font-semibold">
        {option.label}
        {option.required && <span className="text-danger" aria-hidden> *</span>}
      </label>

      {option.type === "select" && (
        <select
          id={id}
          value={String(value)}
          disabled={disabled || !choices}
          aria-describedby={describedBy}
          onChange={(event) => onChange(event.target.value)}
          className={FIELD}
        >
          {(choices ?? [{ value: "", label: "Reading the file…" }]).map((choice) => (
            <option key={choice.value} value={choice.value}>{choice.label}</option>
          ))}
        </select>
      )}

      {option.type === "number" && (
        <input
          id={id}
          type="number"
          inputMode="numeric"
          value={String(value)}
          min={option.min ?? undefined}
          max={option.max ?? undefined}
          step={1}
          placeholder={option.placeholder ?? undefined}
          disabled={disabled}
          required={option.required}
          aria-describedby={describedBy}
          onChange={(event) => onChange(event.target.value)}
          className={FIELD}
        />
      )}

      {option.type === "text" && (
        <input
          id={id}
          type="text"
          value={String(value)}
          placeholder={option.placeholder ?? undefined}
          disabled={disabled}
          required={option.required}
          autoComplete="off"
          spellCheck={false}
          aria-describedby={describedBy}
          onChange={(event) => onChange(event.target.value)}
          className={FIELD}
        />
      )}

      {option.type === "color" && (
        <div className="flex items-center gap-3">
          <input
            id={id}
            type="color"
            value={String(value) || "#ffffff"}
            disabled={disabled}
            aria-describedby={describedBy}
            onChange={(event) => onChange(event.target.value)}
            className="h-11 w-14 cursor-pointer rounded-(--radius-field) border border-line-strong bg-paper p-1"
          />
          <span className="text-sm tabular-nums text-ink-soft">{String(value)}</span>
        </div>
      )}

      {option.help && <p id={helpId} className="mt-1.5 text-sm text-ink-soft">{option.help}</p>}
    </div>
  );
}
