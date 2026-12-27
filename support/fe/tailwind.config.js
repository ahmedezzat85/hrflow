// Loaded by src/styles/main.css (@config). `colors` replaces Tailwind's palette: only the tokens of
// fe/src/styles/tokens.css exist, so a class such as bg-red-500 produces nothing (and fails the lint).
import { tailwindColours } from "./tokens.config.js";

export default {
  theme: {
    colors: tailwindColours(),
  },
};
