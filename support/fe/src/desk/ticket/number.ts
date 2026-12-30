// A ticket's number as lists show it: year and number only, "2026-0041" (TKT-3).
export const shortNumber = (number: string): string => number.replace(/^SUP-/, "");
