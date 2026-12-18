import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

export type ColorSchemePreference = "system" | "light" | "dark";

interface ThemeContextValue {
  preference: ColorSchemePreference;
  resolvedTheme: "light" | "dark";
  setPreference: (pref: ColorSchemePreference) => void;
  toggleQuickTheme: () => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

function getSystemTheme(): "light" | "dark" {
  if (typeof window === "undefined") return "light";
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function readStoredPreference(): ColorSchemePreference {
  try {
    const val = localStorage.getItem("color-scheme");
    if (val === "light" || val === "dark") return val;
  } catch {
    // Ignore storage errors
  }
  return "system";
}

function applyMetaColorScheme(pref: ColorSchemePreference): void {
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (meta) {
    meta.setAttribute("content", pref === "system" ? "light dark" : pref);
  }
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [preference, setPreferenceState] = useState<ColorSchemePreference>(readStoredPreference);
  const [systemTheme, setSystemTheme] = useState<"light" | "dark">(getSystemTheme);

  const resolvedTheme: "light" | "dark" = preference === "system" ? systemTheme : preference;

  useEffect(() => {
    applyMetaColorScheme(preference);
  }, [preference]);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onSystemChange = () => setSystemTheme(mq.matches ? "dark" : "light");
    mq.addEventListener("change", onSystemChange);

    const onStorage = (e: StorageEvent) => {
      if (e.key === "color-scheme") {
        setPreferenceState(
          e.newValue === "light" || e.newValue === "dark" ? e.newValue : "system"
        );
      }
    };
    window.addEventListener("storage", onStorage);

    return () => {
      mq.removeEventListener("change", onSystemChange);
      window.removeEventListener("storage", onStorage);
    };
  }, []);

  const setPreference = (pref: ColorSchemePreference) => {
    setPreferenceState(pref);
    try {
      if (pref === "system") localStorage.removeItem("color-scheme");
      else localStorage.setItem("color-scheme", pref);
    } catch {
      // Ignore storage errors
    }
  };

  // Per Modern Web Guidance two-state quick toggle: revert to system if target matches OS
  const toggleQuickTheme = () => {
    const target: "light" | "dark" = resolvedTheme === "dark" ? "light" : "dark";
    if (target === systemTheme) {
      setPreference("system");
    } else {
      setPreference(target);
    }
  };

  return (
    <ThemeContext.Provider value={{ preference, resolvedTheme, setPreference, toggleQuickTheme }}>
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme() {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used inside ThemeProvider");
  return ctx;
}
