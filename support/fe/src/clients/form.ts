// What the form window (EditForm.vue) is given, and what it tells the page.
export interface FormField {
  key: string;
  label: string;
  kind?: "text" | "area" | "select" | "check"; // "check" holds "yes" or ""
  max?: number; // as long as the column
  required?: boolean;
  wide?: boolean;
  hint?: string;
  options?: { value: string; label: string }[];
}
export interface FieldGroup { title?: string; fields: FormField[] }

/** `name`: as typed. `replaced`: whose values the person saved over, when that is known. */
export interface Saved { name: string; replaced: string | null }

/** The line on the page after a change. `undo`: the contact that was the main one before. */
export interface Said { title: string; text?: string; undo?: string }
