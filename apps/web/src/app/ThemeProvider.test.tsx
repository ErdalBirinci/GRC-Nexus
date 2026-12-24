import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

import { ThemeProvider } from "./ThemeProvider";
import { THEME_STORAGE_KEY, useTheme } from "./theme-context";

function wrapper({ children }: { children: ReactNode }) {
  return <ThemeProvider>{children}</ThemeProvider>;
}

type ThemeListener = (event: MediaQueryListEvent) => void;

function mockSystemTheme(initialDark: boolean) {
  let listener: ThemeListener | null = null;
  const addEventListener = vi.fn((event: string, next: ThemeListener) => {
    if (event === "change") {
      listener = next;
    }
  });
  const removeEventListener = vi.fn((event: string, next: ThemeListener) => {
    if (event === "change" && listener === next) {
      listener = null;
    }
  });

  vi.spyOn(window, "matchMedia").mockReturnValue({
    matches: initialDark,
    media: "(prefers-color-scheme: dark)",
    onchange: null,
    addEventListener,
    removeEventListener,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  } as unknown as MediaQueryList);

  return {
    addEventListener,
    removeEventListener,
    emit(matches: boolean) {
      act(() => {
        listener?.({ matches } as MediaQueryListEvent);
      });
    },
    hasListener() {
      return listener !== null;
    },
  };
}

describe("ThemeProvider", () => {
  it("uses the theme prepared on the document element", () => {
    document.documentElement.dataset.theme = "dark";

    const { result } = renderHook(() => useTheme(), { wrapper });

    expect(result.current.theme).toBe("dark");
  });

  it("follows system changes until the user chooses a theme", () => {
    const system = mockSystemTheme(false);

    const { result } = renderHook(() => useTheme(), { wrapper });

    expect(result.current.theme).toBe("light");
    expect(system.addEventListener).toHaveBeenCalledWith("change", expect.any(Function));

    system.emit(true);
    expect(result.current.theme).toBe("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");

    act(() => result.current.toggleTheme());

    expect(result.current.theme).toBe("light");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
    expect(system.removeEventListener).toHaveBeenCalledWith("change", expect.any(Function));
    expect(system.hasListener()).toBe(false);

    system.emit(true);
    expect(result.current.theme).toBe("light");
  });

  it("does not subscribe to system changes when a choice is stored", () => {
    window.localStorage.setItem(THEME_STORAGE_KEY, "dark");
    const matchMedia = vi.spyOn(window, "matchMedia");

    const { result } = renderHook(() => useTheme(), { wrapper });

    expect(result.current.theme).toBe("dark");
    expect(matchMedia).not.toHaveBeenCalled();
  });

  it("toggles the theme, applies it to the document and stores the choice", () => {
    document.documentElement.dataset.theme = "light";
    const { result } = renderHook(() => useTheme(), { wrapper });

    act(() => result.current.toggleTheme());

    expect(result.current.theme).toBe("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");

    act(() => result.current.setTheme("light"));

    expect(result.current.theme).toBe("light");
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
  });

  it("throws a clear error when used outside the provider", () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => undefined);

    expect(() => renderHook(() => useTheme())).toThrow(
      "useTheme must be used inside ThemeProvider.",
    );
    consoleError.mockRestore();
  });
});
