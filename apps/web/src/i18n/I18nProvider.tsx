import { useCallback, useMemo, useState, type ReactNode } from "react";

import { I18nContext, translate, type I18nContextValue } from "./context";
import type { Locale } from "./messages";

const STORAGE_KEY = "grc-nexus-locale";

function storedLocale(): Locale {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (stored === "tr" || stored === "en") {
      return stored;
    }
  } catch {
    // Storage can be unavailable in private or embedded contexts.
  }
  if (typeof navigator !== "undefined" && navigator.language?.toLowerCase().startsWith("tr")) {
    return "tr";
  }
  return "en";
}

export function I18nProvider({
  children,
  initialLocale,
}: {
  children: ReactNode;
  initialLocale?: Locale;
}) {
  const [locale, setLocaleState] = useState<Locale>(() => initialLocale ?? storedLocale());

  const setLocale = useCallback((next: Locale) => {
    setLocaleState(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // Storage can be unavailable in private or embedded contexts.
    }
  }, []);

  const value = useMemo<I18nContextValue>(
    () => ({
      locale,
      setLocale,
      t: (key, vars) => translate(locale, key, vars),
    }),
    [locale, setLocale],
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}
