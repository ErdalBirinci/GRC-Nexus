import { Link } from "react-router-dom";

import { useI18n } from "../i18n/useI18n";

export function NotFoundPage() {
  const { t } = useI18n();
  return (
    <div className="not-found">
      <p className="eyebrow">404</p>
      <h1>{t("notFoundTitle")}</h1>
      <p className="page-lede">{t("notFoundLede")}</p>
      <Link className="btn btn-primary btn-md" to="/">
        {t("notFoundBack")}
      </Link>
    </div>
  );
}
