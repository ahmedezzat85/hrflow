// Loaded by src/styles/main.css (@config). Each list replaces Tailwind's own: only the colour tokens of
// fe/src/styles/tokens.css and the sizes of look.config.js exist, so a class such as bg-red-500 or text-3xl
// produces nothing (and fails the lint).
import { CORNERS, FONTS, LETTER_SPACING, SHADOWS, TEXT } from "./look.config.js";
import { tailwindColours } from "./tokens.config.js";

export default {
  theme: {
    colors: tailwindColours(),
    fontSize: TEXT,
    borderRadius: CORNERS,
    fontFamily: FONTS,
    letterSpacing: LETTER_SPACING,
    boxShadow: SHADOWS,
  },
};
