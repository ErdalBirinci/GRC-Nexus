import { apiRequest } from "./client";
import { createResponseParser } from "./parse";

export interface OrganizationListItem {
  id: string;
  name: string;
  slug: string;
  status: string;
  timezone: string;
  default_locale: string;
  created_at: string;
  updated_at: string;
  membership_id: string;
}

const parser = createResponseParser("The API returned an unexpected organization response.");

function parseOrganization(value: unknown): OrganizationListItem {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    name: parser.string(record, "name"),
    slug: parser.string(record, "slug"),
    status: parser.string(record, "status"),
    timezone: parser.string(record, "timezone"),
    default_locale: parser.string(record, "default_locale"),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
    membership_id: parser.string(record, "membership_id"),
  };
}

export async function fetchOrganizations(): Promise<OrganizationListItem[]> {
  const raw = await apiRequest<unknown>("/organizations");
  return parser.items(raw).map(parseOrganization);
}
