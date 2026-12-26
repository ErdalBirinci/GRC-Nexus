import { useMutation } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";

import { createAiDraft, type AIDraft } from "../api/ai";
import { ApiError } from "../api/client";
import { useWorkspaceAccess } from "../app/useWorkspaceAccess";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";

export function AiDraftsPage() {
  const fieldId = useId();
  const access = useWorkspaceAccess();
  const [prompt, setPrompt] = useState("");
  const [draft, setDraft] = useState<AIDraft | null>(null);
  const canUse = access.can("ai.use");

  const draftMutation = useMutation({
    mutationFn: (value: string) => createAiDraft(access.organizationId, value, access.csrfToken),
    onSuccess: (created) => {
      setDraft(created);
    },
  });

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!prompt.trim()) {
      return;
    }
    draftMutation.mutate(prompt.trim());
  };

  const disabledError =
    draftMutation.error instanceof ApiError && draftMutation.error.code === "ai_disabled";

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">AI drafting boundary</p>
          <h1>AI drafting assistant</h1>
          <p className="page-lede">
            Create a cited draft from records you are allowed to read. The assistant is disabled by
            default and never changes records on its own.
          </p>
        </div>
        <span className="meta-chip">Draft only</span>
      </header>

      <Alert tone="info" title="Drafts only — no automatic changes" className="mt-6">
        Output is stored as a draft with citations. It does not update controls, risks, evidence,
        vendors or any other record. A person must review and copy any text before use.
      </Alert>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="ai-organization">Organization</label>
            <select
              id="ai-organization"
              className="select"
              value={access.organizationId}
              disabled={access.organizations.length === 0}
              onChange={(event) => {
                access.setSelectedOrganizationId(event.target.value);
                setDraft(null);
                draftMutation.reset();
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
        </div>
      </Card>

      {access.permissionsQuery.isPending ? (
        <p className="loading-note" role="status">
          Loading AI permissions...
        </p>
      ) : null}
      {access.permissionsQuery.isError ? (
        <ApiErrorAlert
          title="AI permissions could not be loaded"
          error={access.permissionsQuery.error}
        />
      ) : null}
      {access.permissionsQuery.isSuccess && !canUse ? (
        <Alert tone="danger" title="AI drafting access required">
          You need the ai.use permission to request a draft.
        </Alert>
      ) : null}

      {canUse ? (
        <>
          <Card aria-labelledby={`${fieldId}-prompt-heading`}>
            <div className="card-header">
              <div>
                <h2 id={`${fieldId}-prompt-heading`} className="card-title">
                  Request a draft
                </h2>
                <p className="card-description">
                  Describe the draft you need. Only sources you can read in this organization are
                  available as context.
                </p>
              </div>
            </div>
            <div className="card-body">
              <form className="form-grid" aria-label="AI draft request" onSubmit={handleSubmit}>
                <div className="field">
                  <label htmlFor={`${fieldId}-prompt`}>Prompt</label>
                  <textarea
                    id={`${fieldId}-prompt`}
                    className="textarea"
                    rows={5}
                    maxLength={2000}
                    required
                    value={prompt}
                    placeholder="Summarize the open high risks and cite the source records."
                    onChange={(event) => setPrompt(event.target.value)}
                  />
                  <p className="field-hint">Maximum 2000 characters.</p>
                </div>
                {draftMutation.isError && disabledError ? (
                  <Alert tone="info" title="AI is disabled">
                    The AI drafting boundary is turned off in this environment. No draft was
                    created. An operator can enable a configured provider before use.
                  </Alert>
                ) : null}
                {draftMutation.isError && !disabledError ? (
                  <ApiErrorAlert
                    title="AI draft could not be created"
                    error={draftMutation.error}
                  />
                ) : null}
                <div className="form-actions">
                  <Button type="submit" disabled={draftMutation.isPending || !access.csrfToken}>
                    {draftMutation.isPending ? "Creating draft..." : "Create draft"}
                  </Button>
                </div>
              </form>
            </div>
          </Card>

          {draft ? (
            <Card aria-labelledby={`${fieldId}-draft-heading`}>
              <div className="card-header">
                <div>
                  <h2 id={`${fieldId}-draft-heading`} className="card-title">
                    Draft result
                  </h2>
                  <p className="card-description">
                    Provider: {draft.provider}
                    {draft.model ? ` · Model: ${draft.model}` : ""} · Draft ID: {draft.id}
                  </p>
                </div>
              </div>
              <div className="card-body">
                <p className="cell-subtle">Prompt</p>
                <p>{draft.prompt}</p>
                <h3>Draft text</h3>
                <p style={{ whiteSpace: "pre-wrap" }}>{draft.draft_text}</p>
                <h3>Citations</h3>
                {draft.citations.length === 0 ? (
                  <p className="empty-state">No citations were returned.</p>
                ) : (
                  <ul className="report-item-list">
                    {draft.citations.map((citation) => (
                      <li
                        key={`${citation.source_type}-${citation.source_id}`}
                        className="report-item-row"
                      >
                        <div>
                          <p className="cell-primary">{citation.title}</p>
                          <p className="cell-subtle">
                            {citation.source_type} · {citation.source_id}
                          </p>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </Card>
          ) : null}
        </>
      ) : null}
    </>
  );
}
