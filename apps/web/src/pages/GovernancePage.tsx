import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";

import {
  aiLifecycleStatuses,
  aiRiskClassifications,
  aiScreeningOutcomes,
  createAiSystem,
  createCrossFrameworkMapping,
  createFrameworkVersion,
  createRegulatoryUpdate,
  crossFrameworkRelationships,
  fetchAiSystems,
  fetchCrossFrameworkMappings,
  fetchFrameworkVersions,
  fetchRegulatoryUpdates,
  frameworkVersionStatuses,
  regulatoryImpactLevels,
  regulatoryUpdateStatuses,
  reviewCrossFrameworkMapping,
  updateAiSystem,
  updateFrameworkVersion,
  updateRegulatoryUpdate,
  type AiLifecycleStatus,
  type AiRiskClassification,
  type AiScreeningOutcome,
  type AiSystem,
  type AiSystemInput,
  type CrossFrameworkRelationship,
  type FrameworkVersion,
  type FrameworkVersionStatus,
  type MappingApprovalStatus,
  type RegulatoryImpactLevel,
  type RegulatoryUpdate,
  type RegulatoryUpdateInput,
  type RegulatoryUpdateStatus,
} from "../api/governance";
import { fetchFrameworks, fetchRequirements } from "../api/isms";
import { useWorkspaceAccess } from "../app/useWorkspaceAccess";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

type BadgeTone = "neutral" | "success" | "warning" | "info";

function labelFor(value: string): string {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function nullable(value: string): string | null {
  return value.trim().length > 0 ? value.trim() : null;
}

function toneFor(value: string): BadgeTone {
  if (["production", "approved", "active", "implemented"].includes(value)) return "success";
  if (["required", "high", "unacceptable", "prohibited", "rejected"].includes(value)) {
    return "warning";
  }
  if (["development", "assessing", "pending", "limited", "medium"].includes(value)) return "info";
  return "neutral";
}

interface AiFormState {
  system_code: string;
  name: string;
  provider: string;
  purpose: string;
  description: string;
  human_oversight: string;
  data_categories: string;
  model_reference: string;
  lifecycle_status: AiLifecycleStatus;
  risk_classification: AiRiskClassification;
  screening_outcome: AiScreeningOutcome;
  next_review_at: string;
}

function emptyAiForm(): AiFormState {
  return {
    system_code: "",
    name: "",
    provider: "",
    purpose: "",
    description: "",
    human_oversight: "",
    data_categories: "",
    model_reference: "",
    lifecycle_status: "proposed",
    risk_classification: "minimal",
    screening_outcome: "not_required",
    next_review_at: "",
  };
}

function aiFormFrom(item: AiSystem): AiFormState {
  return {
    system_code: item.system_code,
    name: item.name,
    provider: item.provider,
    purpose: item.purpose,
    description: item.description ?? "",
    human_oversight: item.human_oversight,
    data_categories: item.data_categories,
    model_reference: item.model_reference ?? "",
    lifecycle_status: item.lifecycle_status,
    risk_classification: item.risk_classification,
    screening_outcome: item.screening_outcome,
    next_review_at: item.next_review_at ?? "",
  };
}

interface RegulatoryFormState {
  reference_code: string;
  title: string;
  regulator: string;
  jurisdiction: string;
  summary: string;
  source_url: string;
  published_at: string;
  effective_at: string;
  impact_level: RegulatoryImpactLevel;
  status: RegulatoryUpdateStatus;
  impact_assessment: string;
}

function emptyRegulatoryForm(): RegulatoryFormState {
  return {
    reference_code: "",
    title: "",
    regulator: "",
    jurisdiction: "",
    summary: "",
    source_url: "",
    published_at: "",
    effective_at: "",
    impact_level: "medium",
    status: "new",
    impact_assessment: "",
  };
}

function regulatoryFormFrom(item: RegulatoryUpdate): RegulatoryFormState {
  return {
    reference_code: item.reference_code,
    title: item.title,
    regulator: item.regulator,
    jurisdiction: item.jurisdiction,
    summary: item.summary,
    source_url: item.source_url ?? "",
    published_at: item.published_at ?? "",
    effective_at: item.effective_at ?? "",
    impact_level: item.impact_level,
    status: item.status,
    impact_assessment: item.impact_assessment ?? "",
  };
}

export function GovernancePage() {
  const access = useWorkspaceAccess();
  const queryClient = useQueryClient();
  const fieldId = useId();

  const [aiFormOpen, setAiFormOpen] = useState(false);
  const [editingAi, setEditingAi] = useState<AiSystem | null>(null);
  const [aiForm, setAiForm] = useState<AiFormState>(emptyAiForm);

  const [regFormOpen, setRegFormOpen] = useState(false);
  const [editingReg, setEditingReg] = useState<RegulatoryUpdate | null>(null);
  const [regForm, setRegForm] = useState<RegulatoryFormState>(emptyRegulatoryForm);

  const [versionForm, setVersionForm] = useState({
    framework_id: "",
    version_label: "",
    status: "draft" as FrameworkVersionStatus,
    published_at: "",
    effective_from: "",
    effective_to: "",
    source_reference: "",
    change_summary: "",
  });

  const [mappingForm, setMappingForm] = useState({
    source_requirement_id: "",
    target_requirement_id: "",
    relationship: "equivalent" as CrossFrameworkRelationship,
    rationale: "",
  });
  const [reviewNotes, setReviewNotes] = useState<Record<string, string>>({});

  const permissionsReady = access.permissionsQuery.isSuccess;
  const canReadGovernance = permissionsReady && access.can("governance.read");
  const canManageGovernance = permissionsReady && access.can("governance.manage");
  const canReadFrameworks = permissionsReady && access.can("framework.read");
  const canManageFrameworks = permissionsReady && access.can("framework.manage");

  const aiQuery = useQuery({
    queryKey: ["governance", "ai-systems", access.organizationId, access.identity],
    queryFn: () => fetchAiSystems(access.organizationId),
    enabled: Boolean(access.organizationId && canReadGovernance),
    retry: false,
  });
  const regulatoryQuery = useQuery({
    queryKey: ["governance", "regulatory-updates", access.organizationId, access.identity],
    queryFn: () => fetchRegulatoryUpdates(access.organizationId),
    enabled: Boolean(access.organizationId && canReadGovernance),
    retry: false,
  });
  const versionsQuery = useQuery({
    queryKey: ["governance", "framework-versions", access.organizationId, access.identity],
    queryFn: () => fetchFrameworkVersions(access.organizationId),
    enabled: Boolean(access.organizationId && canReadFrameworks),
    retry: false,
  });
  const mappingsQuery = useQuery({
    queryKey: ["governance", "cross-framework-mappings", access.organizationId, access.identity],
    queryFn: () => fetchCrossFrameworkMappings(access.organizationId),
    enabled: Boolean(access.organizationId && canReadFrameworks),
    retry: false,
  });
  const frameworksQuery = useQuery({
    queryKey: ["governance", "frameworks", access.organizationId, access.identity],
    queryFn: () => fetchFrameworks(access.organizationId),
    enabled: Boolean(access.organizationId && canReadFrameworks),
    retry: false,
  });
  const requirementsQuery = useQuery({
    queryKey: ["governance", "requirements", access.organizationId, access.identity],
    queryFn: () => fetchRequirements(access.organizationId),
    enabled: Boolean(access.organizationId && canReadFrameworks),
    retry: false,
  });

  const invalidateGovernance = () => queryClient.invalidateQueries({ queryKey: ["governance"] });

  const aiMutation = useMutation({
    mutationFn: (state: AiFormState) => {
      const payload: AiSystemInput = {
        name: state.name.trim(),
        provider: state.provider.trim(),
        purpose: state.purpose.trim(),
        description: nullable(state.description),
        human_oversight: state.human_oversight.trim(),
        data_categories: state.data_categories.trim(),
        model_reference: nullable(state.model_reference),
        lifecycle_status: state.lifecycle_status,
        risk_classification: state.risk_classification,
        screening_outcome: state.screening_outcome,
        next_review_at: nullable(state.next_review_at),
      };
      if (editingAi) {
        return updateAiSystem(access.organizationId, editingAi.id, payload, access.csrfToken);
      }
      return createAiSystem(
        access.organizationId,
        { ...payload, system_code: state.system_code.trim() },
        access.csrfToken,
      );
    },
    onSuccess: async () => {
      setAiFormOpen(false);
      setEditingAi(null);
      setAiForm(emptyAiForm());
      await invalidateGovernance();
    },
  });

  const regulatoryMutation = useMutation({
    mutationFn: (state: RegulatoryFormState) => {
      const payload: RegulatoryUpdateInput = {
        title: state.title.trim(),
        regulator: state.regulator.trim(),
        jurisdiction: state.jurisdiction.trim(),
        summary: state.summary.trim(),
        source_url: nullable(state.source_url),
        published_at: nullable(state.published_at),
        effective_at: nullable(state.effective_at),
        impact_level: state.impact_level,
        status: state.status,
        impact_assessment: nullable(state.impact_assessment),
        affected_framework_id: editingReg?.affected_framework_id ?? null,
      };
      if (editingReg) {
        return updateRegulatoryUpdate(
          access.organizationId,
          editingReg.id,
          payload,
          access.csrfToken,
        );
      }
      return createRegulatoryUpdate(
        access.organizationId,
        { ...payload, reference_code: state.reference_code.trim() },
        access.csrfToken,
      );
    },
    onSuccess: async () => {
      setRegFormOpen(false);
      setEditingReg(null);
      setRegForm(emptyRegulatoryForm());
      await invalidateGovernance();
    },
  });

  const versionMutation = useMutation({
    mutationFn: (state: typeof versionForm) =>
      createFrameworkVersion(
        access.organizationId,
        {
          framework_id: state.framework_id,
          version_label: state.version_label.trim(),
          status: state.status,
          published_at: nullable(state.published_at),
          effective_from: nullable(state.effective_from),
          effective_to: nullable(state.effective_to),
          source_reference: nullable(state.source_reference),
          change_summary: nullable(state.change_summary),
        },
        access.csrfToken,
      ),
    onSuccess: async () => {
      setVersionForm({
        framework_id: "",
        version_label: "",
        status: "draft",
        published_at: "",
        effective_from: "",
        effective_to: "",
        source_reference: "",
        change_summary: "",
      });
      await invalidateGovernance();
    },
  });

  const versionStatusMutation = useMutation({
    mutationFn: (variables: { version: FrameworkVersion; status: FrameworkVersionStatus }) =>
      updateFrameworkVersion(
        access.organizationId,
        variables.version.id,
        { status: variables.status },
        access.csrfToken,
      ),
    onSuccess: () => invalidateGovernance(),
  });

  const mappingMutation = useMutation({
    mutationFn: (state: typeof mappingForm) =>
      createCrossFrameworkMapping(
        access.organizationId,
        {
          source_requirement_id: state.source_requirement_id,
          target_requirement_id: state.target_requirement_id,
          relationship: state.relationship,
          rationale: state.rationale.trim(),
        },
        access.csrfToken,
      ),
    onSuccess: async () => {
      setMappingForm({
        source_requirement_id: "",
        target_requirement_id: "",
        relationship: "equivalent",
        rationale: "",
      });
      await invalidateGovernance();
    },
  });

  const reviewMutation = useMutation({
    mutationFn: (variables: { mappingId: string; status: "approved" | "rejected"; note: string }) =>
      reviewCrossFrameworkMapping(
        access.organizationId,
        variables.mappingId,
        { status: variables.status, review_note: nullable(variables.note) },
        access.csrfToken,
      ),
    onSuccess: () => invalidateGovernance(),
  });

  const openAiEdit = (item: AiSystem) => {
    aiMutation.reset();
    setEditingAi(item);
    setAiForm(aiFormFrom(item));
    setAiFormOpen(true);
  };
  const openRegEdit = (item: RegulatoryUpdate) => {
    regulatoryMutation.reset();
    setEditingReg(item);
    setRegForm(regulatoryFormFrom(item));
    setRegFormOpen(true);
  };

  const aiSystems = aiQuery.data?.items ?? [];
  const regulatoryUpdates = regulatoryQuery.data?.items ?? [];
  const versions = versionsQuery.data?.items ?? [];
  const mappings = mappingsQuery.data?.items ?? [];
  const frameworks = frameworksQuery.data ?? [];
  const requirements = requirementsQuery.data ?? [];

  const submitAi = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    aiMutation.mutate(aiForm);
  };
  const submitRegulatory = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    regulatoryMutation.mutate(regForm);
  };

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Phase 13 · Governance</p>
          <h1>Governance</h1>
          <p className="page-lede">
            Track AI systems, regulatory updates, framework versions and cross-framework mapping
            approvals in one workspace.
          </p>
        </div>
        <span className="meta-chip">Synthetic data only</span>
      </header>

      {access.organizationsQuery.isPending ? (
        <p className="loading-note" role="status">
          Loading organizations...
        </p>
      ) : null}
      {access.organizationsQuery.isError ? (
        <ApiErrorAlert title="Organization access failed" error={access.organizationsQuery.error} />
      ) : null}
      {access.permissionsQuery.isError ? (
        <ApiErrorAlert
          title="Permissions could not be loaded"
          error={access.permissionsQuery.error}
        />
      ) : null}
      {access.organizationsQuery.isSuccess && !access.organizationId ? (
        <div className="admin-section">
          <Alert tone="info" title="No active organizations">
            Your account has no active organization memberships.
          </Alert>
        </div>
      ) : null}

      {access.organizationId && permissionsReady && !canReadGovernance && !canReadFrameworks ? (
        <div className="admin-section">
          <Alert tone="info" title="Governance access required">
            You need governance.read or framework.read to open this workspace.
          </Alert>
        </div>
      ) : null}

      {access.organizationId && canReadGovernance ? (
        <>
          <section className="admin-section" aria-labelledby="ai-systems-heading">
            <div className="admin-section-header">
              <div>
                <h2 id="ai-systems-heading">AI systems</h2>
                <p>
                  Inventory AI systems, classification and human oversight. Draft records support AI
                  governance review; they are not a legal opinion.
                </p>
              </div>
              {canManageGovernance ? (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    aiMutation.reset();
                    setEditingAi(null);
                    setAiForm(emptyAiForm());
                    setAiFormOpen((open) => !open);
                  }}
                >
                  {aiFormOpen && !editingAi ? "Close form" : "New AI system"}
                </Button>
              ) : null}
            </div>

            {aiQuery.isPending ? (
              <p className="loading-note" role="status">
                Loading AI systems...
              </p>
            ) : null}
            {aiQuery.isError ? (
              <ApiErrorAlert title="AI systems could not be loaded" error={aiQuery.error} />
            ) : null}

            {aiFormOpen && canManageGovernance ? (
              <Card>
                <div className="card-body">
                  <form
                    className="form-stack"
                    aria-label={editingAi ? "Edit AI system" : "Create AI system"}
                    onSubmit={submitAi}
                  >
                    <h3 className="card-title">
                      {editingAi ? `Edit ${editingAi.system_code}` : "New AI system"}
                    </h3>
                    <div className="form-grid">
                      <div className="field">
                        <label htmlFor={`${fieldId}-ai-code`}>System code</label>
                        <input
                          id={`${fieldId}-ai-code`}
                          className="input"
                          value={aiForm.system_code}
                          disabled={Boolean(editingAi)}
                          required
                          onChange={(event) =>
                            setAiForm({ ...aiForm, system_code: event.target.value })
                          }
                        />
                      </div>
                      <div className="field">
                        <label htmlFor={`${fieldId}-ai-name`}>Name</label>
                        <input
                          id={`${fieldId}-ai-name`}
                          className="input"
                          value={aiForm.name}
                          required
                          onChange={(event) => setAiForm({ ...aiForm, name: event.target.value })}
                        />
                      </div>
                      <div className="field">
                        <label htmlFor={`${fieldId}-ai-provider`}>Provider</label>
                        <input
                          id={`${fieldId}-ai-provider`}
                          className="input"
                          value={aiForm.provider}
                          required
                          onChange={(event) =>
                            setAiForm({ ...aiForm, provider: event.target.value })
                          }
                        />
                      </div>
                      <div className="field">
                        <label htmlFor={`${fieldId}-ai-lifecycle`}>Lifecycle status</label>
                        <select
                          id={`${fieldId}-ai-lifecycle`}
                          className="select"
                          value={aiForm.lifecycle_status}
                          onChange={(event) =>
                            setAiForm({
                              ...aiForm,
                              lifecycle_status: event.target.value as AiLifecycleStatus,
                            })
                          }
                        >
                          {aiLifecycleStatuses.map((value) => (
                            <option key={value} value={value}>
                              {labelFor(value)}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="field">
                        <label htmlFor={`${fieldId}-ai-risk`}>Risk classification</label>
                        <select
                          id={`${fieldId}-ai-risk`}
                          className="select"
                          value={aiForm.risk_classification}
                          onChange={(event) =>
                            setAiForm({
                              ...aiForm,
                              risk_classification: event.target.value as AiRiskClassification,
                            })
                          }
                        >
                          {aiRiskClassifications.map((value) => (
                            <option key={value} value={value}>
                              {labelFor(value)}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="field">
                        <label htmlFor={`${fieldId}-ai-screening`}>Screening outcome</label>
                        <select
                          id={`${fieldId}-ai-screening`}
                          className="select"
                          value={aiForm.screening_outcome}
                          onChange={(event) =>
                            setAiForm({
                              ...aiForm,
                              screening_outcome: event.target.value as AiScreeningOutcome,
                            })
                          }
                        >
                          {aiScreeningOutcomes.map((value) => (
                            <option key={value} value={value}>
                              {labelFor(value)}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="field">
                        <label htmlFor={`${fieldId}-ai-review`}>Next review date</label>
                        <input
                          id={`${fieldId}-ai-review`}
                          className="input"
                          type="date"
                          value={aiForm.next_review_at}
                          onChange={(event) =>
                            setAiForm({ ...aiForm, next_review_at: event.target.value })
                          }
                        />
                      </div>
                      <div className="field">
                        <label htmlFor={`${fieldId}-ai-model`}>Model reference</label>
                        <input
                          id={`${fieldId}-ai-model`}
                          className="input"
                          value={aiForm.model_reference}
                          onChange={(event) =>
                            setAiForm({ ...aiForm, model_reference: event.target.value })
                          }
                        />
                      </div>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-ai-purpose`}>Purpose</label>
                      <textarea
                        id={`${fieldId}-ai-purpose`}
                        className="input"
                        rows={2}
                        value={aiForm.purpose}
                        required
                        onChange={(event) => setAiForm({ ...aiForm, purpose: event.target.value })}
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-ai-description`}>Description</label>
                      <textarea
                        id={`${fieldId}-ai-description`}
                        className="input"
                        rows={2}
                        value={aiForm.description}
                        onChange={(event) =>
                          setAiForm({ ...aiForm, description: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-ai-oversight`}>Human oversight</label>
                      <textarea
                        id={`${fieldId}-ai-oversight`}
                        className="input"
                        rows={2}
                        value={aiForm.human_oversight}
                        required
                        onChange={(event) =>
                          setAiForm({ ...aiForm, human_oversight: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-ai-data`}>Data categories</label>
                      <textarea
                        id={`${fieldId}-ai-data`}
                        className="input"
                        rows={2}
                        value={aiForm.data_categories}
                        required
                        onChange={(event) =>
                          setAiForm({ ...aiForm, data_categories: event.target.value })
                        }
                      />
                    </div>
                    {aiMutation.error ? (
                      <ApiErrorAlert
                        title="AI system could not be saved"
                        error={aiMutation.error}
                      />
                    ) : null}
                    <div className="form-actions">
                      <Button type="submit" disabled={aiMutation.isPending}>
                        {aiMutation.isPending
                          ? "Saving..."
                          : editingAi
                            ? "Save AI system"
                            : "Create AI system"}
                      </Button>
                      <Button
                        variant="secondary"
                        onClick={() => {
                          setAiFormOpen(false);
                          setEditingAi(null);
                          aiMutation.reset();
                        }}
                      >
                        Cancel
                      </Button>
                    </div>
                  </form>
                </div>
              </Card>
            ) : null}

            {aiQuery.isSuccess ? (
              <div className="table-wrap" role="region" aria-label="AI systems table" tabIndex={0}>
                <table>
                  <thead>
                    <tr>
                      <th>Code</th>
                      <th>System</th>
                      <th>Provider</th>
                      <th>Lifecycle</th>
                      <th>Risk</th>
                      <th>Screening</th>
                      <th>Review</th>
                      {canManageGovernance ? <th>Actions</th> : null}
                    </tr>
                  </thead>
                  <tbody>
                    {aiSystems.map((item) => (
                      <tr key={item.id}>
                        <td>{item.system_code}</td>
                        <td>{item.name}</td>
                        <td>{item.provider}</td>
                        <td>
                          <StatusBadge tone={toneFor(item.lifecycle_status)}>
                            {labelFor(item.lifecycle_status)}
                          </StatusBadge>
                        </td>
                        <td>
                          <StatusBadge tone={toneFor(item.risk_classification)}>
                            {labelFor(item.risk_classification)}
                          </StatusBadge>
                        </td>
                        <td>{labelFor(item.screening_outcome)}</td>
                        <td>{item.next_review_at ?? "Not set"}</td>
                        {canManageGovernance ? (
                          <td>
                            <Button
                              variant="secondary"
                              size="sm"
                              aria-label={`Edit AI system ${item.system_code}`}
                              onClick={() => openAiEdit(item)}
                            >
                              Edit
                            </Button>
                          </td>
                        ) : null}
                      </tr>
                    ))}
                    {aiSystems.length === 0 ? (
                      <tr>
                        <td colSpan={canManageGovernance ? 8 : 7}>No AI systems recorded yet.</td>
                      </tr>
                    ) : null}
                  </tbody>
                </table>
              </div>
            ) : null}
          </section>

          <section className="admin-section" aria-labelledby="regulatory-heading">
            <div className="admin-section-header">
              <div>
                <h2 id="regulatory-heading">Regulatory updates</h2>
                <p>Record regulatory changes, assess impact and track implementation status.</p>
              </div>
              {canManageGovernance ? (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    regulatoryMutation.reset();
                    setEditingReg(null);
                    setRegForm(emptyRegulatoryForm());
                    setRegFormOpen((open) => !open);
                  }}
                >
                  {regFormOpen && !editingReg ? "Close form" : "New regulatory update"}
                </Button>
              ) : null}
            </div>

            {regulatoryQuery.isPending ? (
              <p className="loading-note" role="status">
                Loading regulatory updates...
              </p>
            ) : null}
            {regulatoryQuery.isError ? (
              <ApiErrorAlert
                title="Regulatory updates could not be loaded"
                error={regulatoryQuery.error}
              />
            ) : null}

            {regFormOpen && canManageGovernance ? (
              <Card>
                <div className="card-body">
                  <form
                    className="form-stack"
                    aria-label={editingReg ? "Edit regulatory update" : "Create regulatory update"}
                    onSubmit={submitRegulatory}
                  >
                    <h3 className="card-title">
                      {editingReg ? `Edit ${editingReg.reference_code}` : "New regulatory update"}
                    </h3>
                    <div className="form-grid">
                      <div className="field">
                        <label htmlFor={`${fieldId}-reg-code`}>Reference code</label>
                        <input
                          id={`${fieldId}-reg-code`}
                          className="input"
                          value={regForm.reference_code}
                          disabled={Boolean(editingReg)}
                          required
                          onChange={(event) =>
                            setRegForm({ ...regForm, reference_code: event.target.value })
                          }
                        />
                      </div>
                      <div className="field">
                        <label htmlFor={`${fieldId}-reg-title`}>Title</label>
                        <input
                          id={`${fieldId}-reg-title`}
                          className="input"
                          value={regForm.title}
                          required
                          onChange={(event) =>
                            setRegForm({ ...regForm, title: event.target.value })
                          }
                        />
                      </div>
                      <div className="field">
                        <label htmlFor={`${fieldId}-reg-regulator`}>Regulator</label>
                        <input
                          id={`${fieldId}-reg-regulator`}
                          className="input"
                          value={regForm.regulator}
                          required
                          onChange={(event) =>
                            setRegForm({ ...regForm, regulator: event.target.value })
                          }
                        />
                      </div>
                      <div className="field">
                        <label htmlFor={`${fieldId}-reg-jurisdiction`}>Jurisdiction</label>
                        <input
                          id={`${fieldId}-reg-jurisdiction`}
                          className="input"
                          value={regForm.jurisdiction}
                          required
                          onChange={(event) =>
                            setRegForm({ ...regForm, jurisdiction: event.target.value })
                          }
                        />
                      </div>
                      <div className="field">
                        <label htmlFor={`${fieldId}-reg-impact`}>Impact level</label>
                        <select
                          id={`${fieldId}-reg-impact`}
                          className="select"
                          value={regForm.impact_level}
                          onChange={(event) =>
                            setRegForm({
                              ...regForm,
                              impact_level: event.target.value as RegulatoryImpactLevel,
                            })
                          }
                        >
                          {regulatoryImpactLevels.map((value) => (
                            <option key={value} value={value}>
                              {labelFor(value)}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="field">
                        <label htmlFor={`${fieldId}-reg-status`}>Status</label>
                        <select
                          id={`${fieldId}-reg-status`}
                          className="select"
                          value={regForm.status}
                          onChange={(event) =>
                            setRegForm({
                              ...regForm,
                              status: event.target.value as RegulatoryUpdateStatus,
                            })
                          }
                        >
                          {regulatoryUpdateStatuses.map((value) => (
                            <option key={value} value={value}>
                              {labelFor(value)}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="field">
                        <label htmlFor={`${fieldId}-reg-published`}>Published date</label>
                        <input
                          id={`${fieldId}-reg-published`}
                          className="input"
                          type="date"
                          value={regForm.published_at}
                          onChange={(event) =>
                            setRegForm({ ...regForm, published_at: event.target.value })
                          }
                        />
                      </div>
                      <div className="field">
                        <label htmlFor={`${fieldId}-reg-effective`}>Effective date</label>
                        <input
                          id={`${fieldId}-reg-effective`}
                          className="input"
                          type="date"
                          value={regForm.effective_at}
                          onChange={(event) =>
                            setRegForm({ ...regForm, effective_at: event.target.value })
                          }
                        />
                      </div>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-reg-summary`}>Summary</label>
                      <textarea
                        id={`${fieldId}-reg-summary`}
                        className="input"
                        rows={2}
                        value={regForm.summary}
                        required
                        onChange={(event) =>
                          setRegForm({ ...regForm, summary: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-reg-url`}>Source URL</label>
                      <input
                        id={`${fieldId}-reg-url`}
                        className="input"
                        value={regForm.source_url}
                        onChange={(event) =>
                          setRegForm({ ...regForm, source_url: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-reg-assessment`}>Impact assessment</label>
                      <textarea
                        id={`${fieldId}-reg-assessment`}
                        className="input"
                        rows={2}
                        value={regForm.impact_assessment}
                        onChange={(event) =>
                          setRegForm({ ...regForm, impact_assessment: event.target.value })
                        }
                      />
                    </div>
                    {regulatoryMutation.error ? (
                      <ApiErrorAlert
                        title="Regulatory update could not be saved"
                        error={regulatoryMutation.error}
                      />
                    ) : null}
                    <div className="form-actions">
                      <Button type="submit" disabled={regulatoryMutation.isPending}>
                        {regulatoryMutation.isPending
                          ? "Saving..."
                          : editingReg
                            ? "Save regulatory update"
                            : "Create regulatory update"}
                      </Button>
                      <Button
                        variant="secondary"
                        onClick={() => {
                          setRegFormOpen(false);
                          setEditingReg(null);
                          regulatoryMutation.reset();
                        }}
                      >
                        Cancel
                      </Button>
                    </div>
                  </form>
                </div>
              </Card>
            ) : null}

            {regulatoryQuery.isSuccess ? (
              <div
                className="table-wrap"
                role="region"
                aria-label="Regulatory updates table"
                tabIndex={0}
              >
                <table>
                  <thead>
                    <tr>
                      <th>Reference</th>
                      <th>Title</th>
                      <th>Regulator</th>
                      <th>Jurisdiction</th>
                      <th>Impact</th>
                      <th>Status</th>
                      <th>Framework</th>
                      {canManageGovernance ? <th>Actions</th> : null}
                    </tr>
                  </thead>
                  <tbody>
                    {regulatoryUpdates.map((item) => (
                      <tr key={item.id}>
                        <td>{item.reference_code}</td>
                        <td>{item.title}</td>
                        <td>{item.regulator}</td>
                        <td>{item.jurisdiction}</td>
                        <td>
                          <StatusBadge tone={toneFor(item.impact_level)}>
                            {labelFor(item.impact_level)}
                          </StatusBadge>
                        </td>
                        <td>
                          <StatusBadge tone={toneFor(item.status)}>
                            {labelFor(item.status)}
                          </StatusBadge>
                        </td>
                        <td>{item.affected_framework_code ?? "Not linked"}</td>
                        {canManageGovernance ? (
                          <td>
                            <Button
                              variant="secondary"
                              size="sm"
                              aria-label={`Edit regulatory update ${item.reference_code}`}
                              onClick={() => openRegEdit(item)}
                            >
                              Edit
                            </Button>
                          </td>
                        ) : null}
                      </tr>
                    ))}
                    {regulatoryUpdates.length === 0 ? (
                      <tr>
                        <td colSpan={canManageGovernance ? 8 : 7}>
                          No regulatory updates recorded yet.
                        </td>
                      </tr>
                    ) : null}
                  </tbody>
                </table>
              </div>
            ) : null}
          </section>
        </>
      ) : null}

      {access.organizationId && canReadFrameworks ? (
        <section className="admin-section" aria-labelledby="frameworks-heading">
          <div className="admin-section-header">
            <div>
              <h2 id="frameworks-heading">Framework versions and cross-framework mappings</h2>
              <p>
                Track standard versions with effective dates and route cross-framework mappings
                through approval or rejection.
              </p>
            </div>
          </div>

          {versionsQuery.isPending ? (
            <p className="loading-note" role="status">
              Loading framework versions...
            </p>
          ) : null}
          {versionsQuery.isError ? (
            <ApiErrorAlert
              title="Framework versions could not be loaded"
              error={versionsQuery.error}
            />
          ) : null}

          {canManageFrameworks ? (
            <Card>
              <div className="card-body">
                <form
                  className="form-stack"
                  aria-label="Create framework version"
                  onSubmit={(event) => {
                    event.preventDefault();
                    versionMutation.mutate(versionForm);
                  }}
                >
                  <h3 className="card-title">New framework version</h3>
                  <div className="form-grid">
                    <div className="field">
                      <label htmlFor={`${fieldId}-ver-framework`}>Framework</label>
                      <select
                        id={`${fieldId}-ver-framework`}
                        className="select"
                        value={versionForm.framework_id}
                        required
                        onChange={(event) =>
                          setVersionForm({ ...versionForm, framework_id: event.target.value })
                        }
                      >
                        <option value="">Select a framework</option>
                        {frameworks.map((framework) => (
                          <option key={framework.id} value={framework.id}>
                            {framework.code} — {framework.name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-ver-label`}>Version label</label>
                      <input
                        id={`${fieldId}-ver-label`}
                        className="input"
                        value={versionForm.version_label}
                        required
                        onChange={(event) =>
                          setVersionForm({ ...versionForm, version_label: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-ver-status`}>Version status</label>
                      <select
                        id={`${fieldId}-ver-status`}
                        className="select"
                        value={versionForm.status}
                        onChange={(event) =>
                          setVersionForm({
                            ...versionForm,
                            status: event.target.value as FrameworkVersionStatus,
                          })
                        }
                      >
                        {frameworkVersionStatuses.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-ver-published`}>Published date</label>
                      <input
                        id={`${fieldId}-ver-published`}
                        className="input"
                        type="date"
                        value={versionForm.published_at}
                        onChange={(event) =>
                          setVersionForm({ ...versionForm, published_at: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-ver-from`}>Effective from</label>
                      <input
                        id={`${fieldId}-ver-from`}
                        className="input"
                        type="date"
                        value={versionForm.effective_from}
                        onChange={(event) =>
                          setVersionForm({ ...versionForm, effective_from: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-ver-to`}>Effective to</label>
                      <input
                        id={`${fieldId}-ver-to`}
                        className="input"
                        type="date"
                        value={versionForm.effective_to}
                        onChange={(event) =>
                          setVersionForm({ ...versionForm, effective_to: event.target.value })
                        }
                      />
                    </div>
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-ver-source`}>Source reference</label>
                    <input
                      id={`${fieldId}-ver-source`}
                      className="input"
                      value={versionForm.source_reference}
                      onChange={(event) =>
                        setVersionForm({ ...versionForm, source_reference: event.target.value })
                      }
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-ver-summary`}>Change summary</label>
                    <textarea
                      id={`${fieldId}-ver-summary`}
                      className="input"
                      rows={2}
                      value={versionForm.change_summary}
                      onChange={(event) =>
                        setVersionForm({ ...versionForm, change_summary: event.target.value })
                      }
                    />
                  </div>
                  {versionMutation.error ? (
                    <ApiErrorAlert
                      title="Framework version could not be saved"
                      error={versionMutation.error}
                    />
                  ) : null}
                  <div className="form-actions">
                    <Button type="submit" disabled={versionMutation.isPending}>
                      {versionMutation.isPending ? "Saving..." : "Create version"}
                    </Button>
                  </div>
                </form>
              </div>
            </Card>
          ) : null}

          {versionsQuery.isSuccess ? (
            <div
              className="table-wrap"
              role="region"
              aria-label="Framework versions table"
              tabIndex={0}
            >
              <table>
                <thead>
                  <tr>
                    <th>Framework</th>
                    <th>Version</th>
                    <th>Status</th>
                    <th>Published</th>
                    <th>Effective from</th>
                    <th>Effective to</th>
                    <th>Change summary</th>
                    {canManageFrameworks ? <th>Actions</th> : null}
                  </tr>
                </thead>
                <tbody>
                  {versions.map((version) => (
                    <tr key={version.id}>
                      <td>{version.framework_code}</td>
                      <td>{version.version_label}</td>
                      <td>
                        <StatusBadge tone={toneFor(version.status)}>
                          {labelFor(version.status)}
                        </StatusBadge>
                      </td>
                      <td>{version.published_at ?? "Not set"}</td>
                      <td>{version.effective_from ?? "Not set"}</td>
                      <td>{version.effective_to ?? "Open"}</td>
                      <td>{version.change_summary ?? "No summary"}</td>
                      {canManageFrameworks ? (
                        <td>
                          <div className="button-row">
                            {version.status !== "active" ? (
                              <Button
                                size="sm"
                                variant="secondary"
                                disabled={versionStatusMutation.isPending}
                                aria-label={`Activate version ${version.framework_code} ${version.version_label}`}
                                onClick={() =>
                                  versionStatusMutation.mutate({ version, status: "active" })
                                }
                              >
                                Activate
                              </Button>
                            ) : null}
                            {version.status !== "retired" ? (
                              <Button
                                size="sm"
                                variant="secondary"
                                disabled={versionStatusMutation.isPending}
                                aria-label={`Retire version ${version.framework_code} ${version.version_label}`}
                                onClick={() =>
                                  versionStatusMutation.mutate({ version, status: "retired" })
                                }
                              >
                                Retire
                              </Button>
                            ) : null}
                          </div>
                        </td>
                      ) : null}
                    </tr>
                  ))}
                  {versions.length === 0 ? (
                    <tr>
                      <td colSpan={canManageFrameworks ? 8 : 7}>
                        No framework versions recorded yet.
                      </td>
                    </tr>
                  ) : null}
                </tbody>
              </table>
            </div>
          ) : null}

          <Card>
            <div className="card-header">
              <h3 className="card-title">Cross-framework mappings</h3>
            </div>
            <div className="card-body">
              {canManageFrameworks ? (
                <form
                  className="form-stack"
                  aria-label="Create cross-framework mapping"
                  onSubmit={(event) => {
                    event.preventDefault();
                    mappingMutation.mutate(mappingForm);
                  }}
                >
                  <div className="form-grid">
                    <div className="field">
                      <label htmlFor={`${fieldId}-map-source`}>Source requirement</label>
                      <select
                        id={`${fieldId}-map-source`}
                        className="select"
                        value={mappingForm.source_requirement_id}
                        required
                        onChange={(event) =>
                          setMappingForm({
                            ...mappingForm,
                            source_requirement_id: event.target.value,
                          })
                        }
                      >
                        <option value="">Select source requirement</option>
                        {requirements.map((requirement) => (
                          <option key={requirement.id} value={requirement.id}>
                            {requirement.requirement_code} — {requirement.title}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-map-target`}>Target requirement</label>
                      <select
                        id={`${fieldId}-map-target`}
                        className="select"
                        value={mappingForm.target_requirement_id}
                        required
                        onChange={(event) =>
                          setMappingForm({
                            ...mappingForm,
                            target_requirement_id: event.target.value,
                          })
                        }
                      >
                        <option value="">Select target requirement</option>
                        {requirements.map((requirement) => (
                          <option key={requirement.id} value={requirement.id}>
                            {requirement.requirement_code} — {requirement.title}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-map-rel`}>Relationship</label>
                      <select
                        id={`${fieldId}-map-rel`}
                        className="select"
                        value={mappingForm.relationship}
                        onChange={(event) =>
                          setMappingForm({
                            ...mappingForm,
                            relationship: event.target.value as CrossFrameworkRelationship,
                          })
                        }
                      >
                        {crossFrameworkRelationships.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-map-rationale`}>Rationale</label>
                    <textarea
                      id={`${fieldId}-map-rationale`}
                      className="input"
                      rows={2}
                      required
                      value={mappingForm.rationale}
                      onChange={(event) =>
                        setMappingForm({ ...mappingForm, rationale: event.target.value })
                      }
                    />
                  </div>
                  {mappingMutation.error ? (
                    <ApiErrorAlert
                      title="Mapping could not be created"
                      error={mappingMutation.error}
                    />
                  ) : null}
                  <div className="form-actions">
                    <Button type="submit" size="sm" disabled={mappingMutation.isPending}>
                      {mappingMutation.isPending ? "Saving..." : "Create mapping"}
                    </Button>
                  </div>
                </form>
              ) : null}

              {mappingsQuery.isSuccess ? (
                <div
                  className="table-wrap"
                  role="region"
                  aria-label="Cross-framework mappings table"
                  tabIndex={0}
                >
                  <table>
                    <thead>
                      <tr>
                        <th>Source</th>
                        <th>Target</th>
                        <th>Relationship</th>
                        <th>Rationale</th>
                        <th>Status</th>
                        {canManageFrameworks ? <th>Review</th> : null}
                      </tr>
                    </thead>
                    <tbody>
                      {mappings.map((mapping) => {
                        const status: MappingApprovalStatus = mapping.status;
                        const note = reviewNotes[mapping.id] ?? "";
                        return (
                          <tr key={mapping.id}>
                            <td>
                              {mapping.source_requirement.framework_code}{" "}
                              {mapping.source_requirement.requirement_code}
                            </td>
                            <td>
                              {mapping.target_requirement.framework_code}{" "}
                              {mapping.target_requirement.requirement_code}
                            </td>
                            <td>{labelFor(mapping.relationship)}</td>
                            <td>{mapping.rationale}</td>
                            <td>
                              <StatusBadge tone={toneFor(status)}>{labelFor(status)}</StatusBadge>
                              {mapping.review_note ? (
                                <p className="meta-text">{mapping.review_note}</p>
                              ) : null}
                            </td>
                            {canManageFrameworks ? (
                              <td>
                                {status === "pending" ? (
                                  <div className="form-stack">
                                    <label
                                      htmlFor={`${fieldId}-note-${mapping.id}`}
                                      className="field-hint"
                                    >
                                      Review note
                                    </label>
                                    <input
                                      id={`${fieldId}-note-${mapping.id}`}
                                      className="input"
                                      aria-label={`Review note for ${mapping.source_requirement.requirement_code} to ${mapping.target_requirement.requirement_code}`}
                                      value={note}
                                      onChange={(event) =>
                                        setReviewNotes({
                                          ...reviewNotes,
                                          [mapping.id]: event.target.value,
                                        })
                                      }
                                    />
                                    <div className="button-row">
                                      <Button
                                        size="sm"
                                        disabled={reviewMutation.isPending}
                                        aria-label={`Approve mapping ${mapping.source_requirement.requirement_code} to ${mapping.target_requirement.requirement_code}`}
                                        onClick={() =>
                                          reviewMutation.mutate({
                                            mappingId: mapping.id,
                                            status: "approved",
                                            note,
                                          })
                                        }
                                      >
                                        Approve
                                      </Button>
                                      <Button
                                        size="sm"
                                        variant="secondary"
                                        disabled={reviewMutation.isPending || !note.trim()}
                                        aria-label={`Reject mapping ${mapping.source_requirement.requirement_code} to ${mapping.target_requirement.requirement_code}`}
                                        onClick={() =>
                                          reviewMutation.mutate({
                                            mappingId: mapping.id,
                                            status: "rejected",
                                            note,
                                          })
                                        }
                                      >
                                        Reject
                                      </Button>
                                    </div>
                                  </div>
                                ) : (
                                  <span className="meta-text">
                                    Reviewed by {mapping.reviewed_by?.display_name ?? "system"}
                                  </span>
                                )}
                              </td>
                            ) : null}
                          </tr>
                        );
                      })}
                      {mappings.length === 0 ? (
                        <tr>
                          <td colSpan={canManageFrameworks ? 6 : 5}>
                            No cross-framework mappings recorded yet.
                          </td>
                        </tr>
                      ) : null}
                    </tbody>
                  </table>
                </div>
              ) : null}
              {mappingsQuery.isError ? (
                <ApiErrorAlert title="Mappings could not be loaded" error={mappingsQuery.error} />
              ) : null}
              {reviewMutation.error ? (
                <ApiErrorAlert title="Mapping review failed" error={reviewMutation.error} />
              ) : null}
            </div>
          </Card>
        </section>
      ) : null}

      {access.organizationId && permissionsReady && canReadGovernance && !canManageGovernance ? (
        <p className="field-hint">Read-only view: governance.manage is needed to change records.</p>
      ) : null}
    </>
  );
}
