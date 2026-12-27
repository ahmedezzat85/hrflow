// Screen text lives in the JSON files of this folder, one per language, never in the components.
// English is the only language today; a missing key is a type error, so no screen shows a raw key.
import en from "./en.json";

type Messages = typeof en;
type Leaves<T, P extends string = ""> = {
  [K in keyof T & string]: T[K] extends string ? `${P}${K}` : Leaves<T[K], `${P}${K}.`>;
}[keyof T & string];

export type TextKey = Leaves<Messages>;

const messages: Messages = en;

/** The text for `key`; `{name}` style places are filled from `values` (as plain text, never HTML). */
export function t(key: TextKey, values: Record<string, string> = {}): string {
  let node: unknown = messages;
  for (const part of key.split(".")) node = (node as Record<string, unknown>)[part];
  return (node as string).replace(/\{(\w+)\}/g, (place, name: string) => values[name] ?? place);
}
