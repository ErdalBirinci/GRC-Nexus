import { apiRequest } from "./client";
import { createResponseParser } from "./parse";

export const coverageStatuses = ["covered", "partial", "gap"] as const;
export type CoverageStatus = (typeof coverageStatuses)[number];

export interface ComplianceMappedRequirement {
  requirement_id: string;
  requirement_code: string;
  title: string;
  framework_code: string;
  framework_name: string;
  relationship: string;
  rationale: string;
}

export interface ComplianceControl {
  id: string;
  control_code: string;
  title: string;
  implementation_status: string;
}

export interface ComplianceObligation {
  requirement_id: string;
  requirement_code: string;
  title: string;
  description: string;
  source_reference: string;
  framework_id: string;
  framework_code: string;
  framework_name: string;
  mapped_requirements: ComplianceMappedRequirement[];
  mapped_controls: ComplianceControl[];
  control_count: number;
  implemented_control_count: number;
  evidence_count: number;
  reviewed_evidence_count: number;
  status: CoverageStatus;
  suggestion: string;
}

export interface ComplianceFrameworkSummary {
  framework_id: string;
  framework_code: string;
  framework_name: string;
  total: number;
  covered: number;
  partial: number;
  gap: number;
}

export interface ComplianceSummary {
  total_obligations: number;
  covered: number;
  partial: number;
  gap: number;
  coverage_percent: number;
}

export interface ComplianceCoverage {
  organization_id: string;
  generated_at: string;
  summary: ComplianceSummary;
  frameworks: ComplianceFrameworkSummary[];
  items: ComplianceObligation[];
}

const parser = createResponseParser("The API returned an unexpected compliance response.");

function oneOf<T extends string>(value: unknown, allowed: readonly T[]): T {
  if (typeof value === "string" && (allowed as readonly string[]).includes(value)) {
    return value as T;
  }
  throw parser.fail();
}

function recordArray(value: unknown): unknown[] {
  if (!Array.isArray(value)) {
    throw parser.fail();
  }
  return value;
}

function parseMappedRequirement(value: unknown): ComplianceMappedRequirement {
  const record = parser.record(value);
  return {
    requirement_id: parser.string(record, "requirement_id"),
    requirement_code: parser.string(record, "requirement_code"),
    title: parser.string(record, "title"),
    framework_code: parser.string(record, "framework_code"),
    framework_name: parser.string(record, "framework_name"),
    relationship: parser.string(record, "relationship"),
    rationale: parser.string(record, "rationale"),
  };
}

function parseControl(value: unknown): ComplianceControl {
  const record = parser.record(value);
  return {
    id: parser.string(record, "id"),
    control_code: parser.string(record, "control_code"),
    title: parser.string(record, "title"),
    implementation_status: parser.string(record, "implementation_status"),
  };
}

function parseObligation(value: unknown): ComplianceObligation {
  const record = parser.record(value);
  return {
    requirement_id: parser.string(record, "requirement_id"),
    requirement_code: parser.string(record, "requirement_code"),
    title: parser.string(record, "title"),
    description: parser.string(record, "description"),
    source_reference: parser.string(record, "source_reference"),
    framework_id: parser.string(record, "framework_id"),
    framework_code: parser.string(record, "framework_code"),
    framework_name: parser.string(record, "framework_name"),
    mapped_requirements: recordArray(record.mapped_requirements).map(parseMappedRequirement),
    mapped_controls: recordArray(record.mapped_controls).map(parseControl),
    control_count: parser.number(record, "control_count"),
    implemented_control_count: parser.number(record, "implemented_control_count"),
    evidence_count: parser.number(record, "evidence_count"),
    reviewed_evidence_count: parser.number(record, "reviewed_evidence_count"),
    status: oneOf(record.status, coverageStatuses),
    suggestion: parser.string(record, "suggestion"),
  };
}

function parseFrameworkSummary(value: unknown): ComplianceFrameworkSummary {
  const record = parser.record(value);
  return {
    framework_id: parser.string(record, "framework_id"),
    framework_code: parser.string(record, "framework_code"),
    framework_name: parser.string(record, "framework_name"),
    total: parser.number(record, "total"),
    covered: parser.number(record, "covered"),
    partial: parser.number(record, "partial"),
    gap: parser.number(record, "gap"),
  };
}

function parseSummary(value: unknown): ComplianceSummary {
  const record = parser.record(value);
  return {
    total_obligations: parser.number(record, "total_obligations"),
    covered: parser.number(record, "covered"),
    partial: parser.number(record, "partial"),
    gap: parser.number(record, "gap"),
    coverage_percent: parser.number(record, "coverage_percent"),
  };
}

export async function fetchComplianceCoverage(
  organizationId: string,
  frameworkCode = "",
): Promise<ComplianceCoverage> {
  const params = new URLSearchParams();
  if (frameworkCode) {
    params.set("framework_code", frameworkCode);
  }
  const query = params.toString();
  const path = `/organizations/${encodeURIComponent(organizationId)}/compliance/coverage${
    query ? `?${query}` : ""
  }`;
  const raw = await apiRequest<unknown>(path);
  const record = parser.record(raw);
  return {
    organization_id: parser.string(record, "organization_id"),
    generated_at: parser.string(record, "generated_at"),
    summary: parseSummary(record.summary),
    frameworks: recordArray(record.frameworks).map(parseFrameworkSummary),
    items: recordArray(record.items).map(parseObligation),
  };
}
