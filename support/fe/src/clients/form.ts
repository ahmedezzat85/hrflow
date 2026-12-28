// What the form window (EditForm.vue) is given, and what it tells the page.
export interface FormField {
  key: string;
  label: string;
  // "check" holds "yes" or ""; "segments" is one of its options, shown side by side; "date" holds "2026-03-14" or "";
  // "custom" is drawn by the form that uses the window.
  kind?: "text" | "area" | "select" | "check" | "segments" | "date" | "custom";
  max?: number; // as long as the column
  required?: boolean;
  wide?: boolean;
  hint?: string;
  options?: { value: string; label: string }[];
  savedText?: (value: string) => string; // what another person saved, in words
}
export interface FieldGroup { title?: string; fields: FormField[] }

/** `name`: as typed. `replaced`: whose values the person saved over, when that is known. */
export interface Saved { name: string; replaced: string | null }

/** The line on the page after a change. `undo`: the contact that was the main one before. */
export interface Said { title: string; text?: string; undo?: string }
