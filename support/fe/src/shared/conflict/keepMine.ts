// After a refused second save (409): what the person changed stays, and what they did not touch takes the stored value,
// so "Save again" does not undo the other person's change by accident. `changed` lists the fields the other person
// changed, without those where both chose the same.
export function keepMine<T extends object>(before: T, now: T, mine: T): { form: T; changed: (keyof T)[] } {
  const keys = Object.keys(before) as (keyof T)[];
  const form = { ...now };
  const changed: (keyof T)[] = [];
  for (const key of keys) {
    const touched = mine[key] !== before[key];
    if (touched) form[key] = mine[key];
    if (now[key] !== before[key] && !(touched && mine[key] === now[key])) changed.push(key);
  }
  return { form, changed };
}

// The name to show next to the changed values. The 409 names one person, but the values are read after it, and more people
// may have saved by then. The name belongs to the values only when exactly one save lies between the two versions.
export function savedValuesBy(saved: { saved_by?: string | null }, before: number, now: number): string | null {
  return now === before + 1 ? saved.saved_by ?? null : null;
}
