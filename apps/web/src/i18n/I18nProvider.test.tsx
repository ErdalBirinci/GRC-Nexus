import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { I18nProvider } from "./I18nProvider";
import { LanguageToggle } from "./LanguageToggle";
import { useI18n } from "./useI18n";

function Sample() {
  const { t, locale } = useI18n();
  return (
    <div>
      <p>{t("navGovernance")}</p>
      <p>{t("missing" as never)}</p>
      <p data-testid="locale">{locale}</p>
      <LanguageToggle />
    </div>
  );
}

describe("i18n framework", () => {
  it("translates, falls back to the key and persists locale changes", async () => {
    window.localStorage.clear();
    const user = userEvent.setup();
    render(
      <I18nProvider>
        <Sample />
      </I18nProvider>,
    );

    expect(screen.getByText("Governance")).toBeInTheDocument();
    expect(screen.getByText("missing")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Switch language to Türkçe/ }));
    expect(screen.getByText("Yönetişim")).toBeInTheDocument();
    expect(screen.getByTestId("locale")).toHaveTextContent("tr");
    expect(window.localStorage.getItem("grc-nexus-locale")).toBe("tr");

    await user.click(screen.getByRole("button", { name: /Dili İngilizceye geçir/ }));
    expect(screen.getByText("Governance")).toBeInTheDocument();
  });
});
