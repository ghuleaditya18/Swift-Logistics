import { createContext, useContext } from "react";

export const THEME_STORAGE_KEY = "swift-oms-theme";
export const VALID_THEMES = ["light", "dark", "system"];

export const ThemeContext = createContext({
  theme: "system",
  resolvedTheme: "light",
  setTheme: () => {},
});

export function getSystemPrefersDark() {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

export function resolveThemeMode(theme) {
  if (theme === "dark") return "dark";
  if (theme === "light") return "light";
  return getSystemPrefersDark() ? "dark" : "light";
}

export function useTheme() {
  return useContext(ThemeContext);
}
