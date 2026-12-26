import { Button } from "../components/Button";
import { useI18n } from "./useI18n";

export function LanguageToggle() {
  const { locale, setLocale, t } = useI18n();
  const nextLocale = locale === "en" ? "tr" : "en";
  const label = nextLocale === "en" ? t("languageSwitchToEnglish") : t("languageSwitchToTurkish");
  return (
    <Button variant="secondary" size="sm" aria-label={label} onClick={() => setLocale(nextLocale)}>
      {nextLocale === "tr" ? "Türkçe" : "English"}
    </Button>
  );
}
