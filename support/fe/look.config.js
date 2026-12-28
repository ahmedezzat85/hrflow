// Text sizes, corners, fonts and shadows of Contracts and Support Desk, measured on HRFlow's pages (LOOK-1). These
// lists replace Tailwind's own, so no other size exists, and the lint refuses any other (eslint/look.js).
//
// They must be written here, with values: HRFlow's tokens.css also has names such as --radius-lg (18px there), and
// Tailwind's own rounded-lg reads that same name. tokens.css keeps its values, because HRFlow uses them.

/** @type {Record<string, [string, string]>} */
export const TEXT = {
  strip: ["10.5px", "1.2"], // the left strip only
  xs: ["12px", "1.4"], // table heads, small notes
  sm: ["12.5px", "1.45"], // the second line of a row, labels, hints
  md: ["13px", "1.4"], // buttons
  base: ["13.5px", "1.45"], // everything else, tables and menus included
  lg: ["16px", "1.3"], // titles of pages and sections
  xl: ["17px", "1.3"], // titles of menus and windows
  "2xl": ["28px", "1.2"], // the signed-out page
};

export const CORNERS = {
  none: "0px",
  DEFAULT: "5px", // key names, marks
  md: "7px", // small tiles in the menu
  lg: "8px", // buttons and fields
  tile: "9px", // icon tiles, initials, menu rows
  "dialog-tile": "11px",
  strip: "13px", // the left strip
  xl: "14px", // cards
  dialog: "18px", // windows
  full: "9999px", // dots and status labels
};

export const FONTS = { head: "var(--font-head)", body: "var(--font-body)" };

export const LETTER_SPACING = { title: "-0.012em", menu: "0.01em" };

export const SHADOWS = {
  card: "var(--fv-shadow-card)",
  strip: "var(--rail-active-shadow)",
  menu: "var(--shadow-lg)",
  dialog: "var(--fv-shadow-dialog)",
};
