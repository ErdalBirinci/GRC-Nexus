import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { fetchMemberships, type Membership } from "../api/administration";
import { devIdentityOptions, getDevIdentity, setDevIdentity } from "../api/devIdentity";
import { fetchControls, type Control } from "../api/isms";
import { fetchOrganizations } from "../api/organizations";
import {
  createRisk,
  createRiskTreatment,
  fetchRisk,
  fetchRiskCategories,
  fetchRisks,
  removeRiskControl,
  riskControlRelationships,
  riskStatuses,
  treatmentOptions,
  treatmentStatuses,
  updateRisk,
  updateRiskTreatment,
  upsertRiskControl,
  type MembershipRef,
  type RiskCategory,
  type RiskControlLinkInput,
  type RiskControlRelationship,
  type RiskDetail,
  type RiskInput,
  type RiskStatus,
  type RiskTreatment,
  type RiskTreatmentInput,
  type RiskUpdateInput,
  type TreatmentOption,
  type TreatmentStatus,
} from "../api/risks";
import { useAuthSession } from "../app/useAuthSession";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { RegisterImportPanel } from "../components/RegisterImportPanel";
import { StatusBadge } from "../components/StatusBadge";

type BadgeTone = "neutral" | "success" | "warning" | "info";
type OwnerOption = Pick<Membership | MembershipRef, "id" | "display_name" | "email">;

const riskStatusLabels: Record<RiskStatus, string> = {
  identified: "Identified",
  assessing: "Assessing",
  treatment_planned: "Treatment planned",
  in_treatment: "In treatment",
  accepted: "Accepted",
  closed: "Closed",
};

const treatmentOptionLabels: Record<TreatmentOption, string> = {
  avoid: "Avoid",
  mitigate: "Mitigate",
  transfer: "Transfer",
  accept: "Accept",
};

const relationshipLabels: Record<RiskControlRelationship, string> = {
  mitigating: "Mitigating",
  detective: "Detective",
  supporting: "Supporting",
};

const treatmentStatusLabels: Record<TreatmentStatus, string> = {
  planned: "Planned",
  in_progress: "In progress",
  completed: "Completed",
  cancelled: "Cancelled",
};

const controlStatusLabels: Record<string, string> = {
  not_assessed: "Not assessed",
  planned: "Planned",
  in_progress: "In progress",
  implemented: "Implemented",
  not_applicable: "Not applicable",
  needs_improvement: "Needs improvement",
};

const likelihoodLabels: Record<number, string> = {
  1: "1 · Rare",
  2: "2 · Unlikely",
  3: "3 · Possible",
  4: "4 · Likely",
  5: "5 · Almost certain",
};

const impactLabels: Record<number, string> = {
  1: "1 · Negligible",
  2: "2 · Minor",
  3: "3 · Moderate",
  4: "4 · Major",
  5: "5 · Severe",
};

const dateTimeFormatter = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
});

function formatTimestamp(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return dateTimeFormatter.format(date);
}

function scoreBand(score: number): string {
  if (score >= 15) {
    return "Critical";
  }
  if (score >= 10) {
    return "High";
  }
  if (score >= 5) {
    return "Medium";
  }
  return "Low";
}

function scoreTone(score: number): BadgeTone {
  if (score >= 10) {
    return "warning";
  }
  if (score >= 5) {
    return "info";
  }
  return "success";
}

function riskStatusTone(status: RiskStatus): BadgeTone {
  switch (status) {
    case "closed":
    case "accepted":
      return "success";
    case "treatment_planned":
    case "in_treatment":
      return "info";
    case "assessing":
      return "warning";
    case "identified":
      return "neutral";
  }
}

function treatmentStatusTone(status: TreatmentStatus): BadgeTone {
  switch (status) {
    case "completed":
      return "success";
    case "in_progress":
      return "info";
    case "planned":
      return "warning";
    case "cancelled":
      return "neutral";
  }
}

function ownerOptionsFor(
  memberships: Membership[],
  currentOwner: MembershipRef | null,
): OwnerOption[] {
  if (currentOwner && !memberships.some((membership) => membership.id === currentOwner.id)) {
    return [...memberships, currentOwner];
  }
  return memberships;
}

interface NewRiskFormProps {
  categories: RiskCategory[];
  memberships: Membership[];
  isPending: boolean;
  error: unknown;
  onSubmit: (input: RiskInput) => void;
}

function NewRiskForm({ categories, memberships, isPending, error, onSubmit }: NewRiskFormProps) {
  const fieldId = useId();
  const [riskCode, setRiskCode] = useState("");
  const [title, setTitle] = useState("");
  const [riskStatement, setRiskStatement] = useState("");
  const [cause, setCause] = useState("");
  const [event, setEvent] = useState("");
  const [consequence, setConsequence] = useState("");
  const [categoryId, setCategoryId] = useState(categories[0]?.id ?? "");
  const [ownerMembershipId, setOwnerMembershipId] = useState("");
  const [treatmentOption, setTreatmentOption] = useState<TreatmentOption | "">("");
  const [inherentLikelihood, setInherentLikelihood] = useState(3);
  const [inherentImpact, setInherentImpact] = useState(3);
  const [reviewDate, setReviewDate] = useState("");

  const handleSubmit = (formEvent: FormEvent<HTMLFormElement>) => {
    formEvent.preventDefault();
    if (!riskCode.trim() || !title.trim() || !riskStatement.trim() || !categoryId) {
      return;
    }
    onSubmit({
      risk_code: riskCode.trim().toUpperCase(),
      title: title.trim(),
      risk_statement: riskStatement.trim(),
      cause: cause.trim() || null,
      event: event.trim() || null,
      consequence: consequence.trim() || null,
      category_id: categoryId,
      owner_membership_id: ownerMembershipId || null,
      treatment_option: treatmentOption || null,
      status: "identified",
      inherent_likelihood: inherentLikelihood,
      inherent_impact: inherentImpact,
      residual_likelihood: null,
      residual_impact: null,
      review_date: reviewDate || null,
    });
  };

  return (
    <form className="form-grid" aria-label="Create risk" onSubmit={handleSubmit}>
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-code`}>Risk code</label>
          <input
            id={`${fieldId}-code`}
            className="input"
            value={riskCode}
            maxLength={40}
            placeholder="ACME-RSK-003"
            required
            onChange={(formEvent) => setRiskCode(formEvent.target.value)}
          />
          <p className="field-hint">Stored in upper case and unique in the organization.</p>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-title`}>Title</label>
          <input
            id={`${fieldId}-title`}
            className="input"
            value={title}
            maxLength={300}
            required
            onChange={(formEvent) => setTitle(formEvent.target.value)}
          />
        </div>
      </div>

      <div className="field">
        <label htmlFor={`${fieldId}-statement`}>Risk statement</label>
        <textarea
          id={`${fieldId}-statement`}
          className="input textarea"
          value={riskStatement}
          maxLength={4000}
          required
          onChange={(formEvent) => setRiskStatement(formEvent.target.value)}
        />
      </div>

      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-cause`}>Cause</label>
          <input
            id={`${fieldId}-cause`}
            className="input"
            value={cause}
            maxLength={2000}
            onChange={(formEvent) => setCause(formEvent.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-event`}>Event</label>
          <input
            id={`${fieldId}-event`}
            className="input"
            value={event}
            maxLength={2000}
            onChange={(formEvent) => setEvent(formEvent.target.value)}
          />
        </div>
      </div>

      <div className="field">
        <label htmlFor={`${fieldId}-consequence`}>Consequence</label>
        <textarea
          id={`${fieldId}-consequence`}
          className="input textarea"
          value={consequence}
          maxLength={2000}
          onChange={(formEvent) => setConsequence(formEvent.target.value)}
        />
      </div>

      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-category`}>Category</label>
          <select
            id={`${fieldId}-category`}
            className="select"
            value={categoryId}
            required
            onChange={(formEvent) => setCategoryId(formEvent.target.value)}
          >
            {categories.map((category) => (
              <option key={category.id} value={category.id}>
                {category.name}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-owner`}>Owner</label>
          <select
            id={`${fieldId}-owner`}
            className="select"
            value={ownerMembershipId}
            onChange={(formEvent) => setOwnerMembershipId(formEvent.target.value)}
          >
            <option value="">Unassigned</option>
            {memberships.map((owner) => (
              <option key={owner.id} value={owner.id}>
                {owner.display_name} ({owner.email})
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-option`}>Treatment option</label>
          <select
            id={`${fieldId}-option`}
            className="select"
            value={treatmentOption}
            onChange={(formEvent) =>
              setTreatmentOption(formEvent.target.value as TreatmentOption | "")
            }
          >
            <option value="">Not selected</option>
            {treatmentOptions.map((option) => (
              <option key={option} value={option}>
                {treatmentOptionLabels[option]}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-review`}>Review date</label>
          <input
            id={`${fieldId}-review`}
            className="input"
            type="date"
            value={reviewDate}
            onChange={(formEvent) => setReviewDate(formEvent.target.value)}
          />
        </div>
      </div>

      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-likelihood`}>Inherent likelihood</label>
          <select
            id={`${fieldId}-likelihood`}
            className="select"
            value={inherentLikelihood}
            onChange={(formEvent) => setInherentLikelihood(Number(formEvent.target.value))}
          >
            {Object.entries(likelihoodLabels).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-impact`}>Inherent impact</label>
          <select
            id={`${fieldId}-impact`}
            className="select"
            value={inherentImpact}
            onChange={(formEvent) => setInherentImpact(Number(formEvent.target.value))}
          >
            {Object.entries(impactLabels).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </div>
      </div>
      <p className="field-hint">
        Inherent score = likelihood × impact. The server computes and stores the score with model
        version likelihood-impact-v1.
      </p>

      {error ? <ApiErrorAlert title="Risk could not be created" error={error} /> : null}

      <div className="form-actions">
        <Button
          type="submit"
          size="sm"
          disabled={
            isPending || !riskCode.trim() || !title.trim() || !riskStatement.trim() || !categoryId
          }
        >
          {isPending ? "Creating..." : "Create risk"}
        </Button>
      </div>
    </form>
  );
}

interface RiskEditFormProps {
  detail: RiskDetail;
  categories: RiskCategory[];
  memberships: Membership[];
  isPending: boolean;
  error: unknown;
  onSubmit: (input: RiskUpdateInput) => void;
}

function RiskEditForm({
  detail,
  categories,
  memberships,
  isPending,
  error,
  onSubmit,
}: RiskEditFormProps) {
  const fieldId = useId();
  const [title, setTitle] = useState(detail.title);
  const [riskStatement, setRiskStatement] = useState(detail.risk_statement);
  const [cause, setCause] = useState(detail.cause ?? "");
  const [event, setEvent] = useState(detail.event ?? "");
  const [consequence, setConsequence] = useState(detail.consequence ?? "");
  const [categoryId, setCategoryId] = useState(detail.category.id);
  const [ownerMembershipId, setOwnerMembershipId] = useState(detail.owner?.id ?? "");
  const [treatmentOption, setTreatmentOption] = useState<TreatmentOption | "">(
    detail.treatment_option ?? "",
  );
  const [status, setStatus] = useState<RiskStatus>(detail.status);
  const [inherentLikelihood, setInherentLikelihood] = useState(detail.inherent_likelihood);
  const [inherentImpact, setInherentImpact] = useState(detail.inherent_impact);
  const [residualLikelihood, setResidualLikelihood] = useState(
    detail.residual_likelihood?.toString() ?? "",
  );
  const [residualImpact, setResidualImpact] = useState(detail.residual_impact?.toString() ?? "");
  const [reviewDate, setReviewDate] = useState(detail.review_date ?? "");
  const [statusNote, setStatusNote] = useState("");
  const statusChanged = status !== detail.status;
  const residualInvalid = (residualLikelihood === "") !== (residualImpact === "");
  const categoryOptions = categories.some((category) => category.id === detail.category.id)
    ? categories
    : [...categories, detail.category];
  const ownerOptions = ownerOptionsFor(memberships, detail.owner);

  const handleSubmit = (formEvent: FormEvent<HTMLFormElement>) => {
    formEvent.preventDefault();
    if (!title.trim() || !riskStatement.trim() || !categoryId || residualInvalid) {
      return;
    }
    const payload: RiskUpdateInput = {
      title: title.trim(),
      risk_statement: riskStatement.trim(),
      cause: cause.trim() || null,
      event: event.trim() || null,
      consequence: consequence.trim() || null,
      category_id: categoryId,
      owner_membership_id: ownerMembershipId || null,
      treatment_option: treatmentOption || null,
      status,
      inherent_likelihood: inherentLikelihood,
      inherent_impact: inherentImpact,
      residual_likelihood: residualLikelihood === "" ? null : Number(residualLikelihood),
      residual_impact: residualImpact === "" ? null : Number(residualImpact),
      review_date: reviewDate || null,
    };
    if (statusChanged && statusNote.trim()) {
      payload.status_note = statusNote.trim();
    }
    onSubmit(payload);
  };

  return (
    <form
      className="form-grid"
      aria-label={`Edit risk ${detail.risk_code}`}
      onSubmit={handleSubmit}
    >
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-title`}>Title</label>
          <input
            id={`${fieldId}-title`}
            className="input"
            value={title}
            maxLength={300}
            required
            onChange={(formEvent) => setTitle(formEvent.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-category`}>Category</label>
          <select
            id={`${fieldId}-category`}
            className="select"
            value={categoryId}
            required
            onChange={(formEvent) => setCategoryId(formEvent.target.value)}
          >
            {categoryOptions.map((category) => (
              <option key={category.id} value={category.id}>
                {category.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="field">
        <label htmlFor={`${fieldId}-statement`}>Risk statement</label>
        <textarea
          id={`${fieldId}-statement`}
          className="input textarea"
          value={riskStatement}
          maxLength={4000}
          required
          onChange={(formEvent) => setRiskStatement(formEvent.target.value)}
        />
      </div>

      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-cause`}>Cause</label>
          <input
            id={`${fieldId}-cause`}
            className="input"
            value={cause}
            maxLength={2000}
            onChange={(formEvent) => setCause(formEvent.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-event`}>Event</label>
          <input
            id={`${fieldId}-event`}
            className="input"
            value={event}
            maxLength={2000}
            onChange={(formEvent) => setEvent(formEvent.target.value)}
          />
        </div>
      </div>

      <div className="field">
        <label htmlFor={`${fieldId}-consequence`}>Consequence</label>
        <textarea
          id={`${fieldId}-consequence`}
          className="input textarea"
          value={consequence}
          maxLength={2000}
          onChange={(formEvent) => setConsequence(formEvent.target.value)}
        />
      </div>

      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-owner`}>Owner</label>
          <select
            id={`${fieldId}-owner`}
            className="select"
            value={ownerMembershipId}
            onChange={(formEvent) => setOwnerMembershipId(formEvent.target.value)}
          >
            <option value="">Unassigned</option>
            {ownerOptions.map((owner) => (
              <option key={owner.id} value={owner.id}>
                {owner.display_name} ({owner.email})
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-option`}>Treatment option</label>
          <select
            id={`${fieldId}-option`}
            className="select"
            value={treatmentOption}
            onChange={(formEvent) =>
              setTreatmentOption(formEvent.target.value as TreatmentOption | "")
            }
          >
            <option value="">Not selected</option>
            {treatmentOptions.map((option) => (
              <option key={option} value={option}>
                {treatmentOptionLabels[option]}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-status`}>Status</label>
          <select
            id={`${fieldId}-status`}
            className="select"
            value={status}
            onChange={(formEvent) => {
              const value = formEvent.target.value as RiskStatus;
              setStatus(value);
              if (value === detail.status) {
                setStatusNote("");
              }
            }}
          >
            {riskStatuses.map((value) => (
              <option key={value} value={value}>
                {riskStatusLabels[value]}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-inherent-likelihood`}>Inherent likelihood</label>
          <select
            id={`${fieldId}-inherent-likelihood`}
            className="select"
            value={inherentLikelihood}
            onChange={(formEvent) => setInherentLikelihood(Number(formEvent.target.value))}
          >
            {Object.entries(likelihoodLabels).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-inherent-impact`}>Inherent impact</label>
          <select
            id={`${fieldId}-inherent-impact`}
            className="select"
            value={inherentImpact}
            onChange={(formEvent) => setInherentImpact(Number(formEvent.target.value))}
          >
            {Object.entries(impactLabels).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-residual-likelihood`}>Residual likelihood</label>
          <select
            id={`${fieldId}-residual-likelihood`}
            className="select"
            value={residualLikelihood}
            onChange={(formEvent) => setResidualLikelihood(formEvent.target.value)}
          >
            <option value="">Not assessed</option>
            {Object.entries(likelihoodLabels).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-residual-impact`}>Residual impact</label>
          <select
            id={`${fieldId}-residual-impact`}
            className="select"
            value={residualImpact}
            onChange={(formEvent) => setResidualImpact(formEvent.target.value)}
          >
            <option value="">Not assessed</option>
            {Object.entries(impactLabels).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </div>
      </div>
      <p className="field-hint">
        Set both residual values or leave both empty. Scores are recomputed by the server.
      </p>
      {residualInvalid ? (
        <p className="field-hint">Residual likelihood and impact must be set together.</p>
      ) : null}

      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-review`}>Review date</label>
          <input
            id={`${fieldId}-review`}
            className="input"
            type="date"
            value={reviewDate}
            onChange={(formEvent) => setReviewDate(formEvent.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-note`}>Status note</label>
          <input
            id={`${fieldId}-note`}
            className="input"
            value={statusNote}
            maxLength={500}
            disabled={!statusChanged}
            placeholder={
              statusChanged ? "Optional note for the status history" : "Change status to add a note"
            }
            onChange={(formEvent) => setStatusNote(formEvent.target.value)}
          />
        </div>
      </div>

      {error ? <ApiErrorAlert title="Risk could not be updated" error={error} /> : null}

      <div className="form-actions">
        <Button
          type="submit"
          size="sm"
          disabled={
            isPending || !title.trim() || !riskStatement.trim() || !categoryId || residualInvalid
          }
        >
          {isPending ? "Saving..." : "Save risk"}
        </Button>
      </div>
    </form>
  );
}

interface RiskControlFormProps {
  riskCode: string;
  controls: Control[];
  isPending: boolean;
  error: unknown;
  onSubmit: (controlId: string, input: RiskControlLinkInput) => void;
}

function RiskControlForm({ riskCode, controls, isPending, error, onSubmit }: RiskControlFormProps) {
  const fieldId = useId();
  const [controlId, setControlId] = useState("");
  const [relationshipType, setRelationshipType] = useState<RiskControlRelationship>("mitigating");

  const handleSubmit = (formEvent: FormEvent<HTMLFormElement>) => {
    formEvent.preventDefault();
    if (!controlId) {
      return;
    }
    onSubmit(controlId, { relationship_type: relationshipType });
  };

  return (
    <form className="form-grid" aria-label={`Link control to ${riskCode}`} onSubmit={handleSubmit}>
      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-control`}>Control</label>
          <select
            id={`${fieldId}-control`}
            className="select"
            value={controlId}
            disabled={controls.length === 0}
            required
            onChange={(formEvent) => setControlId(formEvent.target.value)}
          >
            <option value="">Select a control</option>
            {controls.map((control) => (
              <option key={control.id} value={control.id}>
                {control.control_code} — {control.title}
              </option>
            ))}
          </select>
          {controls.length === 0 ? (
            <p className="field-hint">
              No controls are available. Linking needs the control.read permission.
            </p>
          ) : null}
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-relationship`}>Relationship</label>
          <select
            id={`${fieldId}-relationship`}
            className="select"
            value={relationshipType}
            onChange={(formEvent) =>
              setRelationshipType(formEvent.target.value as RiskControlRelationship)
            }
          >
            {riskControlRelationships.map((relationship) => (
              <option key={relationship} value={relationship}>
                {relationshipLabels[relationship]}
              </option>
            ))}
          </select>
        </div>
      </div>

      {error ? <ApiErrorAlert title="Control link could not be saved" error={error} /> : null}

      <div className="form-actions">
        <Button type="submit" size="sm" disabled={isPending || !controlId}>
          {isPending ? "Linking..." : "Link control"}
        </Button>
      </div>
    </form>
  );
}

interface TreatmentFormProps {
  riskCode: string;
  treatment: RiskTreatment | null;
  memberships: Membership[];
  isPending: boolean;
  error: unknown;
  onSubmit: (input: RiskTreatmentInput) => void;
  onCancel: () => void;
}

function TreatmentForm({
  riskCode,
  treatment,
  memberships,
  isPending,
  error,
  onSubmit,
  onCancel,
}: TreatmentFormProps) {
  const fieldId = useId();
  const [description, setDescription] = useState(treatment?.treatment_description ?? "");
  const [ownerMembershipId, setOwnerMembershipId] = useState(treatment?.owner.id ?? "");
  const [targetDate, setTargetDate] = useState(treatment?.target_date ?? "");
  const [status, setStatus] = useState<TreatmentStatus>(treatment?.status ?? "planned");
  const ownerOptions = ownerOptionsFor(memberships, treatment?.owner ?? null);

  const handleSubmit = (formEvent: FormEvent<HTMLFormElement>) => {
    formEvent.preventDefault();
    if (!description.trim() || !ownerMembershipId || !targetDate) {
      return;
    }
    onSubmit({
      treatment_description: description.trim(),
      owner_membership_id: ownerMembershipId,
      target_date: targetDate,
      status,
    });
  };

  return (
    <form
      className="form-grid"
      aria-label={`${treatment ? "Edit" : "Add"} treatment plan for ${riskCode}`}
      onSubmit={handleSubmit}
    >
      <div className="field">
        <label htmlFor={`${fieldId}-description`}>Treatment action</label>
        <textarea
          id={`${fieldId}-description`}
          className="input textarea"
          value={description}
          maxLength={2000}
          required
          onChange={(formEvent) => setDescription(formEvent.target.value)}
        />
      </div>

      <div className="form-row">
        <div className="field">
          <label htmlFor={`${fieldId}-owner`}>Treatment owner</label>
          <select
            id={`${fieldId}-owner`}
            className="select"
            value={ownerMembershipId}
            required
            onChange={(formEvent) => setOwnerMembershipId(formEvent.target.value)}
          >
            <option value="">Select an owner</option>
            {ownerOptions.map((owner) => (
              <option key={owner.id} value={owner.id}>
                {owner.display_name} ({owner.email})
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-target`}>Target date</label>
          <input
            id={`${fieldId}-target`}
            className="input"
            type="date"
            value={targetDate}
            required
            onChange={(formEvent) => setTargetDate(formEvent.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-status`}>Status</label>
          <select
            id={`${fieldId}-status`}
            className="select"
            value={status}
            onChange={(formEvent) => setStatus(formEvent.target.value as TreatmentStatus)}
          >
            {treatmentStatuses.map((value) => (
              <option key={value} value={value}>
                {treatmentStatusLabels[value]}
              </option>
            ))}
          </select>
          <p className="field-hint">Status transitions are checked by the server.</p>
        </div>
      </div>

      {error ? <ApiErrorAlert title="Treatment plan could not be saved" error={error} /> : null}

      <div className="form-actions">
        <Button
          type="submit"
          size="sm"
          disabled={isPending || !description.trim() || !ownerMembershipId || !targetDate}
        >
          {isPending ? "Saving..." : treatment ? "Save treatment" : "Add treatment"}
        </Button>
        {treatment ? (
          <Button type="button" size="sm" variant="secondary" onClick={onCancel}>
            Cancel edit
          </Button>
        ) : null}
      </div>
    </form>
  );
}

export function RisksPage() {
  const queryClient = useQueryClient();
  const [identity, setIdentityState] = useState(() => getDevIdentity() ?? "");
  const [selectedOrganizationId, setSelectedOrganizationId] = useState("");
  const [selectedRiskId, setSelectedRiskId] = useState<string | null>(null);
  const [editingTreatmentId, setEditingTreatmentId] = useState<string | null>(null);
  const [createFormKey, setCreateFormKey] = useState(0);
  const [linkFormKey, setLinkFormKey] = useState(0);
  const [treatmentFormKey, setTreatmentFormKey] = useState(0);

  const sessionQuery = useAuthSession();
  const organizationsQuery = useQuery({
    queryKey: ["risks", "organizations", identity],
    queryFn: fetchOrganizations,
    retry: false,
  });

  const organizations = organizationsQuery.data ?? [];
  const currentOrganization =
    organizations.find((organization) => organization.id === selectedOrganizationId) ??
    organizations[0] ??
    null;
  const organizationId = currentOrganization?.id ?? "";
  const session = sessionQuery.data;
  const csrfToken = session?.csrf_token ?? null;
  const unauthenticated = sessionQuery.unauthenticated;

  const workspaceQuery = useQuery({
    queryKey: ["risks", "workspace", organizationId],
    queryFn: async () => {
      const [categories, risks] = await Promise.all([
        fetchRiskCategories(organizationId),
        fetchRisks(organizationId),
      ]);
      let controls: Control[] = [];
      try {
        controls = await fetchControls(organizationId);
      } catch {
        // Control options only fill the link form; risk.read does not require control.read.
      }
      let memberships: Membership[] = [];
      try {
        memberships = await fetchMemberships(organizationId);
      } catch {
        // Membership data only fills owner selectors; risk.read does not require user.read.
      }
      return { categories, risks, controls, memberships };
    },
    enabled: Boolean(organizationId),
    retry: false,
  });

  const detailQuery = useQuery({
    queryKey: ["risks", "detail", organizationId, selectedRiskId],
    queryFn: () => fetchRisk(organizationId, selectedRiskId ?? ""),
    enabled: Boolean(organizationId && selectedRiskId),
    retry: false,
  });

  const invalidateRisks = () => {
    void queryClient.invalidateQueries({
      queryKey: ["risks", "workspace", organizationId],
    });
    void queryClient.invalidateQueries({
      queryKey: ["risks", "detail", organizationId],
    });
    void queryClient.invalidateQueries({
      queryKey: ["admin", "audit", organizationId],
    });
  };

  const createRiskMutation = useMutation({
    mutationFn: (payload: RiskInput) => createRisk(organizationId, payload, csrfToken),
    onSuccess: (created) => {
      setCreateFormKey((key) => key + 1);
      setSelectedRiskId(created.id);
      setEditingTreatmentId(null);
      invalidateRisks();
    },
  });

  const updateRiskMutation = useMutation({
    mutationFn: (variables: { riskId: string; payload: RiskUpdateInput }) =>
      updateRisk(organizationId, variables.riskId, variables.payload, csrfToken),
    onSuccess: () => {
      invalidateRisks();
    },
  });

  const linkMutation = useMutation({
    mutationFn: (variables: { riskId: string; controlId: string; payload: RiskControlLinkInput }) =>
      upsertRiskControl(
        organizationId,
        variables.riskId,
        variables.controlId,
        variables.payload,
        csrfToken,
      ),
    onSuccess: () => {
      setLinkFormKey((key) => key + 1);
      invalidateRisks();
    },
  });

  const unlinkMutation = useMutation({
    mutationFn: (variables: { riskId: string; controlId: string }) =>
      removeRiskControl(organizationId, variables.riskId, variables.controlId, csrfToken),
    onSuccess: () => {
      invalidateRisks();
    },
  });

  const createTreatmentMutation = useMutation({
    mutationFn: (variables: { riskId: string; payload: RiskTreatmentInput }) =>
      createRiskTreatment(organizationId, variables.riskId, variables.payload, csrfToken),
    onSuccess: () => {
      setTreatmentFormKey((key) => key + 1);
      setEditingTreatmentId(null);
      invalidateRisks();
    },
  });

  const updateTreatmentMutation = useMutation({
    mutationFn: (variables: { riskId: string; treatmentId: string; payload: RiskTreatmentInput }) =>
      updateRiskTreatment(
        organizationId,
        variables.riskId,
        variables.treatmentId,
        variables.payload,
        csrfToken,
      ),
    onSuccess: () => {
      setTreatmentFormKey((key) => key + 1);
      setEditingTreatmentId(null);
      invalidateRisks();
    },
  });

  const resetActionMutations = () => {
    createRiskMutation.reset();
    updateRiskMutation.reset();
    linkMutation.reset();
    unlinkMutation.reset();
    createTreatmentMutation.reset();
    updateTreatmentMutation.reset();
  };

  const selectRisk = (riskId: string) => {
    setSelectedRiskId(riskId);
    setEditingTreatmentId(null);
    updateRiskMutation.reset();
    linkMutation.reset();
    unlinkMutation.reset();
    createTreatmentMutation.reset();
    updateTreatmentMutation.reset();
  };

  const handleIdentityChange = (value: string) => {
    setIdentityState(value);
    setDevIdentity(value || null);
    setSelectedOrganizationId("");
    setSelectedRiskId(null);
    setEditingTreatmentId(null);
    resetActionMutations();
    void queryClient.invalidateQueries({ queryKey: ["risks"] });
  };

  const handleOrganizationChange = (value: string) => {
    setSelectedOrganizationId(value);
    setSelectedRiskId(null);
    setEditingTreatmentId(null);
    resetActionMutations();
  };

  const categories = workspaceQuery.data?.categories ?? [];
  const risks = workspaceQuery.data?.risks ?? [];
  const controls = workspaceQuery.data?.controls ?? [];
  const memberships = workspaceQuery.data?.memberships ?? [];
  const detail = detailQuery.data;
  const editingTreatment =
    detail?.treatments.find((treatment) => treatment.id === editingTreatmentId) ?? null;

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Phase 3 · Risk Management</p>
          <h1>Risk register</h1>
          <p className="page-lede">
            Record risks, score inherent and residual exposure, link controls, and plan and track
            treatment actions.
          </p>
        </div>
        <span className="meta-chip">Synthetic data only</span>
      </header>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="risks-organization">Organization</label>
            <select
              id="risks-organization"
              className="select"
              value={currentOrganization?.id ?? ""}
              disabled={organizations.length === 0}
              onChange={(event) => handleOrganizationChange(event.target.value)}
            >
              {organizations.length === 0 ? (
                <option value="">No organization available</option>
              ) : null}
              {organizations.map((organization) => (
                <option key={organization.id} value={organization.id}>
                  {organization.name} ({organization.slug})
                </option>
              ))}
            </select>
          </div>

          {session ? (
            <div className="admin-session">
              <p className="card-kicker">Session</p>
              <p className="admin-session-user">
                Signed in as <strong>{session.user.display_name}</strong>
              </p>
              <p className="field-hint">
                {session.user.email}. Unsafe actions send the session CSRF token.
              </p>
            </div>
          ) : sessionQuery.isPending ? (
            <div className="admin-session">
              <p className="card-kicker">Session</p>
              <p className="field-hint" role="status">
                Checking sign-in state...
              </p>
            </div>
          ) : (
            <div className="field">
              <label htmlFor="risks-dev-identity">Development identity</label>
              <select
                id="risks-dev-identity"
                className="select"
                value={identity}
                onChange={(event) => handleIdentityChange(event.target.value)}
              >
                <option value="">Not set</option>
                {devIdentityOptions.map((subject) => (
                  <option key={subject} value={subject}>
                    {subject}
                  </option>
                ))}
              </select>
              <p className="field-hint">
                Local and test only. Chooses a seeded subject for AUTH_MODE=dev. Ignored in OIDC
                mode.
              </p>
              {unauthenticated ? (
                <p className="field-hint">
                  No OIDC session is active.{" "}
                  <Link className="text-link" to="/login">
                    Sign in through OIDC
                  </Link>
                  , or choose a local development identity when the API runs in dev mode.
                </p>
              ) : null}
            </div>
          )}
        </div>
      </Card>

      {organizationsQuery.isPending ? (
        <div className="admin-section">
          <p className="loading-note" role="status">
            Loading organizations...
          </p>
        </div>
      ) : null}

      {organizationsQuery.isError ? (
        <div className="admin-section">
          <ApiErrorAlert
            title="Organization access failed"
            error={organizationsQuery.error}
            hint="Sign in through OIDC, or choose a local development identity when the API runs in dev mode."
          />
        </div>
      ) : null}

      {organizationsQuery.isSuccess && organizations.length === 0 ? (
        <div className="admin-section">
          <Alert tone="info" title="No active organizations">
            Your account has no active organization memberships. Ask an organization administrator
            for access.
          </Alert>
        </div>
      ) : null}

      {currentOrganization ? (
        <>
          {workspaceQuery.isPending ? (
            <div className="admin-section">
              <p className="loading-note" role="status">
                Loading risk register...
              </p>
            </div>
          ) : null}

          {workspaceQuery.isError ? (
            <div className="admin-section">
              <ApiErrorAlert
                title="Risk workspace could not be loaded"
                error={workspaceQuery.error}
                hint="This screen needs the risk.read permission."
              />
            </div>
          ) : null}

          {workspaceQuery.isSuccess ? (
            <>
              <section className="admin-section" aria-labelledby="risk-register-heading">
                <div className="admin-section-header">
                  <div>
                    <h2 id="risk-register-heading">Risk register</h2>
                    <p>
                      Risk codes are unique in the organization. Inherent likelihood and impact are
                      scored from 1 to 5 and calculated by the server.
                    </p>
                  </div>
                </div>

                <Card aria-labelledby="create-risk-heading">
                  <div className="card-header">
                    <div>
                      <p className="card-kicker">New risk</p>
                      <h3 id="create-risk-heading" className="card-title">
                        Create a risk
                      </h3>
                    </div>
                  </div>
                  <div className="card-body">
                    {categories.length === 0 ? (
                      <Alert tone="info" title="No risk categories">
                        No risk categories are available for this organization.
                      </Alert>
                    ) : (
                      <NewRiskForm
                        key={createFormKey}
                        categories={categories}
                        memberships={memberships}
                        isPending={createRiskMutation.isPending}
                        error={createRiskMutation.error}
                        onSubmit={(input) => createRiskMutation.mutate(input)}
                      />
                    )}
                  </div>
                </Card>

                <RegisterImportPanel
                  organizationId={organizationId}
                  csrfToken={csrfToken}
                  kind="risks"
                  title="Risks"
                  invalidateKey="risks"
                />

                <Card aria-labelledby="risk-list-heading">
                  <div className="card-header">
                    <div>
                      <p className="card-kicker">Register</p>
                      <h3 id="risk-list-heading" className="card-title">
                        Organization risks
                      </h3>
                    </div>
                  </div>
                  <div className="card-body">
                    {risks.length === 0 ? (
                      <p className="empty-note">No risks have been recorded yet.</p>
                    ) : (
                      <div
                        className="table-wrap"
                        role="region"
                        aria-label="Risk register table"
                        tabIndex={0}
                      >
                        <table className="data-table">
                          <caption className="sr-only">Organization risks</caption>
                          <thead>
                            <tr>
                              <th scope="col">Risk</th>
                              <th scope="col">Category</th>
                              <th scope="col">Owner</th>
                              <th scope="col">Status</th>
                              <th scope="col">Inherent</th>
                              <th scope="col">Residual</th>
                              <th scope="col">Links</th>
                              <th scope="col">Actions</th>
                            </tr>
                          </thead>
                          <tbody>
                            {risks.map((risk) => (
                              <tr key={risk.id}>
                                <td>
                                  <span className="cell-primary">{risk.risk_code}</span>
                                  <span className="cell-subtle">{risk.title}</span>
                                </td>
                                <td>{risk.category.name}</td>
                                <td>{risk.owner?.display_name ?? "Unassigned"}</td>
                                <td>
                                  <StatusBadge tone={riskStatusTone(risk.status)}>
                                    {riskStatusLabels[risk.status]}
                                  </StatusBadge>
                                </td>
                                <td>
                                  <StatusBadge tone={scoreTone(risk.inherent_score)}>
                                    {risk.inherent_score} · {scoreBand(risk.inherent_score)}
                                  </StatusBadge>
                                  <span className="cell-subtle">
                                    L{risk.inherent_likelihood} × I{risk.inherent_impact}
                                  </span>
                                </td>
                                <td>
                                  {risk.residual_score === null ||
                                  risk.residual_likelihood === null ||
                                  risk.residual_impact === null ? (
                                    <span className="cell-subtle">Not assessed</span>
                                  ) : (
                                    <>
                                      <StatusBadge tone={scoreTone(risk.residual_score)}>
                                        {risk.residual_score} · {scoreBand(risk.residual_score)}
                                      </StatusBadge>
                                      <span className="cell-subtle">
                                        L{risk.residual_likelihood} × I{risk.residual_impact}
                                      </span>
                                    </>
                                  )}
                                </td>
                                <td>
                                  {risk.control_count} controls
                                  <span className="cell-subtle">
                                    {risk.treatment_count} treatments
                                  </span>
                                </td>
                                <td>
                                  <Button
                                    type="button"
                                    size="sm"
                                    variant="secondary"
                                    aria-label={`Open risk ${risk.risk_code}`}
                                    onClick={() => selectRisk(risk.id)}
                                  >
                                    Open
                                  </Button>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                </Card>
              </section>

              {selectedRiskId ? (
                <section className="admin-section" aria-labelledby="risk-detail-heading">
                  <div className="admin-section-header">
                    <div>
                      <p className="card-kicker">Selected risk</p>
                      <h2 id="risk-detail-heading">
                        {detail ? `${detail.risk_code} — ${detail.title}` : "Risk detail"}
                      </h2>
                      <p>
                        Update the assessment, follow status history, link controls and manage
                        treatment plans.
                      </p>
                    </div>
                  </div>

                  {detailQuery.isPending ? (
                    <p className="loading-note" role="status">
                      Loading risk detail...
                    </p>
                  ) : null}

                  {detailQuery.isError ? (
                    <ApiErrorAlert
                      title="Risk detail could not be loaded"
                      error={detailQuery.error}
                    />
                  ) : null}

                  {detail ? (
                    <>
                      <Card>
                        <div className="card-header">
                          <div>
                            <p className="card-kicker">Assessment</p>
                            <h3 className="card-title">{detail.risk_code}</h3>
                            <p className="card-description">{detail.risk_statement}</p>
                          </div>
                        </div>
                        <div className="card-body">
                          <dl className="status-list">
                            <div>
                              <dt>Category</dt>
                              <dd>{detail.category.name}</dd>
                            </div>
                            <div>
                              <dt>Owner</dt>
                              <dd>{detail.owner?.display_name ?? "Unassigned"}</dd>
                            </div>
                            <div>
                              <dt>Status</dt>
                              <dd>
                                <StatusBadge tone={riskStatusTone(detail.status)}>
                                  {riskStatusLabels[detail.status]}
                                </StatusBadge>
                              </dd>
                            </div>
                            <div>
                              <dt>Treatment option</dt>
                              <dd>
                                {detail.treatment_option
                                  ? treatmentOptionLabels[detail.treatment_option]
                                  : "Not selected"}
                              </dd>
                            </div>
                            <div>
                              <dt>Inherent score</dt>
                              <dd>
                                <StatusBadge tone={scoreTone(detail.inherent_score)}>
                                  {detail.inherent_score} · {scoreBand(detail.inherent_score)}
                                </StatusBadge>{" "}
                                <span className="cell-subtle">
                                  L{detail.inherent_likelihood} × I{detail.inherent_impact}
                                </span>
                              </dd>
                            </div>
                            <div>
                              <dt>Residual score</dt>
                              <dd>
                                {detail.residual_score === null ||
                                detail.residual_likelihood === null ||
                                detail.residual_impact === null ? (
                                  "Not assessed"
                                ) : (
                                  <>
                                    <StatusBadge tone={scoreTone(detail.residual_score)}>
                                      {detail.residual_score} · {scoreBand(detail.residual_score)}
                                    </StatusBadge>{" "}
                                    <span className="cell-subtle">
                                      L{detail.residual_likelihood} × I{detail.residual_impact}
                                    </span>
                                  </>
                                )}
                              </dd>
                            </div>
                            <div>
                              <dt>Review date</dt>
                              <dd>{detail.review_date ?? "Not set"}</dd>
                            </div>
                            <div>
                              <dt>Scoring model</dt>
                              <dd>{detail.scoring_model_version}</dd>
                            </div>
                          </dl>
                          <h3>Edit risk</h3>
                          <RiskEditForm
                            key={`${detail.id}-${detail.updated_at}`}
                            detail={detail}
                            categories={categories}
                            memberships={memberships}
                            isPending={updateRiskMutation.isPending}
                            error={updateRiskMutation.error}
                            onSubmit={(payload) =>
                              updateRiskMutation.mutate({ riskId: detail.id, payload })
                            }
                          />
                        </div>
                      </Card>

                      <Card>
                        <div className="card-header">
                          <div>
                            <p className="card-kicker">History</p>
                            <h3 className="card-title">Status history</h3>
                          </div>
                        </div>
                        <div className="card-body">
                          {detail.status_history.length === 0 ? (
                            <p className="empty-note">No status changes have been recorded.</p>
                          ) : (
                            <div
                              className="table-wrap"
                              role="region"
                              aria-label="Risk status history table"
                              tabIndex={0}
                            >
                              <table className="data-table">
                                <caption className="sr-only">Risk status history</caption>
                                <thead>
                                  <tr>
                                    <th scope="col">Changed at</th>
                                    <th scope="col">From</th>
                                    <th scope="col">To</th>
                                    <th scope="col">Changed by</th>
                                    <th scope="col">Source</th>
                                    <th scope="col">Note</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {detail.status_history.map((history) => (
                                    <tr key={history.id}>
                                      <td>{formatTimestamp(history.changed_at)}</td>
                                      <td>
                                        {history.from_status
                                          ? riskStatusLabels[history.from_status]
                                          : "—"}
                                      </td>
                                      <td>{riskStatusLabels[history.to_status]}</td>
                                      <td>{history.changed_by.display_name}</td>
                                      <td>{history.source}</td>
                                      <td>{history.note ?? "—"}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          )}
                        </div>
                      </Card>

                      <Card>
                        <div className="card-header">
                          <div>
                            <p className="card-kicker">Controls</p>
                            <h3 className="card-title">Linked controls</h3>
                            <p className="card-description">
                              Link an existing control and choose how it relates to this risk.
                            </p>
                          </div>
                        </div>
                        <div className="card-body">
                          {detail.controls.length === 0 ? (
                            <p className="empty-note">No controls are linked to this risk.</p>
                          ) : (
                            <div
                              className="table-wrap"
                              role="region"
                              aria-label="Risk control links table"
                              tabIndex={0}
                            >
                              <table className="data-table">
                                <caption className="sr-only">Linked controls</caption>
                                <thead>
                                  <tr>
                                    <th scope="col">Control</th>
                                    <th scope="col">Domain</th>
                                    <th scope="col">Implementation</th>
                                    <th scope="col">Relationship</th>
                                    <th scope="col">Actions</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {detail.controls.map((link) => (
                                    <tr key={link.id}>
                                      <td>
                                        <span className="cell-primary">
                                          {link.control.control_code}
                                        </span>
                                        <span className="cell-subtle">{link.control.title}</span>
                                      </td>
                                      <td>{link.control.control_domain ?? "Not set"}</td>
                                      <td>
                                        {controlStatusLabels[link.control.implementation_status] ??
                                          link.control.implementation_status}
                                      </td>
                                      <td>{relationshipLabels[link.relationship_type]}</td>
                                      <td>
                                        <Button
                                          type="button"
                                          size="sm"
                                          variant="secondary"
                                          aria-label={`Remove link for ${link.control.control_code}`}
                                          disabled={unlinkMutation.isPending}
                                          onClick={() =>
                                            unlinkMutation.mutate({
                                              riskId: detail.id,
                                              controlId: link.control.id,
                                            })
                                          }
                                        >
                                          Remove
                                        </Button>
                                      </td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          )}
                          {unlinkMutation.error ? (
                            <ApiErrorAlert
                              title="Control link could not be removed"
                              error={unlinkMutation.error}
                            />
                          ) : null}
                          <h3>Link another control</h3>
                          <RiskControlForm
                            key={linkFormKey}
                            riskCode={detail.risk_code}
                            controls={controls}
                            isPending={linkMutation.isPending}
                            error={linkMutation.error}
                            onSubmit={(controlId, payload) =>
                              linkMutation.mutate({ riskId: detail.id, controlId, payload })
                            }
                          />
                        </div>
                      </Card>

                      <Card>
                        <div className="card-header">
                          <div>
                            <p className="card-kicker">Treatment</p>
                            <h3 className="card-title">Treatment plans</h3>
                            <p className="card-description">
                              Track planned actions, owners, target dates and progress.
                            </p>
                          </div>
                        </div>
                        <div className="card-body">
                          {detail.treatments.length === 0 ? (
                            <p className="empty-note">No treatment plans have been created.</p>
                          ) : (
                            <div
                              className="table-wrap"
                              role="region"
                              aria-label="Risk treatment plans table"
                              tabIndex={0}
                            >
                              <table className="data-table">
                                <caption className="sr-only">Treatment plans</caption>
                                <thead>
                                  <tr>
                                    <th scope="col">Action</th>
                                    <th scope="col">Owner</th>
                                    <th scope="col">Target date</th>
                                    <th scope="col">Status</th>
                                    <th scope="col">Actions</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {detail.treatments.map((treatment) => (
                                    <tr key={treatment.id}>
                                      <td>{treatment.treatment_description}</td>
                                      <td>{treatment.owner.display_name}</td>
                                      <td>{treatment.target_date}</td>
                                      <td>
                                        <StatusBadge tone={treatmentStatusTone(treatment.status)}>
                                          {treatmentStatusLabels[treatment.status]}
                                        </StatusBadge>
                                      </td>
                                      <td>
                                        <Button
                                          type="button"
                                          size="sm"
                                          variant="secondary"
                                          aria-label={`Edit treatment ${treatment.id}`}
                                          onClick={() => {
                                            setEditingTreatmentId(treatment.id);
                                            createTreatmentMutation.reset();
                                            updateTreatmentMutation.reset();
                                          }}
                                        >
                                          Edit
                                        </Button>
                                      </td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          )}
                          <h3>{editingTreatment ? "Edit treatment plan" : "Add treatment plan"}</h3>
                          <TreatmentForm
                            key={`${editingTreatmentId ?? "new"}-${treatmentFormKey}`}
                            riskCode={detail.risk_code}
                            treatment={editingTreatment}
                            memberships={memberships}
                            isPending={
                              createTreatmentMutation.isPending || updateTreatmentMutation.isPending
                            }
                            error={updateTreatmentMutation.error ?? createTreatmentMutation.error}
                            onSubmit={(payload) => {
                              if (editingTreatment) {
                                updateTreatmentMutation.mutate({
                                  riskId: detail.id,
                                  treatmentId: editingTreatment.id,
                                  payload,
                                });
                              } else {
                                createTreatmentMutation.mutate({ riskId: detail.id, payload });
                              }
                            }}
                            onCancel={() => {
                              setEditingTreatmentId(null);
                              updateTreatmentMutation.reset();
                            }}
                          />
                        </div>
                      </Card>
                    </>
                  ) : null}
                </section>
              ) : null}
            </>
          ) : null}
        </>
      ) : null}
    </>
  );
}
