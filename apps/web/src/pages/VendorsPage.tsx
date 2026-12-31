import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";

import {
  assessmentRiskRatings,
  assessmentStatuses,
  createVendor,
  createVendorAssessment,
  createVendorQuestionnaire,
  fetchVendor,
  fetchVendorQuestionnaire,
  fetchVendorQuestionnaires,
  fetchVendors,
  questionnaireAnswerOptions,
  sendVendorQuestionnaire,
  submitVendorQuestionnaire,
  updateVendor,
  vendorCategories,
  vendorCriticalities,
  vendorStatuses,
  type AssessmentRiskRating,
  type AssessmentStatus,
  type QuestionnaireAnswerInput,
  type QuestionnaireAnswerOption,
  type Vendor,
  type VendorAssessmentInput,
  type VendorCategory,
  type VendorCriticality,
  type VendorInput,
  type VendorStatus,
} from "../api/vendors";
import { useWorkspaceAccess } from "../app/useWorkspaceAccess";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

function labelFor(value: string): string {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function emptyVendorInput(): VendorInput {
  return {
    vendor_code: "",
    name: "",
    category: "software",
    description: null,
    criticality: "medium",
    status: "active",
    contact_name: null,
    contact_email: null,
    contact_phone: null,
    next_review_at: null,
  };
}

function emptyAssessmentInput(): VendorAssessmentInput {
  return {
    assessment_date: "",
    risk_rating: "medium",
    status: "planned",
    summary: "",
    next_review_at: null,
  };
}

export function VendorsPage() {
  const queryClient = useQueryClient();
  const fieldId = useId();
  const access = useWorkspaceAccess();
  const [search, setSearch] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [criticality, setCriticality] = useState<VendorCriticality | "">("");
  const [status, setStatus] = useState<VendorStatus | "">("");
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<Vendor | null>(null);
  const [form, setForm] = useState<VendorInput>(emptyVendorInput);
  const [selectedVendorId, setSelectedVendorId] = useState("");
  const [assessmentForm, setAssessmentForm] = useState<VendorAssessmentInput>(emptyAssessmentInput);
  const [questionnaireTitle, setQuestionnaireTitle] = useState("");
  const [questionnaireDueDate, setQuestionnaireDueDate] = useState("");
  const [selectedQuestionnaireId, setSelectedQuestionnaireId] = useState("");
  const [questionnaireAnswers, setQuestionnaireAnswers] = useState<
    Record<string, QuestionnaireAnswerOption>
  >({});
  const limit = 25;
  const canRead = access.can("vendor.read");
  const canManage = access.can("vendor.manage");

  const vendorsQuery = useQuery({
    queryKey: [
      "vendors",
      access.organizationId,
      access.identity,
      appliedSearch,
      criticality,
      status,
      offset,
    ],
    queryFn: () =>
      fetchVendors(access.organizationId, {
        search: appliedSearch,
        criticality,
        status,
        limit,
        offset,
      }),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const detailQuery = useQuery({
    queryKey: ["vendors", "detail", access.organizationId, selectedVendorId, access.identity],
    queryFn: () => fetchVendor(access.organizationId, selectedVendorId),
    enabled: Boolean(access.organizationId && selectedVendorId && canRead),
    retry: false,
  });

  const saveMutation = useMutation({
    mutationFn: (input: VendorInput) =>
      editing
        ? updateVendor(access.organizationId, editing.id, input, access.csrfToken)
        : createVendor(access.organizationId, input, access.csrfToken),
    onSuccess: async () => {
      setEditing(null);
      setForm(emptyVendorInput());
      await queryClient.invalidateQueries({ queryKey: ["vendors"] });
    },
  });

  const assessmentMutation = useMutation({
    mutationFn: (input: VendorAssessmentInput) =>
      createVendorAssessment(access.organizationId, selectedVendorId, input, access.csrfToken),
    onSuccess: async () => {
      setAssessmentForm(emptyAssessmentInput());
      await queryClient.invalidateQueries({ queryKey: ["vendors"] });
    },
  });

  const questionnairesQuery = useQuery({
    queryKey: [
      "vendors",
      "questionnaires",
      access.organizationId,
      selectedVendorId,
      access.identity,
    ],
    queryFn: () => fetchVendorQuestionnaires(access.organizationId, selectedVendorId),
    enabled: Boolean(access.organizationId && selectedVendorId && canRead),
    retry: false,
  });

  const questionnaireDetailQuery = useQuery({
    queryKey: [
      "vendors",
      "questionnaires",
      "detail",
      access.organizationId,
      selectedVendorId,
      selectedQuestionnaireId,
      access.identity,
    ],
    queryFn: () =>
      fetchVendorQuestionnaire(access.organizationId, selectedVendorId, selectedQuestionnaireId),
    enabled: Boolean(
      access.organizationId && selectedVendorId && selectedQuestionnaireId && canRead,
    ),
    retry: false,
  });

  const createQuestionnaireMutation = useMutation({
    mutationFn: () =>
      createVendorQuestionnaire(
        access.organizationId,
        selectedVendorId,
        { title: questionnaireTitle.trim(), due_date: questionnaireDueDate || null },
        access.csrfToken,
      ),
    onSuccess: async (created) => {
      setQuestionnaireTitle("");
      setQuestionnaireDueDate("");
      setSelectedQuestionnaireId(created.id);
      setQuestionnaireAnswers({});
      await queryClient.invalidateQueries({ queryKey: ["vendors"] });
    },
  });

  const sendQuestionnaireMutation = useMutation({
    mutationFn: (questionnaireId: string) =>
      sendVendorQuestionnaire(
        access.organizationId,
        selectedVendorId,
        questionnaireId,
        access.csrfToken,
      ),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["vendors"] });
    },
  });

  const submitQuestionnaireMutation = useMutation({
    mutationFn: (answers: QuestionnaireAnswerInput[]) =>
      submitVendorQuestionnaire(
        access.organizationId,
        selectedVendorId,
        selectedQuestionnaireId,
        answers,
        access.csrfToken,
      ),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["vendors"] });
    },
  });

  const selectedQuestionnaire = questionnaireDetailQuery.data;
  const storedQuestionnaireAnswers: Record<string, QuestionnaireAnswerOption> = {};
  if (selectedQuestionnaire) {
    for (const question of selectedQuestionnaire.questions) {
      if (question.answer) {
        storedQuestionnaireAnswers[question.code] = question.answer;
      }
    }
  }
  const selectedAnswers: Record<string, QuestionnaireAnswerOption> = {
    ...storedQuestionnaireAnswers,
    ...questionnaireAnswers,
  };

  const handleQuestionnaireCreate = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!questionnaireTitle.trim()) {
      return;
    }
    createQuestionnaireMutation.mutate();
  };

  const handleQuestionnaireSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedQuestionnaire) {
      return;
    }
    const answers: QuestionnaireAnswerInput[] = [];
    for (const question of selectedQuestionnaire.questions) {
      const answer = selectedAnswers[question.code];
      if (!answer) {
        return;
      }
      answers.push({ question_code: question.code, answer });
    }
    submitQuestionnaireMutation.mutate(answers);
  };

  const startEdit = (vendor: Vendor) => {
    setEditing(vendor);
    setForm({
      vendor_code: vendor.vendor_code,
      name: vendor.name,
      category: vendor.category,
      description: vendor.description,
      criticality: vendor.criticality,
      status: vendor.status,
      contact_name: vendor.contact_name,
      contact_email: vendor.contact_email,
      contact_phone: vendor.contact_phone,
      next_review_at: vendor.next_review_at,
    });
    saveMutation.reset();
  };

  const cancelEdit = () => {
    setEditing(null);
    setForm(emptyVendorInput());
    saveMutation.reset();
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!form.vendor_code.trim() || !form.name.trim()) {
      return;
    }
    saveMutation.mutate({
      ...form,
      vendor_code: form.vendor_code.trim().toUpperCase(),
      name: form.name.trim(),
      description: form.description?.trim() || null,
      contact_name: form.contact_name?.trim() || null,
      contact_email: form.contact_email?.trim() || null,
      contact_phone: form.contact_phone?.trim() || null,
      next_review_at: form.next_review_at || null,
    });
  };

  const handleAssessmentSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!assessmentForm.assessment_date || !assessmentForm.summary.trim()) {
      return;
    }
    assessmentMutation.mutate({
      ...assessmentForm,
      summary: assessmentForm.summary.trim(),
      next_review_at: assessmentForm.next_review_at || null,
    });
  };

  const data = vendorsQuery.data;
  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.limit)) : 1;
  const selectedVendor = detailQuery.data;
  const accountLabel = selectedVendorId ? selectedVendor?.vendor_code : null;

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Vendor risk</p>
          <h1>Vendor register</h1>
          <p className="page-lede">
            Record suppliers, their criticality and review assessments. Vendor data is limited to
            the selected organization.
          </p>
        </div>
        <span className="meta-chip">Synthetic demo data</span>
      </header>

      <Alert tone="info" title="Synthetic demo data" className="mt-6">
        This local build uses synthetic vendor records only. Do not enter real supplier or personal
        data.
      </Alert>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="vendors-organization">Organization</label>
            <select
              id="vendors-organization"
              className="select"
              value={access.organizationId}
              disabled={access.organizations.length === 0}
              onChange={(event) => {
                access.setSelectedOrganizationId(event.target.value);
                setOffset(0);
                setSelectedVendorId("");
                setSelectedQuestionnaireId("");
                cancelEdit();
              }}
            >
              {access.organizations.length === 0 ? (
                <option value="">No organization available</option>
              ) : null}
              {access.organizations.map((organization) => (
                <option key={organization.id} value={organization.id}>
                  {organization.name} ({organization.slug})
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="vendors-criticality-filter">Criticality</label>
            <select
              id="vendors-criticality-filter"
              className="select"
              value={criticality}
              onChange={(event) => {
                setOffset(0);
                setCriticality(event.target.value as VendorCriticality | "");
              }}
            >
              <option value="">All criticalities</option>
              {vendorCriticalities.map((value) => (
                <option key={value} value={value}>
                  {labelFor(value)}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="vendors-status-filter">Status</label>
            <select
              id="vendors-status-filter"
              className="select"
              value={status}
              onChange={(event) => {
                setOffset(0);
                setStatus(event.target.value as VendorStatus | "");
              }}
            >
              <option value="">All statuses</option>
              {vendorStatuses.map((value) => (
                <option key={value} value={value}>
                  {labelFor(value)}
                </option>
              ))}
            </select>
          </div>
        </div>
      </Card>

      {access.permissionsQuery.isPending ? (
        <p className="loading-note" role="status">
          Loading vendor permissions...
        </p>
      ) : null}
      {access.permissionsQuery.isError ? (
        <ApiErrorAlert
          title="Vendor permissions could not be loaded"
          error={access.permissionsQuery.error}
        />
      ) : null}
      {access.permissionsQuery.isSuccess && !canRead ? (
        <Alert tone="danger" title="Vendor access required">
          You need the vendor.read permission to view this register.
        </Alert>
      ) : null}

      {canRead ? (
        <>
          <Card>
            <div className="card-header">
              <div>
                <h2 className="card-title">Find vendors</h2>
                <p className="card-description">Search by vendor code, name or description.</p>
              </div>
            </div>
            <div className="card-body">
              <form
                className="form-row"
                role="search"
                onSubmit={(event) => {
                  event.preventDefault();
                  setOffset(0);
                  setAppliedSearch(search.trim());
                }}
              >
                <div className="field">
                  <label htmlFor={`${fieldId}-search`}>Search vendors</label>
                  <input
                    id={`${fieldId}-search`}
                    className="input"
                    value={search}
                    maxLength={120}
                    placeholder="Vendor code or name"
                    onChange={(event) => setSearch(event.target.value)}
                  />
                </div>
                <div className="form-actions">
                  <Button type="submit" variant="secondary">
                    Search
                  </Button>
                </div>
              </form>
            </div>
          </Card>

          {canManage ? (
            <Card aria-labelledby={`${fieldId}-form-heading`}>
              <div className="card-header">
                <div>
                  <h2 id={`${fieldId}-form-heading`} className="card-title">
                    {editing ? `Edit vendor ${editing.vendor_code}` : "Add a vendor"}
                  </h2>
                  <p className="card-description">
                    Keep contact details minimal and avoid sensitive personal data.
                  </p>
                </div>
              </div>
              <div className="card-body">
                <form className="form-grid" aria-label="Vendor details" onSubmit={handleSubmit}>
                  <div className="form-row">
                    <div className="field">
                      <label htmlFor={`${fieldId}-code`}>Vendor code</label>
                      <input
                        id={`${fieldId}-code`}
                        className="input"
                        value={form.vendor_code}
                        maxLength={64}
                        required
                        onChange={(event) => setForm({ ...form, vendor_code: event.target.value })}
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-name`}>Name</label>
                      <input
                        id={`${fieldId}-name`}
                        className="input"
                        value={form.name}
                        maxLength={200}
                        required
                        onChange={(event) => setForm({ ...form, name: event.target.value })}
                      />
                    </div>
                  </div>
                  <div className="form-row">
                    <div className="field">
                      <label htmlFor={`${fieldId}-category`}>Category</label>
                      <select
                        id={`${fieldId}-category`}
                        className="select"
                        value={form.category}
                        onChange={(event) =>
                          setForm({ ...form, category: event.target.value as VendorCategory })
                        }
                      >
                        {vendorCategories.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-criticality`}>Criticality</label>
                      <select
                        id={`${fieldId}-criticality`}
                        className="select"
                        value={form.criticality}
                        onChange={(event) =>
                          setForm({
                            ...form,
                            criticality: event.target.value as VendorCriticality,
                          })
                        }
                      >
                        {vendorCriticalities.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-status`}>Status</label>
                      <select
                        id={`${fieldId}-status`}
                        className="select"
                        value={form.status}
                        onChange={(event) =>
                          setForm({ ...form, status: event.target.value as VendorStatus })
                        }
                      >
                        {vendorStatuses.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                  <div className="form-row">
                    <div className="field">
                      <label htmlFor={`${fieldId}-contact-name`}>Contact name</label>
                      <input
                        id={`${fieldId}-contact-name`}
                        className="input"
                        value={form.contact_name ?? ""}
                        maxLength={200}
                        onChange={(event) =>
                          setForm({ ...form, contact_name: event.target.value || null })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-contact-email`}>Contact email</label>
                      <input
                        id={`${fieldId}-contact-email`}
                        className="input"
                        type="email"
                        value={form.contact_email ?? ""}
                        maxLength={320}
                        onChange={(event) =>
                          setForm({ ...form, contact_email: event.target.value || null })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-contact-phone`}>Contact phone</label>
                      <input
                        id={`${fieldId}-contact-phone`}
                        className="input"
                        value={form.contact_phone ?? ""}
                        maxLength={60}
                        onChange={(event) =>
                          setForm({ ...form, contact_phone: event.target.value || null })
                        }
                      />
                    </div>
                  </div>
                  <div className="form-row">
                    <div className="field">
                      <label htmlFor={`${fieldId}-next-review`}>Next review date</label>
                      <input
                        id={`${fieldId}-next-review`}
                        className="input"
                        type="date"
                        value={form.next_review_at ?? ""}
                        onChange={(event) =>
                          setForm({ ...form, next_review_at: event.target.value || null })
                        }
                      />
                    </div>
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-description`}>Description</label>
                    <textarea
                      id={`${fieldId}-description`}
                      className="textarea"
                      value={form.description ?? ""}
                      maxLength={2000}
                      rows={3}
                      onChange={(event) =>
                        setForm({ ...form, description: event.target.value || null })
                      }
                    />
                  </div>
                  {saveMutation.isError ? (
                    <ApiErrorAlert title="Vendor could not be saved" error={saveMutation.error} />
                  ) : null}
                  <div className="form-actions">
                    <Button type="submit" disabled={saveMutation.isPending}>
                      {saveMutation.isPending
                        ? "Saving..."
                        : editing
                          ? "Save changes"
                          : "Create vendor"}
                    </Button>
                    {editing ? (
                      <Button variant="secondary" onClick={cancelEdit}>
                        Cancel edit
                      </Button>
                    ) : null}
                  </div>
                </form>
              </div>
            </Card>
          ) : null}

          <Card aria-labelledby={`${fieldId}-list-heading`}>
            <div className="card-header">
              <div>
                <h2 id={`${fieldId}-list-heading`} className="card-title">
                  Vendor register
                </h2>
                <p className="card-description">
                  {data ? `${data.total} vendor(s) in this organization.` : "Loading vendors..."}
                </p>
              </div>
            </div>
            <div className="card-body">
              {vendorsQuery.isPending ? (
                <p className="loading-note" role="status">
                  Loading vendors...
                </p>
              ) : null}
              {vendorsQuery.isError ? (
                <ApiErrorAlert title="Vendors could not be loaded" error={vendorsQuery.error} />
              ) : null}
              {vendorsQuery.isSuccess && data && data.items.length === 0 ? (
                <p className="empty-state">No vendors match the current filters.</p>
              ) : null}
              {vendorsQuery.isSuccess && data && data.items.length > 0 ? (
                <>
                  <div className="table-wrap">
                    <table className="data-table">
                      <caption className="sr-only">Vendors in the selected organization</caption>
                      <thead>
                        <tr>
                          <th scope="col">Code</th>
                          <th scope="col">Name</th>
                          <th scope="col">Category</th>
                          <th scope="col">Criticality</th>
                          <th scope="col">Status</th>
                          <th scope="col">Assessments</th>
                          <th scope="col">Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.items.map((vendor) => (
                          <tr key={vendor.id}>
                            <td>{vendor.vendor_code}</td>
                            <td>{vendor.name}</td>
                            <td>{labelFor(vendor.category)}</td>
                            <td>
                              <StatusBadge
                                tone={
                                  vendor.criticality === "critical" || vendor.criticality === "high"
                                    ? "warning"
                                    : vendor.criticality === "medium"
                                      ? "info"
                                      : "success"
                                }
                              >
                                {labelFor(vendor.criticality)}
                              </StatusBadge>
                            </td>
                            <td>
                              <StatusBadge
                                tone={vendor.status === "active" ? "success" : "neutral"}
                              >
                                {labelFor(vendor.status)}
                              </StatusBadge>
                            </td>
                            <td>{vendor.assessment_count}</td>
                            <td>
                              <div className="table-actions">
                                <Button
                                  size="sm"
                                  variant="secondary"
                                  aria-label={`Open ${vendor.vendor_code}`}
                                  onClick={() => {
                                    setSelectedVendorId(vendor.id);
                                    setSelectedQuestionnaireId("");
                                    setQuestionnaireAnswers({});
                                    assessmentMutation.reset();
                                    createQuestionnaireMutation.reset();
                                    sendQuestionnaireMutation.reset();
                                    submitQuestionnaireMutation.reset();
                                  }}
                                >
                                  Open
                                </Button>
                                {canManage ? (
                                  <Button
                                    size="sm"
                                    variant="secondary"
                                    aria-label={`Edit ${vendor.vendor_code}`}
                                    onClick={() => startEdit(vendor)}
                                  >
                                    Edit
                                  </Button>
                                ) : null}
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="form-actions">
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={offset <= 0}
                      onClick={() => setOffset((value) => Math.max(0, value - limit))}
                    >
                      Previous page
                    </Button>
                    <span role="status">
                      Page {Math.floor(data.offset / data.limit) + 1} of {totalPages}
                    </span>
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={offset + limit >= data.total}
                      onClick={() => setOffset((value) => value + limit)}
                    >
                      Next page
                    </Button>
                  </div>
                </>
              ) : null}
            </div>
          </Card>

          {selectedVendorId ? (
            <Card aria-labelledby={`${fieldId}-detail-heading`}>
              <div className="card-header">
                <div>
                  <h2 id={`${fieldId}-detail-heading`} className="card-title">
                    {accountLabel ? `Vendor ${accountLabel}` : "Vendor detail"}
                  </h2>
                  <p className="card-description">
                    Assessment history and review outcomes for the selected vendor.
                  </p>
                </div>
              </div>
              <div className="card-body">
                {detailQuery.isPending ? (
                  <p className="loading-note" role="status">
                    Loading vendor detail...
                  </p>
                ) : null}
                {detailQuery.isError ? (
                  <ApiErrorAlert
                    title="Vendor detail could not be loaded"
                    error={detailQuery.error}
                  />
                ) : null}
                {selectedVendor ? (
                  <>
                    <dl className="detail-list">
                      <div>
                        <dt>Name</dt>
                        <dd>{selectedVendor.name}</dd>
                      </div>
                      <div>
                        <dt>Category</dt>
                        <dd>{labelFor(selectedVendor.category)}</dd>
                      </div>
                      <div>
                        <dt>Criticality</dt>
                        <dd>{labelFor(selectedVendor.criticality)}</dd>
                      </div>
                      <div>
                        <dt>Next review</dt>
                        <dd>{selectedVendor.next_review_at ?? "No date"}</dd>
                      </div>
                      {selectedVendor.contact_email ? (
                        <div>
                          <dt>Contact email</dt>
                          <dd>{selectedVendor.contact_email}</dd>
                        </div>
                      ) : null}
                    </dl>
                    {selectedVendor.description ? <p>{selectedVendor.description}</p> : null}
                    <h3>Assessments</h3>
                    {selectedVendor.assessments.length === 0 ? (
                      <p className="empty-state">No assessments recorded for this vendor.</p>
                    ) : (
                      <ul className="report-item-list">
                        {selectedVendor.assessments.map((assessment) => (
                          <li key={assessment.id} className="report-item-row">
                            <div>
                              <p className="cell-primary">
                                {assessment.assessment_date} · {labelFor(assessment.risk_rating)}
                              </p>
                              <p>{assessment.summary}</p>
                              <p className="cell-subtle">
                                {labelFor(assessment.status)} · assessed by{" "}
                                {assessment.assessed_by.display_name}
                              </p>
                            </div>
                          </li>
                        ))}
                      </ul>
                    )}
                    {canManage ? (
                      <form
                        className="form-grid"
                        aria-label="New vendor assessment"
                        onSubmit={handleAssessmentSubmit}
                      >
                        <h3>Add assessment</h3>
                        <div className="form-row">
                          <div className="field">
                            <label htmlFor={`${fieldId}-assessment-date`}>Assessment date</label>
                            <input
                              id={`${fieldId}-assessment-date`}
                              className="input"
                              type="date"
                              required
                              value={assessmentForm.assessment_date}
                              onChange={(event) =>
                                setAssessmentForm({
                                  ...assessmentForm,
                                  assessment_date: event.target.value,
                                })
                              }
                            />
                          </div>
                          <div className="field">
                            <label htmlFor={`${fieldId}-assessment-rating`}>Risk rating</label>
                            <select
                              id={`${fieldId}-assessment-rating`}
                              className="select"
                              value={assessmentForm.risk_rating}
                              onChange={(event) =>
                                setAssessmentForm({
                                  ...assessmentForm,
                                  risk_rating: event.target.value as AssessmentRiskRating,
                                })
                              }
                            >
                              {assessmentRiskRatings.map((value) => (
                                <option key={value} value={value}>
                                  {labelFor(value)}
                                </option>
                              ))}
                            </select>
                          </div>
                          <div className="field">
                            <label htmlFor={`${fieldId}-assessment-status`}>Status</label>
                            <select
                              id={`${fieldId}-assessment-status`}
                              className="select"
                              value={assessmentForm.status}
                              onChange={(event) =>
                                setAssessmentForm({
                                  ...assessmentForm,
                                  status: event.target.value as AssessmentStatus,
                                })
                              }
                            >
                              {assessmentStatuses.map((value) => (
                                <option key={value} value={value}>
                                  {labelFor(value)}
                                </option>
                              ))}
                            </select>
                          </div>
                        </div>
                        <div className="field">
                          <label htmlFor={`${fieldId}-assessment-summary`}>Summary</label>
                          <textarea
                            id={`${fieldId}-assessment-summary`}
                            className="textarea"
                            rows={3}
                            maxLength={2000}
                            required
                            value={assessmentForm.summary}
                            onChange={(event) =>
                              setAssessmentForm({
                                ...assessmentForm,
                                summary: event.target.value,
                              })
                            }
                          />
                        </div>
                        {assessmentMutation.isError ? (
                          <ApiErrorAlert
                            title="Assessment could not be saved"
                            error={assessmentMutation.error}
                          />
                        ) : null}
                        <div className="form-actions">
                          <Button type="submit" disabled={assessmentMutation.isPending}>
                            {assessmentMutation.isPending ? "Saving..." : "Add assessment"}
                          </Button>
                        </div>
                      </form>
                    ) : null}

                    <h3>Risk questionnaires</h3>
                    {questionnairesQuery.isError ? (
                      <ApiErrorAlert
                        title="Questionnaires could not be loaded"
                        error={questionnairesQuery.error}
                      />
                    ) : null}
                    {questionnairesQuery.data && questionnairesQuery.data.length === 0 ? (
                      <p className="empty-state">
                        No risk questionnaires recorded for this vendor.
                      </p>
                    ) : null}
                    {questionnairesQuery.data && questionnairesQuery.data.length > 0 ? (
                      <ul className="report-item-list">
                        {questionnairesQuery.data.map((questionnaire) => (
                          <li key={questionnaire.id} className="report-item-row">
                            <div>
                              <p className="cell-primary">
                                {questionnaire.title} · {labelFor(questionnaire.status)}
                              </p>
                              <p className="cell-subtle">
                                {questionnaire.score !== null && questionnaire.risk_rating
                                  ? `Score ${questionnaire.score}/100 · Rating ${labelFor(questionnaire.risk_rating)}`
                                  : "Not scored yet"}
                                {questionnaire.due_date ? ` · Due ${questionnaire.due_date}` : ""}
                              </p>
                            </div>
                            <div className="table-actions">
                              <Button
                                size="sm"
                                variant="secondary"
                                aria-label={`Open questionnaire ${questionnaire.title}`}
                                onClick={() => {
                                  setSelectedQuestionnaireId(questionnaire.id);
                                  submitQuestionnaireMutation.reset();
                                  sendQuestionnaireMutation.reset();
                                }}
                              >
                                {selectedQuestionnaireId === questionnaire.id ? "Selected" : "Open"}
                              </Button>
                            </div>
                          </li>
                        ))}
                      </ul>
                    ) : null}
                    {selectedQuestionnaire ? (
                      <div>
                        <h4>{selectedQuestionnaire.title}</h4>
                        <p className="field-hint">
                          Status: {labelFor(selectedQuestionnaire.status)}
                          {selectedQuestionnaire.score !== null && selectedQuestionnaire.risk_rating
                            ? ` · Score ${selectedQuestionnaire.score}/100 · Rating ${labelFor(selectedQuestionnaire.risk_rating)}`
                            : ""}
                        </p>
                        {sendQuestionnaireMutation.isError ? (
                          <ApiErrorAlert
                            title="Questionnaire could not be sent"
                            error={sendQuestionnaireMutation.error}
                          />
                        ) : null}
                        {canManage && selectedQuestionnaire.status === "draft" ? (
                          <div className="form-actions">
                            <Button
                              size="sm"
                              disabled={sendQuestionnaireMutation.isPending}
                              onClick={() =>
                                sendQuestionnaireMutation.mutate(selectedQuestionnaire.id)
                              }
                            >
                              {sendQuestionnaireMutation.isPending
                                ? "Sending..."
                                : "Send questionnaire"}
                            </Button>
                          </div>
                        ) : null}
                        <form
                          className="form-grid"
                          aria-label="Questionnaire answers"
                          onSubmit={handleQuestionnaireSubmit}
                        >
                          {selectedQuestionnaire.questions.map((question) => (
                            <div key={question.code} className="field">
                              <label htmlFor={`${fieldId}-${question.code}`}>{question.text}</label>
                              <select
                                id={`${fieldId}-${question.code}`}
                                className="select"
                                value={selectedAnswers[question.code] ?? ""}
                                required
                                disabled={!canManage || selectedQuestionnaire.status !== "sent"}
                                onChange={(event) =>
                                  setQuestionnaireAnswers({
                                    ...questionnaireAnswers,
                                    [question.code]: event.target
                                      .value as QuestionnaireAnswerOption,
                                  })
                                }
                              >
                                <option value="" disabled>
                                  Select an answer
                                </option>
                                {questionnaireAnswerOptions.map((option) => (
                                  <option key={option} value={option}>
                                    {labelFor(option)}
                                  </option>
                                ))}
                              </select>
                            </div>
                          ))}
                          {submitQuestionnaireMutation.isError ? (
                            <ApiErrorAlert
                              title="Questionnaire could not be submitted"
                              error={submitQuestionnaireMutation.error}
                            />
                          ) : null}
                          {canManage && selectedQuestionnaire.status === "sent" ? (
                            <div className="form-actions">
                              <Button
                                type="submit"
                                disabled={submitQuestionnaireMutation.isPending}
                              >
                                {submitQuestionnaireMutation.isPending
                                  ? "Submitting..."
                                  : "Submit answers"}
                              </Button>
                            </div>
                          ) : null}
                        </form>
                      </div>
                    ) : null}
                    {canManage ? (
                      <form
                        className="form-grid"
                        aria-label="New vendor questionnaire"
                        onSubmit={handleQuestionnaireCreate}
                      >
                        <h4>New questionnaire</h4>
                        <div className="form-row">
                          <div className="field">
                            <label htmlFor={`${fieldId}-questionnaire-title`}>
                              Questionnaire title
                            </label>
                            <input
                              id={`${fieldId}-questionnaire-title`}
                              className="input"
                              maxLength={200}
                              required
                              value={questionnaireTitle}
                              onChange={(event) => setQuestionnaireTitle(event.target.value)}
                            />
                          </div>
                          <div className="field">
                            <label htmlFor={`${fieldId}-questionnaire-due`}>Due date</label>
                            <input
                              id={`${fieldId}-questionnaire-due`}
                              type="date"
                              className="input"
                              value={questionnaireDueDate}
                              onChange={(event) => setQuestionnaireDueDate(event.target.value)}
                            />
                          </div>
                        </div>
                        {createQuestionnaireMutation.isError ? (
                          <ApiErrorAlert
                            title="Questionnaire could not be created"
                            error={createQuestionnaireMutation.error}
                          />
                        ) : null}
                        <div className="form-actions">
                          <Button type="submit" disabled={createQuestionnaireMutation.isPending}>
                            {createQuestionnaireMutation.isPending
                              ? "Creating..."
                              : "Create questionnaire"}
                          </Button>
                        </div>
                      </form>
                    ) : null}
                  </>
                ) : null}
              </div>
            </Card>
          ) : null}
        </>
      ) : null}
    </>
  );
}
