import { apiRequest } from "./client";
import { createResponseParser } from "./parse";

export const riskStatuses = [
  "identified",
  "assessing",
  "treatment_planned",
  "in_treatment",
  "accepted",
  "closed",
] as const;
export type RiskStatus = (typeof riskStatuses)[number];

export const treatmentOptions = ["avoid", "mitigate", "transfer", "accept"] as const;
export type TreatmentOption = (typeof treatmentOptions)[number];

export const riskControlRelationships = ["mitigating", "detective", "supporting"] as const;
export type RiskControlRelationship = (typeof riskControlRelationships)[number];

export const treatmentStatuses = ["planned", "in_progress", "completed", "cancelled"] as const;
export type TreatmentStatus = (typeof treatmentStatuses)[number];

export interface MembershipRef {
  id: string;
  display_name: string;
  email: string;
}

export interface RiskCategory {
  id: string;
  name: string;
  description: string | null;
}

export interface CategorySummary {
  id: string;
  name: string;
}

export interface RiskControlRef {
  id: string;
  control_code: string;
  title: string;
  implementation_status: string;
  control_domain: string | null;
}

export interface RiskControlLink {
  id: string;
  risk_id: string;
  control: RiskControlRef;
  relationship_type: RiskControlRelationship;
  created_at: string;
  updated_at: string;
}

export interface RiskTreatment {
  id: string;
  risk_id: string;
  treatment_description: string;
  owner: MembershipRef;
  target_date: string;
  status: TreatmentStatus;
  created_at: string;
  updated_at: string;
}

export interface RiskStatusHistory {
  id: string;
  risk_id: string;
  from_status: RiskStatus | null;
  to_status: RiskStatus;
  changed_by: MembershipRef;
  changed_at: string;
  source: string;
  note: string | null;
}

export interface Risk {
  id: string;
  risk_code: string;
  title: string;
  risk_statement: string;
  cause: string | null;
  event: string | null;
  consequence: string | null;
  category: CategorySummary;
  owner: MembershipRef | null;
  treatment_option: TreatmentOption | null;
  status: RiskStatus;
  inherent_likelihood: number;
  inherent_impact: number;
  inherent_score: number;
  residual_likelihood: number | null;
  residual_impact: number | null;
  residual_score: number | null;
  scoring_model_version: string;
  review_date: string | null;
  control_count: number;
  treatment_count: number;
  created_at: string;
  updated_at: string;
}

export interface RiskDetail extends Risk {
  controls: RiskControlLink[];
  treatments: RiskTreatment[];
  status_history: RiskStatusHistory[];
}

export interface RiskInput {
  risk_code: string;
  title: string;
  risk_statement: string;
  cause: string | null;
  event: string | null;
  consequence: string | null;
  category_id: string;
  owner_membership_id: string | null;
  treatment_option: TreatmentOption | null;
  status: RiskStatus;
  inherent_likelihood: number;
  inherent_impact: number;
  residual_likelihood: number | null;
  residual_impact: number | null;
  review_date: string | null;
}

export interface RiskUpdateInput {
  title: string;
  risk_statement: string;
  cause: string | null;
  event: string | null;
  consequence: string | null;
  category_id: string;
  owner_membership_id: string | null;
  treatment_option: TreatmentOption | null;
  status: RiskStatus;
  inherent_likelihood: number;
  inherent_impact: number;
  residual_likelihood: number | null;
  residual_impact: number | null;
  review_date: string | null;
  status_note?: string;
}

export interface RiskControlLinkInput {
  relationship_type: RiskControlRelationship;
}

export interface RiskTreatmentInput {
  treatment_description: string;
  owner_membership_id: string;
  target_date: string;
  status: TreatmentStatus;
}

const parser = createResponseParser("The API returned an unexpected risk response.");

function organizationPath(organizationId: string): string {
  return `/organizations/${encodeURIComponent(organizationId)}`;
}

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T {
  if (typeof value === "string" && (allowed as readonly string[]).includes(value)) {
    return value as T;
  }
  throw parser.fail();
}

function numberValue(target: Record<string, unknown>, key: string): number {
  const value = target[key];
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw parser.fail();
  }
  return value;
}

function nullableNumber(target: Record<string, unknown>, key: string): number | null {
  return target[key] === null ? null : numberValue(target, key);
}

function parseMembershipRef(value: unknown): MembershipRef {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    display_name: parser.string(record, "display_name"),
    email: parser.string(record, "email"),
  };
}

function parseNullableMembershipRef(value: unknown): MembershipRef | null {
  return value === null ? null : parseMembershipRef(value);
}

function parseRiskCategory(value: unknown): RiskCategory {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    name: parser.string(record, "name"),
    description: parser.nullableString(record, "description"),
  };
}

function parseCategorySummary(value: unknown): CategorySummary {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    name: parser.string(record, "name"),
  };
}

function parseRisk(value: unknown): Risk {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    risk_code: parser.string(record, "risk_code"),
    title: parser.string(record, "title"),
    risk_statement: parser.string(record, "risk_statement"),
    cause: parser.nullableString(record, "cause"),
    event: parser.nullableString(record, "event"),
    consequence: parser.nullableString(record, "consequence"),
    category: parseCategorySummary(record.category),
    owner: parseNullableMembershipRef(record.owner),
    treatment_option:
      record.treatment_option === null ? null : oneOf(record.treatment_option, treatmentOptions),
    status: oneOf(record.status, riskStatuses),
    inherent_likelihood: numberValue(record, "inherent_likelihood"),
    inherent_impact: numberValue(record, "inherent_impact"),
    inherent_score: numberValue(record, "inherent_score"),
    residual_likelihood: nullableNumber(record, "residual_likelihood"),
    residual_impact: nullableNumber(record, "residual_impact"),
    residual_score: nullableNumber(record, "residual_score"),
    scoring_model_version: parser.string(record, "scoring_model_version"),
    review_date: parser.nullableString(record, "review_date"),
    control_count: numberValue(record, "control_count"),
    treatment_count: numberValue(record, "treatment_count"),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseRiskControlLink(value: unknown): RiskControlLink {
  const record = parser.record(value);
  const control = parser.record(record.control);
  return {
    id: parser.string(record, "id"),
    risk_id: parser.string(record, "risk_id"),
    control: {
      id: parser.string(control, "id"),
      control_code: parser.string(control, "control_code"),
      title: parser.string(control, "title"),
      implementation_status: parser.string(control, "implementation_status"),
      control_domain: parser.nullableString(control, "control_domain"),
    },
    relationship_type: oneOf(record.relationship_type, riskControlRelationships),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseRiskTreatment(value: unknown): RiskTreatment {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    risk_id: parser.string(record, "risk_id"),
    treatment_description: parser.string(record, "treatment_description"),
    owner: parseMembershipRef(record.owner),
    target_date: parser.string(record, "target_date"),
    status: oneOf(record.status, treatmentStatuses),
    created_at: parser.string(record, "created_at"),
    updated_at: parser.string(record, "updated_at"),
  };
}

function parseRiskStatusHistory(value: unknown): RiskStatusHistory {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    risk_id: parser.string(record, "risk_id"),
    from_status: record.from_status === null ? null : oneOf(record.from_status, riskStatuses),
    to_status: oneOf(record.to_status, riskStatuses),
    changed_by: parseMembershipRef(record.changed_by),
    changed_at: parser.string(record, "changed_at"),
    source: parser.string(record, "source"),
    note: parser.nullableString(record, "note"),
  };
}

function parseRiskDetail(value: unknown): RiskDetail {
  const record = parser.record(value);
  if (
    !Array.isArray(record.controls) ||
    !Array.isArray(record.treatments) ||
    !Array.isArray(record.status_history)
  ) {
    throw parser.fail();
  }
  return {
    ...parseRisk(record),
    controls: record.controls.map(parseRiskControlLink),
    treatments: record.treatments.map(parseRiskTreatment),
    status_history: record.status_history.map(parseRiskStatusHistory),
  };
}

export async function fetchRiskCategories(organizationId: string): Promise<RiskCategory[]> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/risk-categories`);
  return parser.items(raw).map(parseRiskCategory);
}

export async function fetchRisks(organizationId: string): Promise<Risk[]> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/risks`);
  return parser.items(raw).map(parseRisk);
}

export async function fetchRisk(organizationId: string, riskId: string): Promise<RiskDetail> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/risks/${encodeURIComponent(riskId)}`,
  );
  return parseRiskDetail(raw);
}

export async function createRisk(
  organizationId: string,
  payload: RiskInput,
  csrfToken: string | null,
): Promise<RiskDetail> {
  const raw = await apiRequest<unknown>(`${organizationPath(organizationId)}/risks`, {
    method: "POST",
    body: JSON.stringify(payload),
    csrfToken,
  });
  return parseRiskDetail(raw);
}

export async function updateRisk(
  organizationId: string,
  riskId: string,
  payload: RiskUpdateInput,
  csrfToken: string | null,
): Promise<RiskDetail> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/risks/${encodeURIComponent(riskId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseRiskDetail(raw);
}

export async function upsertRiskControl(
  organizationId: string,
  riskId: string,
  controlId: string,
  payload: RiskControlLinkInput,
  csrfToken: string | null,
): Promise<RiskControlLink> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/risks/${encodeURIComponent(riskId)}` +
      `/controls/${encodeURIComponent(controlId)}`,
    {
      method: "PUT",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseRiskControlLink(raw);
}

export async function removeRiskControl(
  organizationId: string,
  riskId: string,
  controlId: string,
  csrfToken: string | null,
): Promise<void> {
  await apiRequest<void>(
    `${organizationPath(organizationId)}/risks/${encodeURIComponent(riskId)}` +
      `/controls/${encodeURIComponent(controlId)}`,
    {
      method: "DELETE",
      csrfToken,
    },
  );
}

export async function createRiskTreatment(
  organizationId: string,
  riskId: string,
  payload: RiskTreatmentInput,
  csrfToken: string | null,
): Promise<RiskTreatment> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/risks/${encodeURIComponent(riskId)}/treatments`,
    {
      method: "POST",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseRiskTreatment(raw);
}

export async function updateRiskTreatment(
  organizationId: string,
  riskId: string,
  treatmentId: string,
  payload: RiskTreatmentInput,
  csrfToken: string | null,
): Promise<RiskTreatment> {
  const raw = await apiRequest<unknown>(
    `${organizationPath(organizationId)}/risks/${encodeURIComponent(riskId)}` +
      `/treatments/${encodeURIComponent(treatmentId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
      csrfToken,
    },
  );
  return parseRiskTreatment(raw);
}
