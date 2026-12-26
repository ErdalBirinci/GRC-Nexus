import { apiRequest } from "./client";
import { createResponseParser } from "./parse";

export interface AICitation {
  source_type: string;
  source_id: string;
  title: string;
}

export interface AIDraft {
  id: string;
  prompt: string;
  draft_text: string;
  citations: AICitation[];
  provider: string;
  model: string | null;
  created_at: string;
}

const parser = createResponseParser("The API returned an unexpected AI draft response.");

function parseCitation(value: unknown): AICitation {
  const record = parser.record(value);
  return {
    source_type: parser.string(record, "source_type"),
    source_id: parser.string(record, "source_id"),
    title: parser.string(record, "title"),
  };
}

function parseDraft(value: unknown): AIDraft {
  const record = parser.record(value);
  if (!Array.isArray(record.citations)) {
    throw parser.fail();
  }
  return {
    id: parser.string(record, "id"),
    prompt: parser.string(record, "prompt"),
    draft_text: parser.string(record, "draft_text"),
    citations: record.citations.map(parseCitation),
    provider: parser.string(record, "provider"),
    model: parser.nullableString(record, "model"),
    created_at: parser.string(record, "created_at"),
  };
}

export async function createAiDraft(
  organizationId: string,
  prompt: string,
  csrfToken: string | null,
): Promise<AIDraft> {
  const raw = await apiRequest<unknown>(
    `/ai/drafts?organization_id=${encodeURIComponent(organizationId)}`,
    {
      method: "POST",
      body: JSON.stringify({ prompt }),
      csrfToken,
    },
  );
  return parseDraft(raw);
}
