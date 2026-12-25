import { ApiError } from "./client";

export interface ResponseParser {
  fail(): ApiError;
  record(value: unknown): Record<string, unknown>;
  string(record: Record<string, unknown>, key: string): string;
  nullableString(record: Record<string, unknown>, key: string): string | null;
  number(record: Record<string, unknown>, key: string): number;
  stringArray(value: unknown): string[];
  items(raw: unknown): unknown[];
}

export function createResponseParser(message: string): ResponseParser {
  const fail = () =>
    new ApiError(message, {
      status: null,
      code: "invalid_response",
      requestId: null,
    });

  const record = (value: unknown): Record<string, unknown> => {
    if (typeof value !== "object" || value === null) {
      throw fail();
    }
    return value as Record<string, unknown>;
  };

  const string = (target: Record<string, unknown>, key: string): string => {
    const value = target[key];
    if (typeof value !== "string" || value.length === 0) {
      throw fail();
    }
    return value;
  };

  const nullableString = (target: Record<string, unknown>, key: string): string | null => {
    const value = target[key];
    if (value === null) {
      return null;
    }
    if (typeof value !== "string") {
      throw fail();
    }
    return value;
  };

  const number = (target: Record<string, unknown>, key: string): number => {
    const value = target[key];
    if (typeof value !== "number" || !Number.isFinite(value)) {
      throw fail();
    }
    return value;
  };

  const stringArray = (value: unknown): string[] => {
    if (!Array.isArray(value) || !value.every((item): item is string => typeof item === "string")) {
      throw fail();
    }
    return value;
  };

  const items = (raw: unknown): unknown[] => {
    const target = record(raw);
    if (!Array.isArray(target.items)) {
      throw fail();
    }
    return target.items;
  };

  return { fail, record, string, nullableString, number, stringArray, items };
}
