import { createContext } from "react";

import { messages, type Locale, type MessageKey } from "./messages";

export interface I18nContextValue {
  locale: Locale;
  setLocale: (locale: Locale) => void;
  t: (key: MessageKey, vars?: Record<string, string | number>) => string;
}

function interpolate(template: string, vars?: Record<string, string | number>): string {
  if (!vars) {
    return template;
  }
  return template.replace(/\{(\w+)\}/g, (match, name: string) =>
    name in vars ? String(vars[name]) : match,
  );
}

export function translate(locale: Locale, key: MessageKey, vars?: Record<string, string | number>) {
  const template = messages[locale][key] ?? messages.en[key] ?? key;
  return interpolate(template, vars);
}

export const fallbackI18nValue: I18nContextValue = {
  locale: "en",
  setLocale: () => undefined,
  t: (key, vars) => translate("en", key, vars),
};

export const I18nContext = createContext<I18nContextValue>(fallbackI18nValue);
