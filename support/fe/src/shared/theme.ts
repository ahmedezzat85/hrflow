// Light and dark, as in HRFlow: data-theme="dark" on <html> switches the tokens. The choice is kept in this
// browser only; without one, the system setting decides.
import { ref } from "vue";

export type Theme = "light" | "dark";
const KEY = "support-theme";

function saved(): Theme | null {
  try {
    const value = window.localStorage.getItem(KEY);
    return value === "light" || value === "dark" ? value : null;
  } catch {
    return null;
  }
}

function preferred(): Theme {
  return saved() ?? (window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light");
}

export const theme = ref<Theme>("light");

function apply(value: Theme): void {
  theme.value = value;
  document.documentElement.dataset.theme = value;
  document.documentElement.style.colorScheme = value;
}

/** Called once before the app mounts, so the first paint already has the right theme. */
export function startTheme(): void {
  apply(preferred());
}

export function setTheme(value: Theme): void {
  apply(value);
  try {
    window.localStorage.setItem(KEY, value);
  } catch {
    // Private windows may refuse storage; the theme still applies to this page.
  }
}
