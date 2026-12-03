import type { OptionSpec, OptionValues, ToolSpec } from "./types";

export function isOptionVisible(option: OptionSpec, values: OptionValues): boolean {
  if (!option.visible_when) return true;
  return Object.entries(option.visible_when).every(([name, allowed]) => allowed.includes(String(values[name] ?? "")));
}

export function defaultValues(tool: ToolSpec): OptionValues {
  const values: OptionValues = {};
  for (const option of tool.options) {
    if (option.type === "checkbox") values[option.name] = Boolean(option.default);
    else values[option.name] = option.default === null || option.default === undefined ? "" : String(option.default);
  }
  return values;
}

/** First problem with the current option values, or null when the form can be submitted. */
export function validateOptions(tool: ToolSpec, values: OptionValues): string | null {
  for (const option of tool.options) {
    if (!isOptionVisible(option, values) || option.type === "checkbox") continue;
    const raw = String(values[option.name] ?? "").trim();
    if (option.required && raw === "") return `Enter a value for “${option.label}”.`;
    if (option.type === "number" && raw !== "") {
      const number = Number(raw);
      if (!Number.isInteger(number)) return `“${option.label}” must be a whole number.`;
      if (option.min != null && number < option.min) return `“${option.label}” must be at least ${option.min}.`;
      if (option.max != null && number > option.max) return `“${option.label}” must be at most ${option.max}.`;
    }
  }
  if (tool.require_one_of.length > 0) {
    const filled = tool.require_one_of.some((name) => String(values[name] ?? "").trim() !== "");
    if (!filled) {
      const labels = tool.require_one_of.map((name) => tool.options.find((o) => o.name === name)?.label ?? name);
      return `Fill in at least one of: ${labels.join(", ")}.`;
    }
  }
  return null;
}
