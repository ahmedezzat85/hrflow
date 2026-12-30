// The conversation and team discussion of a ticket (TKT-5): the backend's types and the "@name" rules.
import type { components } from "@/api/schema";

export type Thread = components["schemas"]["Thread"];
export type Entry = components["schemas"]["ThreadEntry"];
export type NewEntry = components["schemas"]["NewEntry"];
export type How = NonNullable<NewEntry["how"]>;
export type Person = Thread["people"][number];

/** What a composer asks to have added. */
export type Draft = Omit<NewEntry, "id" | "mentions"> & { mentions?: string[] };

/** A piece of a comment; `mention` marks an "@name". */
export type Piece = { text: string; mention: boolean };

const WORD = /[\p{L}\p{N}_]/u;

/** The text cut at each "@name" of these names. The longest name wins, so "@Omar Hassan" is not read as "@Omar". */
export function pieces(text: string, names: string[]): Piece[] {
  const marks = [...new Set(names)].filter(Boolean).sort((a, b) => b.length - a.length).map((name) => `@${name}`);
  const found: Piece[] = [];
  let plain = "";
  for (let at = 0; at < text.length;) {
    const mark = text[at] === "@"
      ? marks.find((m) => text.startsWith(m, at) && !WORD.test(text.charAt(at + m.length)))
      : undefined;
    if (!mark) {
      plain += text[at];
      at += 1;
      continue;
    }
    if (plain) found.push({ text: plain, mention: false });
    plain = "";
    found.push({ text: mark, mention: true });
    at += mark.length;
  }
  if (plain) found.push({ text: plain, mention: false });
  return found;
}

/** Who the comment names, picked from the list or typed in full. Of two with one name, the picked one. */
export function mentionedIn(text: string, people: Person[], picked: ReadonlySet<string>): string[] {
  const named = new Set(pieces(text, people.map((p) => p.name)).filter((p) => p.mention).map((p) => p.text.slice(1)));
  return [...named].flatMap((name) => {
    const same = people.filter((p) => p.name === name);
    const chosen = same.filter((p) => picked.has(p.id));
    return (chosen.length ? chosen : same).map((p) => p.id);
  });
}

/** The "@..." being typed just before the caret: where its "@" is and what follows it. */
export function typing(text: string, caret: number): { from: number; query: string } | null {
  const found = /(^|\s)@([^@\n]{0,40})$/u.exec(text.slice(0, caret));
  return found ? { from: caret - found[2]!.length - 1, query: found[2]! } : null;
}
