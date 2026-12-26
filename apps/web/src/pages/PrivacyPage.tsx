import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";

import { fetchMemberships } from "../api/administration";
import {
  breachStatuses,
  consentLawfulBases,
  consentStatuses,
  controllerRoles,
  createDataSubjectRequest,
  createDpia,
  createPrivacyBreach,
  createPrivacyConsent,
  createPrivacyTransfer,
  createProcessingActivity,
  dpiaScreenings,
  dpiaStatuses,
  dsrStatuses,
  dsrTypes,
  fetchDataSubjectRequests,
  fetchDpias,
  fetchPrivacyBreaches,
  fetchPrivacyConsents,
  fetchPrivacyTransfers,
  fetchProcessingActivities,
  lawfulBases,
  privacyRiskRatings,
  processingActivityStatuses,
  transferMechanisms,
  transferStatuses,
  updateDataSubjectRequest,
  updateDpia,
  updatePrivacyBreach,
  updatePrivacyConsent,
  updatePrivacyTransfer,
  updateProcessingActivity,
  type BreachStatus,
  type ConsentLawfulBasis,
  type ConsentStatus,
  type ControllerRole,
  type DataSubjectRequest,
  type Dpia,
  type DpiaCreateInput,
  type DpiaScreening,
  type DpiaStatus,
  type DpiaUpdateInput,
  type DsrCreateInput,
  type DsrStatus,
  type DsrType,
  type DsrUpdateInput,
  type LawfulBasis,
  type PrivacyBreach,
  type PrivacyBreachCreateInput,
  type PrivacyBreachUpdateInput,
  type PrivacyConsent,
  type PrivacyConsentCreateInput,
  type PrivacyTransfer,
  type PrivacyTransferCreateInput,
  type PrivacyRiskRating,
  type ProcessingActivity,
  type ProcessingActivityCreateInput,
  type ProcessingActivityStatus,
  type TransferMechanism,
  type TransferStatus,
} from "../api/privacy";
import { fetchVendors } from "../api/vendors";
import { useWorkspaceAccess } from "../app/useWorkspaceAccess";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { StatusBadge } from "../components/StatusBadge";

type BadgeTone = "neutral" | "info" | "success" | "warning";

interface ActivityFormState {
  activity_code: string;
  name: string;
  purpose: string;
  lawful_basis: LawfulBasis;
  controller_role: ControllerRole;
  special_category_data: boolean;
  data_subject_categories: string;
  personal_data_categories: string;
  systems: string;
  retention_period: string;
  transfer_mechanism: string;
  vendor_id: string;
  owner_membership_id: string;
  status: ProcessingActivityStatus;
  last_reviewed_at: string;
  next_review_at: string;
}

interface DpiaFormState {
  processing_activity_id: string;
  title: string;
  status: DpiaStatus;
  screening_outcome: DpiaScreening;
  risk_rating: PrivacyRiskRating;
  necessity_assessment: string;
  risk_description: string;
  mitigation_measures: string;
  residual_risk_rating: PrivacyRiskRating | "";
  dpo_opinion: string;
  next_review_at: string;
}

interface DsrFormState {
  request_code: string;
  request_type: DsrType;
  requester_name: string;
  identity_verified: boolean;
  received_at: string;
  due_days: number;
  processing_activity_id: string;
}

interface BreachFormState {
  breach_code: string;
  title: string;
  description: string;
  discovered_at: string;
  occurred_at: string;
  risk_level: PrivacyRiskRating;
  status: BreachStatus;
  supervisory_notification_required: boolean;
  supervisory_notified_at: string;
  notification_due_at: string;
  individuals_notified_at: string;
  affected_data_categories: string;
  affected_individuals_estimate: string;
  root_cause: string;
  remediation_summary: string;
  owner_membership_id: string;
}

interface TransferFormState {
  transfer_code: string;
  recipient_name: string;
  recipient_country: string;
  mechanism: TransferMechanism;
  tia_summary: string;
  safeguard_reference: string;
  processing_activity_id: string;
  status: TransferStatus;
  review_at: string;
  owner_membership_id: string;
}

interface ConsentFormState {
  consent_code: string;
  subject_reference: string;
  purpose: string;
  lawful_basis: ConsentLawfulBasis;
  processing_activity_id: string;
  status: ConsentStatus;
  granted_at: string;
  withdrawn_at: string;
  expires_at: string;
  evidence_reference: string;
  notes: string;
}

function emptyActivityForm(): ActivityFormState {
  return {
    activity_code: "",
    name: "",
    purpose: "",
    lawful_basis: "legitimate_interests",
    controller_role: "controller",
    special_category_data: false,
    data_subject_categories: "",
    personal_data_categories: "",
    systems: "",
    retention_period: "",
    transfer_mechanism: "",
    vendor_id: "",
    owner_membership_id: "",
    status: "draft",
    last_reviewed_at: "",
    next_review_at: "",
  };
}

function emptyDpiaForm(activityId = ""): DpiaFormState {
  return {
    processing_activity_id: activityId,
    title: "",
    status: "screening",
    screening_outcome: "required",
    risk_rating: "medium",
    necessity_assessment: "",
    risk_description: "",
    mitigation_measures: "",
    residual_risk_rating: "",
    dpo_opinion: "",
    next_review_at: "",
  };
}

function emptyDsrForm(): DsrFormState {
  return {
    request_code: "",
    request_type: "access",
    requester_name: "",
    identity_verified: false,
    received_at: new Date().toISOString().slice(0, 10),
    due_days: 30,
    processing_activity_id: "",
  };
}

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

function emptyBreachForm(): BreachFormState {
  return {
    breach_code: "",
    title: "",
    description: "",
    discovered_at: `${todayIso()}T09:00`,
    occurred_at: "",
    risk_level: "medium",
    status: "identified",
    supervisory_notification_required: false,
    supervisory_notified_at: "",
    notification_due_at: "",
    individuals_notified_at: "",
    affected_data_categories: "",
    affected_individuals_estimate: "",
    root_cause: "",
    remediation_summary: "",
    owner_membership_id: "",
  };
}

function emptyTransferForm(): TransferFormState {
  return {
    transfer_code: "",
    recipient_name: "",
    recipient_country: "",
    mechanism: "scc",
    tia_summary: "",
    safeguard_reference: "",
    processing_activity_id: "",
    status: "draft",
    review_at: "",
    owner_membership_id: "",
  };
}

function emptyConsentForm(): ConsentFormState {
  return {
    consent_code: "",
    subject_reference: "",
    purpose: "",
    lawful_basis: "consent",
    processing_activity_id: "",
    status: "active",
    granted_at: todayIso(),
    withdrawn_at: "",
    expires_at: "",
    evidence_reference: "",
    notes: "",
  };
}

function isoDateTime(value: string): string | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  if (trimmed.endsWith("Z") || /[+-]\d{2}:\d{2}$/.test(trimmed)) return trimmed;
  const withSeconds = trimmed.length === 16 ? `${trimmed}:00` : trimmed;
  return `${withSeconds}Z`;
}

function dateTimeInput(value: string | null): string {
  return value ? value.slice(0, 16) : "";
}

function labelFor(value: string): string {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function nullable(value: string): string | null {
  return value.trim().length > 0 ? value.trim() : null;
}

function activityTone(status: string): BadgeTone {
  if (status === "active") return "success";
  if (status === "under_review") return "info";
  if (status === "retired") return "warning";
  return "neutral";
}

function dpiaTone(status: string): BadgeTone {
  if (status === "approved") return "success";
  if (status === "rejected") return "warning";
  if (status === "pending_dpo") return "warning";
  if (status === "in_progress") return "info";
  return "neutral";
}

function dsrTone(status: string): BadgeTone {
  if (status === "completed") return "success";
  if (status === "rejected") return "warning";
  if (status === "in_progress") return "info";
  if (status === "awaiting_processor") return "warning";
  return "neutral";
}

function riskTone(risk: string | null): BadgeTone {
  if (risk === "critical" || risk === "high") return "warning";
  if (risk === "medium") return "warning";
  if (risk === "low") return "success";
  return "neutral";
}

function breachTone(status: string): BadgeTone {
  if (status === "closed") return "success";
  if (status === "notified") return "info";
  if (status === "assessing") return "warning";
  return "neutral";
}

function transferTone(status: string): BadgeTone {
  if (status === "active") return "success";
  if (status === "suspended") return "warning";
  return "neutral";
}

function consentTone(status: string): BadgeTone {
  if (status === "active") return "success";
  if (status === "withdrawn") return "warning";
  return "neutral";
}

function buildBreachInput(form: BreachFormState): PrivacyBreachCreateInput {
  return {
    breach_code: form.breach_code.trim(),
    title: form.title.trim(),
    description: form.description.trim(),
    discovered_at: isoDateTime(form.discovered_at) ?? "",
    occurred_at: isoDateTime(form.occurred_at),
    risk_level: form.risk_level,
    status: form.status,
    supervisory_notification_required: form.supervisory_notification_required,
    supervisory_notified_at: isoDateTime(form.supervisory_notified_at),
    notification_due_at: isoDateTime(form.notification_due_at),
    individuals_notified_at: isoDateTime(form.individuals_notified_at),
    affected_data_categories: form.affected_data_categories.trim(),
    affected_individuals_estimate:
      form.affected_individuals_estimate.trim() === ""
        ? null
        : Number(form.affected_individuals_estimate),
    root_cause: nullable(form.root_cause),
    remediation_summary: nullable(form.remediation_summary),
    owner_membership_id: form.owner_membership_id || null,
  };
}

function buildTransferInput(form: TransferFormState): PrivacyTransferCreateInput {
  return {
    transfer_code: form.transfer_code.trim(),
    recipient_name: form.recipient_name.trim(),
    recipient_country: form.recipient_country.trim(),
    mechanism: form.mechanism,
    tia_summary: nullable(form.tia_summary),
    safeguard_reference: nullable(form.safeguard_reference),
    processing_activity_id: form.processing_activity_id || null,
    status: form.status,
    review_at: form.review_at || null,
    owner_membership_id: form.owner_membership_id || null,
  };
}

function buildConsentInput(form: ConsentFormState): PrivacyConsentCreateInput {
  return {
    consent_code: form.consent_code.trim(),
    subject_reference: form.subject_reference.trim(),
    purpose: form.purpose.trim(),
    lawful_basis: form.lawful_basis,
    processing_activity_id: form.processing_activity_id || null,
    status: form.status,
    granted_at: form.granted_at,
    withdrawn_at: form.withdrawn_at || null,
    expires_at: form.expires_at || null,
    evidence_reference: nullable(form.evidence_reference),
    notes: nullable(form.notes),
  };
}

function buildActivityInput(form: ActivityFormState): ProcessingActivityCreateInput {
  return {
    activity_code: form.activity_code.trim(),
    name: form.name.trim(),
    purpose: form.purpose.trim(),
    lawful_basis: form.lawful_basis,
    controller_role: form.controller_role,
    special_category_data: form.special_category_data,
    data_subject_categories: form.data_subject_categories.trim(),
    personal_data_categories: form.personal_data_categories.trim(),
    systems: nullable(form.systems),
    retention_period: form.retention_period.trim(),
    transfer_mechanism: nullable(form.transfer_mechanism),
    vendor_id: form.vendor_id || null,
    owner_membership_id: form.owner_membership_id || null,
    status: form.status,
    last_reviewed_at: form.last_reviewed_at || null,
    next_review_at: form.next_review_at || null,
  };
}

function buildDpiaInput(form: DpiaFormState): DpiaCreateInput {
  return {
    processing_activity_id: form.processing_activity_id,
    title: form.title.trim(),
    status: form.status,
    screening_outcome: form.screening_outcome,
    risk_rating: form.risk_rating,
    necessity_assessment: form.necessity_assessment.trim(),
    risk_description: form.risk_description.trim(),
    mitigation_measures: nullable(form.mitigation_measures),
    residual_risk_rating: form.residual_risk_rating || null,
    dpo_opinion: nullable(form.dpo_opinion),
    next_review_at: form.next_review_at || null,
  };
}

function buildDpiaUpdate(form: DpiaFormState): DpiaUpdateInput {
  const { processing_activity_id: _ignored, ...rest } = buildDpiaInput(form);
  void _ignored;
  return rest;
}

function buildDsrInput(form: DsrFormState): DsrCreateInput {
  return {
    request_code: form.request_code.trim(),
    request_type: form.request_type,
    requester_name: form.requester_name.trim(),
    identity_verified: form.identity_verified,
    received_at: form.received_at,
    due_days: form.due_days,
    processing_activity_id: form.processing_activity_id || null,
  };
}

export function PrivacyPage() {
  const queryClient = useQueryClient();
  const fieldId = useId();
  const access = useWorkspaceAccess();
  const [search, setSearch] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [activityStatus, setActivityStatus] = useState("");
  const [dsrStatusFilter, setDsrStatusFilter] = useState("");
  const [activityFormOpen, setActivityFormOpen] = useState(false);
  const [editingActivity, setEditingActivity] = useState<ProcessingActivity | null>(null);
  const [activityForm, setActivityForm] = useState<ActivityFormState>(emptyActivityForm);
  const [dpiaFormOpen, setDpiaFormOpen] = useState(false);
  const [editingDpia, setEditingDpia] = useState<Dpia | null>(null);
  const [dpiaForm, setDpiaForm] = useState<DpiaFormState>(emptyDpiaForm);
  const [dsrFormOpen, setDsrFormOpen] = useState(false);
  const [dsrForm, setDsrForm] = useState<DsrFormState>(emptyDsrForm);
  const [selectedDsr, setSelectedDsr] = useState<DataSubjectRequest | null>(null);
  const [dsrEdit, setDsrEdit] = useState<{
    status: DsrStatus;
    identity_verified: boolean;
    resolution_summary: string;
  }>({ status: "received", identity_verified: false, resolution_summary: "" });
  const [dsrNotice, setDsrNotice] = useState<string | null>(null);
  const [breachFormOpen, setBreachFormOpen] = useState(false);
  const [editingBreach, setEditingBreach] = useState<PrivacyBreach | null>(null);
  const [breachForm, setBreachForm] = useState<BreachFormState>(emptyBreachForm);
  const [transferFormOpen, setTransferFormOpen] = useState(false);
  const [editingTransfer, setEditingTransfer] = useState<PrivacyTransfer | null>(null);
  const [transferForm, setTransferForm] = useState<TransferFormState>(emptyTransferForm);
  const [consentFormOpen, setConsentFormOpen] = useState(false);
  const [editingConsent, setEditingConsent] = useState<PrivacyConsent | null>(null);
  const [consentForm, setConsentForm] = useState<ConsentFormState>(emptyConsentForm);
  const limit = 25;

  const canRead = access.can("privacy.read");
  const canManage = access.can("privacy.manage");

  const activitiesQuery = useQuery({
    queryKey: [
      "privacy",
      "activities",
      access.organizationId,
      access.identity,
      appliedSearch,
      activityStatus,
    ],
    queryFn: () =>
      fetchProcessingActivities(access.organizationId, {
        search: appliedSearch,
        status: activityStatus,
        limit: limit,
        offset: 0,
      }),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const activityOptionsQuery = useQuery({
    queryKey: ["privacy", "activity-options", access.organizationId, access.identity],
    queryFn: () => fetchProcessingActivities(access.organizationId, { limit: 100, offset: 0 }),
    enabled: Boolean(access.organizationId && canRead && canManage),
    retry: false,
  });

  const dpiasQuery = useQuery({
    queryKey: ["privacy", "dpias", access.organizationId, access.identity],
    queryFn: () => fetchDpias(access.organizationId, { limit: 50, offset: 0 }),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const dsrsQuery = useQuery({
    queryKey: ["privacy", "dsrs", access.organizationId, access.identity, dsrStatusFilter],
    queryFn: () =>
      fetchDataSubjectRequests(access.organizationId, {
        status: dsrStatusFilter,
        limit: 50,
        offset: 0,
      }),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const breachesQuery = useQuery({
    queryKey: ["privacy", "breaches", access.organizationId, access.identity],
    queryFn: () => fetchPrivacyBreaches(access.organizationId, { limit: 50, offset: 0 }),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const transfersQuery = useQuery({
    queryKey: ["privacy", "transfers", access.organizationId, access.identity],
    queryFn: () => fetchPrivacyTransfers(access.organizationId, { limit: 50, offset: 0 }),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const consentsQuery = useQuery({
    queryKey: ["privacy", "consents", access.organizationId, access.identity],
    queryFn: () => fetchPrivacyConsents(access.organizationId, { limit: 50, offset: 0 }),
    enabled: Boolean(access.organizationId && canRead),
    retry: false,
  });

  const membershipsQuery = useQuery({
    queryKey: ["privacy", "memberships", access.organizationId, access.identity],
    queryFn: () => fetchMemberships(access.organizationId),
    enabled: Boolean(access.organizationId && canRead && canManage),
    retry: false,
  });

  const vendorsQuery = useQuery({
    queryKey: ["privacy", "vendors", access.organizationId, access.identity],
    queryFn: () => fetchVendors(access.organizationId, { limit: 100, offset: 0 }),
    enabled: Boolean(access.organizationId && canRead && canManage),
    retry: false,
  });

  const activities = activitiesQuery.data;
  const activityOptions = activityOptionsQuery.data?.items ?? [];
  const dpias = dpiasQuery.data;
  const dsrs = dsrsQuery.data;
  const breaches = breachesQuery.data;
  const transfers = transfersQuery.data;
  const consents = consentsQuery.data;
  const activeMembers = (membershipsQuery.data ?? []).filter(
    (membership) => membership.status === "active",
  );
  const vendors = vendorsQuery.data?.items ?? [];

  const activitySaveMutation = useMutation({
    mutationFn: (state: ActivityFormState) => {
      const input = buildActivityInput(state);
      return editingActivity
        ? updateProcessingActivity(
            access.organizationId,
            editingActivity.id,
            input,
            access.csrfToken,
          )
        : createProcessingActivity(access.organizationId, input, access.csrfToken);
    },
    onSuccess: async () => {
      setActivityFormOpen(false);
      setEditingActivity(null);
      setActivityForm(emptyActivityForm());
      await queryClient.invalidateQueries({ queryKey: ["privacy"] });
    },
  });

  const dpiaSaveMutation = useMutation({
    mutationFn: (state: DpiaFormState) =>
      editingDpia
        ? updateDpia(
            access.organizationId,
            editingDpia.id,
            buildDpiaUpdate(state),
            access.csrfToken,
          )
        : createDpia(access.organizationId, buildDpiaInput(state), access.csrfToken),
    onSuccess: async () => {
      setDpiaFormOpen(false);
      setEditingDpia(null);
      setDpiaForm(emptyDpiaForm());
      await queryClient.invalidateQueries({ queryKey: ["privacy"] });
    },
  });

  const dsrCreateMutation = useMutation({
    mutationFn: (state: DsrFormState) =>
      createDataSubjectRequest(access.organizationId, buildDsrInput(state), access.csrfToken),
    onSuccess: async (saved) => {
      setDsrFormOpen(false);
      setDsrForm(emptyDsrForm());
      setSelectedDsr(saved);
      setDsrEdit({
        status: saved.status,
        identity_verified: saved.identity_verified,
        resolution_summary: saved.resolution_summary ?? "",
      });
      setDsrNotice(`Data subject request ${saved.request_code} was created.`);
      await queryClient.invalidateQueries({ queryKey: ["privacy"] });
    },
  });

  const dsrUpdateMutation = useMutation({
    mutationFn: () => {
      if (!selectedDsr) {
        throw new Error("No data subject request selected.");
      }
      const input: DsrUpdateInput = {
        status: dsrEdit.status,
        identity_verified: dsrEdit.identity_verified,
        resolution_summary: nullable(dsrEdit.resolution_summary),
      };
      return updateDataSubjectRequest(
        access.organizationId,
        selectedDsr.id,
        input,
        access.csrfToken,
      );
    },
    onSuccess: async (saved) => {
      setSelectedDsr(saved);
      setDsrEdit({
        status: saved.status,
        identity_verified: saved.identity_verified,
        resolution_summary: saved.resolution_summary ?? "",
      });
      setDsrNotice(`Data subject request ${saved.request_code} was updated.`);
      await queryClient.invalidateQueries({ queryKey: ["privacy"] });
    },
  });

  const breachSaveMutation = useMutation({
    mutationFn: (state: BreachFormState) => {
      const input = buildBreachInput(state);
      return editingBreach
        ? updatePrivacyBreach(
            access.organizationId,
            editingBreach.id,
            input as PrivacyBreachUpdateInput,
            access.csrfToken,
          )
        : createPrivacyBreach(access.organizationId, input, access.csrfToken);
    },
    onSuccess: async () => {
      setBreachFormOpen(false);
      setEditingBreach(null);
      setBreachForm(emptyBreachForm());
      await queryClient.invalidateQueries({ queryKey: ["privacy"] });
    },
  });

  const transferSaveMutation = useMutation({
    mutationFn: (state: TransferFormState) => {
      const input = buildTransferInput(state);
      return editingTransfer
        ? updatePrivacyTransfer(access.organizationId, editingTransfer.id, input, access.csrfToken)
        : createPrivacyTransfer(access.organizationId, input, access.csrfToken);
    },
    onSuccess: async () => {
      setTransferFormOpen(false);
      setEditingTransfer(null);
      setTransferForm(emptyTransferForm());
      await queryClient.invalidateQueries({ queryKey: ["privacy"] });
    },
  });

  const consentSaveMutation = useMutation({
    mutationFn: (state: ConsentFormState) => {
      const input = buildConsentInput(state);
      return editingConsent
        ? updatePrivacyConsent(access.organizationId, editingConsent.id, input, access.csrfToken)
        : createPrivacyConsent(access.organizationId, input, access.csrfToken);
    },
    onSuccess: async () => {
      setConsentFormOpen(false);
      setEditingConsent(null);
      setConsentForm(emptyConsentForm());
      await queryClient.invalidateQueries({ queryKey: ["privacy"] });
    },
  });

  const resetForms = () => {
    setActivityFormOpen(false);
    setEditingActivity(null);
    setActivityForm(emptyActivityForm());
    setDpiaFormOpen(false);
    setEditingDpia(null);
    setDpiaForm(emptyDpiaForm());
    setDsrFormOpen(false);
    setDsrForm(emptyDsrForm());
    setSelectedDsr(null);
    setDsrNotice(null);
    setBreachFormOpen(false);
    setEditingBreach(null);
    setBreachForm(emptyBreachForm());
    setTransferFormOpen(false);
    setEditingTransfer(null);
    setTransferForm(emptyTransferForm());
    setConsentFormOpen(false);
    setEditingConsent(null);
    setConsentForm(emptyConsentForm());
    activitySaveMutation.reset();
    dpiaSaveMutation.reset();
    dsrCreateMutation.reset();
    dsrUpdateMutation.reset();
    breachSaveMutation.reset();
    transferSaveMutation.reset();
    consentSaveMutation.reset();
  };

  const openCreateActivity = () => {
    setEditingActivity(null);
    setActivityForm(emptyActivityForm());
    setActivityFormOpen(true);
    activitySaveMutation.reset();
  };

  const openEditActivity = (activity: ProcessingActivity) => {
    setEditingActivity(activity);
    setActivityForm({
      activity_code: activity.activity_code,
      name: activity.name,
      purpose: activity.purpose,
      lawful_basis: activity.lawful_basis,
      controller_role: activity.controller_role,
      special_category_data: activity.special_category_data,
      data_subject_categories: activity.data_subject_categories,
      personal_data_categories: activity.personal_data_categories,
      systems: activity.systems ?? "",
      retention_period: activity.retention_period,
      transfer_mechanism: activity.transfer_mechanism ?? "",
      vendor_id: activity.vendor_id ?? "",
      owner_membership_id: activity.owner?.id ?? "",
      status: activity.status,
      last_reviewed_at: activity.last_reviewed_at?.slice(0, 10) ?? "",
      next_review_at: activity.next_review_at?.slice(0, 10) ?? "",
    });
    setActivityFormOpen(true);
    activitySaveMutation.reset();
  };

  const openCreateDpia = () => {
    setEditingDpia(null);
    setDpiaForm(emptyDpiaForm(activityOptions[0]?.id ?? ""));
    setDpiaFormOpen(true);
    dpiaSaveMutation.reset();
  };

  const openCreateDsr = () => {
    setDsrForm(emptyDsrForm());
    setDsrFormOpen(true);
    dsrCreateMutation.reset();
  };

  const openEditDpia = (dpia: Dpia) => {
    setEditingDpia(dpia);
    setDpiaForm({
      processing_activity_id: dpia.processing_activity_id,
      title: dpia.title,
      status: dpia.status,
      screening_outcome: dpia.screening_outcome,
      risk_rating: dpia.risk_rating,
      necessity_assessment: dpia.necessity_assessment,
      risk_description: dpia.risk_description,
      mitigation_measures: dpia.mitigation_measures ?? "",
      residual_risk_rating: dpia.residual_risk_rating ?? "",
      dpo_opinion: dpia.dpo_opinion ?? "",
      next_review_at: dpia.next_review_at?.slice(0, 10) ?? "",
    });
    setDpiaFormOpen(true);
    dpiaSaveMutation.reset();
  };

  const openDsr = (dsr: DataSubjectRequest) => {
    setSelectedDsr(dsr);
    setDsrEdit({
      status: dsr.status,
      identity_verified: dsr.identity_verified,
      resolution_summary: dsr.resolution_summary ?? "",
    });
    setDsrNotice(null);
    dsrUpdateMutation.reset();
  };

  const openCreateBreach = () => {
    setEditingBreach(null);
    setBreachForm(emptyBreachForm());
    setBreachFormOpen(true);
    breachSaveMutation.reset();
  };

  const openEditBreach = (breach: PrivacyBreach) => {
    setEditingBreach(breach);
    setBreachForm({
      breach_code: breach.breach_code,
      title: breach.title,
      description: breach.description,
      discovered_at: dateTimeInput(breach.discovered_at),
      occurred_at: dateTimeInput(breach.occurred_at),
      risk_level: breach.risk_level,
      status: breach.status,
      supervisory_notification_required: breach.supervisory_notification_required,
      supervisory_notified_at: dateTimeInput(breach.supervisory_notified_at),
      notification_due_at: dateTimeInput(breach.notification_due_at),
      individuals_notified_at: dateTimeInput(breach.individuals_notified_at),
      affected_data_categories: breach.affected_data_categories,
      affected_individuals_estimate:
        breach.affected_individuals_estimate === null
          ? ""
          : String(breach.affected_individuals_estimate),
      root_cause: breach.root_cause ?? "",
      remediation_summary: breach.remediation_summary ?? "",
      owner_membership_id: breach.owner?.id ?? "",
    });
    setBreachFormOpen(true);
    breachSaveMutation.reset();
  };

  const openCreateTransfer = () => {
    setEditingTransfer(null);
    setTransferForm(emptyTransferForm());
    setTransferFormOpen(true);
    transferSaveMutation.reset();
  };

  const openEditTransfer = (transfer: PrivacyTransfer) => {
    setEditingTransfer(transfer);
    setTransferForm({
      transfer_code: transfer.transfer_code,
      recipient_name: transfer.recipient_name,
      recipient_country: transfer.recipient_country,
      mechanism: transfer.mechanism,
      tia_summary: transfer.tia_summary ?? "",
      safeguard_reference: transfer.safeguard_reference ?? "",
      processing_activity_id: transfer.processing_activity_id ?? "",
      status: transfer.status,
      review_at: transfer.review_at ?? "",
      owner_membership_id: transfer.owner?.id ?? "",
    });
    setTransferFormOpen(true);
    transferSaveMutation.reset();
  };

  const openCreateConsent = () => {
    setEditingConsent(null);
    setConsentForm(emptyConsentForm());
    setConsentFormOpen(true);
    consentSaveMutation.reset();
  };

  const openEditConsent = (consent: PrivacyConsent) => {
    setEditingConsent(consent);
    setConsentForm({
      consent_code: consent.consent_code,
      subject_reference: consent.subject_reference,
      purpose: consent.purpose,
      lawful_basis: consent.lawful_basis,
      processing_activity_id: consent.processing_activity_id ?? "",
      status: consent.status,
      granted_at: consent.granted_at,
      withdrawn_at: consent.withdrawn_at ?? "",
      expires_at: consent.expires_at ?? "",
      evidence_reference: consent.evidence_reference ?? "",
      notes: consent.notes ?? "",
    });
    setConsentFormOpen(true);
    consentSaveMutation.reset();
  };

  const handleActivitySubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    activitySaveMutation.mutate(activityForm);
  };

  const handleDpiaSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    dpiaSaveMutation.mutate(dpiaForm);
  };

  const handleDsrCreate = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    dsrCreateMutation.mutate(dsrForm);
  };

  const handleDsrUpdate = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    dsrUpdateMutation.mutate();
  };

  const handleBreachSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    breachSaveMutation.mutate(breachForm);
  };

  const handleTransferSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    transferSaveMutation.mutate(transferForm);
  };

  const handleConsentSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    consentSaveMutation.mutate(consentForm);
  };

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Privacy operations</p>
          <h1>Privacy Operations</h1>
          <p className="page-lede">
            Keep records of processing activities, data protection impact assessments and data
            subject requests in one workspace. Records link to shared members, vendors and audit
            history.
          </p>
        </div>
        <span className="meta-chip">GDPR workspace</span>
      </header>

      <Alert tone="info" title="What is real in this build" className="mt-6">
        All records are stored in this organization&apos;s database and changed only by users with
        the privacy.manage permission. Demonstration rows are synthetic. This workspace does not
        send notifications to regulators and does not replace DPO or legal review. Data subject
        request deadlines use a default 30-day baseline from the received date.
      </Alert>

      <Card className="admin-context-card">
        <div className="card-body admin-context-row">
          <div className="field">
            <label htmlFor="privacy-organization">Organization</label>
            <select
              id="privacy-organization"
              className="select"
              value={access.organizationId}
              disabled={access.organizations.length === 0}
              onChange={(event) => {
                access.setSelectedOrganizationId(event.target.value);
                setAppliedSearch("");
                setSearch("");
                setActivityStatus("");
                setDsrStatusFilter("");
                resetForms();
              }}
            >
              {access.organizations.length === 0 ? (
                <option value="">No organizations available</option>
              ) : (
                access.organizations.map((organization) => (
                  <option key={organization.id} value={organization.id}>
                    {organization.name}
                  </option>
                ))
              )}
            </select>
          </div>
          <p className="field-hint">
            Privacy records are isolated per organization. Switching organizations clears open
            forms.
          </p>
        </div>
      </Card>

      {access.organizationsQuery.isError ? (
        <ApiErrorAlert
          title="Organization context could not be loaded"
          error={access.organizationsQuery.error}
        />
      ) : null}
      {access.permissionsQuery.isPending && !access.organizationsQuery.isError ? (
        <p className="loading-note" role="status">
          Loading privacy permissions...
        </p>
      ) : null}
      {access.permissionsQuery.isError ? (
        <ApiErrorAlert
          title="Privacy permissions could not be loaded"
          error={access.permissionsQuery.error}
        />
      ) : null}
      {access.permissionsQuery.isSuccess && !canRead ? (
        <Alert tone="danger" title="Privacy access required">
          You need the privacy.read permission to view Privacy Operations.
        </Alert>
      ) : null}

      {canRead ? (
        <>
          <Card>
            <div className="card-header">
              <div>
                <h2 className="card-title">Processing activities (RoPA)</h2>
                <p className="card-description">
                  {activities
                    ? `${activities.total} processing activity record(s) in this organization.`
                    : "Loading processing activities..."}
                </p>
              </div>
              {canManage ? (
                <Button variant="secondary" onClick={openCreateActivity}>
                  Add processing activity
                </Button>
              ) : null}
            </div>
            <div className="card-body">
              <form
                className="form-row"
                role="search"
                onSubmit={(event) => {
                  event.preventDefault();
                  setAppliedSearch(search.trim());
                }}
              >
                <div className="field">
                  <label htmlFor={`${fieldId}-activity-search`}>Search processing activities</label>
                  <input
                    id={`${fieldId}-activity-search`}
                    className="input"
                    value={search}
                    maxLength={120}
                    placeholder="Code, name or purpose"
                    onChange={(event) => setSearch(event.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor={`${fieldId}-activity-status`}>Activity status</label>
                  <select
                    id={`${fieldId}-activity-status`}
                    className="select"
                    value={activityStatus}
                    onChange={(event) => setActivityStatus(event.target.value)}
                  >
                    <option value="">All statuses</option>
                    {processingActivityStatuses.map((value) => (
                      <option key={value} value={value}>
                        {labelFor(value)}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="form-actions">
                  <Button type="submit" variant="secondary">
                    Search
                  </Button>
                </div>
              </form>

              {activityFormOpen && canManage ? (
                <form
                  className="form-stack"
                  aria-label={
                    editingActivity ? "Edit processing activity" : "Create processing activity"
                  }
                  onSubmit={handleActivitySubmit}
                >
                  <h3 className="card-title">
                    {editingActivity
                      ? `Edit ${editingActivity.activity_code}`
                      : "New processing activity"}
                  </h3>
                  <div className="form-grid">
                    <div className="field">
                      <label htmlFor={`${fieldId}-code`}>Activity code</label>
                      <input
                        id={`${fieldId}-code`}
                        className="input"
                        required
                        maxLength={64}
                        value={activityForm.activity_code}
                        onChange={(event) =>
                          setActivityForm({ ...activityForm, activity_code: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-name`}>Activity name</label>
                      <input
                        id={`${fieldId}-name`}
                        className="input"
                        required
                        maxLength={200}
                        value={activityForm.name}
                        onChange={(event) =>
                          setActivityForm({ ...activityForm, name: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-basis`}>Lawful basis</label>
                      <select
                        id={`${fieldId}-basis`}
                        className="select"
                        value={activityForm.lawful_basis}
                        onChange={(event) =>
                          setActivityForm({
                            ...activityForm,
                            lawful_basis: event.target.value as LawfulBasis,
                          })
                        }
                      >
                        {lawfulBases.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-role`}>Controller role</label>
                      <select
                        id={`${fieldId}-role`}
                        className="select"
                        value={activityForm.controller_role}
                        onChange={(event) =>
                          setActivityForm({
                            ...activityForm,
                            controller_role: event.target.value as ControllerRole,
                          })
                        }
                      >
                        {controllerRoles.map((value) => (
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
                        value={activityForm.status}
                        onChange={(event) =>
                          setActivityForm({
                            ...activityForm,
                            status: event.target.value as ProcessingActivityStatus,
                          })
                        }
                      >
                        {processingActivityStatuses.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-retention`}>Retention period</label>
                      <input
                        id={`${fieldId}-retention`}
                        className="input"
                        required
                        maxLength={200}
                        value={activityForm.retention_period}
                        onChange={(event) =>
                          setActivityForm({
                            ...activityForm,
                            retention_period: event.target.value,
                          })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-subjects`}>Data subject categories</label>
                      <input
                        id={`${fieldId}-subjects`}
                        className="input"
                        required
                        value={activityForm.data_subject_categories}
                        onChange={(event) =>
                          setActivityForm({
                            ...activityForm,
                            data_subject_categories: event.target.value,
                          })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-personal`}>Personal data categories</label>
                      <input
                        id={`${fieldId}-personal`}
                        className="input"
                        required
                        value={activityForm.personal_data_categories}
                        onChange={(event) =>
                          setActivityForm({
                            ...activityForm,
                            personal_data_categories: event.target.value,
                          })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-systems`}>Systems</label>
                      <input
                        id={`${fieldId}-systems`}
                        className="input"
                        value={activityForm.systems}
                        onChange={(event) =>
                          setActivityForm({ ...activityForm, systems: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-transfer`}>Transfer mechanism</label>
                      <input
                        id={`${fieldId}-transfer`}
                        className="input"
                        maxLength={200}
                        placeholder="Example: SCC, adequacy decision"
                        value={activityForm.transfer_mechanism}
                        onChange={(event) =>
                          setActivityForm({
                            ...activityForm,
                            transfer_mechanism: event.target.value,
                          })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-owner`}>Owner</label>
                      <select
                        id={`${fieldId}-owner`}
                        className="select"
                        value={activityForm.owner_membership_id}
                        onChange={(event) =>
                          setActivityForm({
                            ...activityForm,
                            owner_membership_id: event.target.value,
                          })
                        }
                      >
                        <option value="">No owner</option>
                        {activeMembers.map((membership) => (
                          <option key={membership.id} value={membership.id}>
                            {membership.display_name} ({membership.email})
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-vendor`}>Processor or vendor</label>
                      <select
                        id={`${fieldId}-vendor`}
                        className="select"
                        value={activityForm.vendor_id}
                        onChange={(event) =>
                          setActivityForm({ ...activityForm, vendor_id: event.target.value })
                        }
                      >
                        <option value="">No linked vendor</option>
                        {vendors.map((vendor) => (
                          <option key={vendor.id} value={vendor.id}>
                            {vendor.name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-last-review`}>Last reviewed</label>
                      <input
                        id={`${fieldId}-last-review`}
                        type="date"
                        className="input"
                        value={activityForm.last_reviewed_at}
                        onChange={(event) =>
                          setActivityForm({
                            ...activityForm,
                            last_reviewed_at: event.target.value,
                          })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-next-review`}>Next review</label>
                      <input
                        id={`${fieldId}-next-review`}
                        type="date"
                        className="input"
                        value={activityForm.next_review_at}
                        onChange={(event) =>
                          setActivityForm({
                            ...activityForm,
                            next_review_at: event.target.value,
                          })
                        }
                      />
                    </div>
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-purpose`}>Purpose</label>
                    <textarea
                      id={`${fieldId}-purpose`}
                      className="textarea"
                      required
                      rows={2}
                      value={activityForm.purpose}
                      onChange={(event) =>
                        setActivityForm({ ...activityForm, purpose: event.target.value })
                      }
                    />
                  </div>
                  <label className="checkbox-field" htmlFor={`${fieldId}-special`}>
                    <input
                      id={`${fieldId}-special`}
                      type="checkbox"
                      checked={activityForm.special_category_data}
                      onChange={(event) =>
                        setActivityForm({
                          ...activityForm,
                          special_category_data: event.target.checked,
                        })
                      }
                    />
                    Special category or criminal offence data
                  </label>
                  {activitySaveMutation.isError ? (
                    <ApiErrorAlert
                      title="Processing activity could not be saved"
                      error={activitySaveMutation.error}
                    />
                  ) : null}
                  <div className="form-actions">
                    <Button type="submit" disabled={activitySaveMutation.isPending}>
                      {activitySaveMutation.isPending ? "Saving..." : "Save processing activity"}
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      onClick={() => {
                        setActivityFormOpen(false);
                        setEditingActivity(null);
                      }}
                    >
                      Cancel
                    </Button>
                  </div>
                </form>
              ) : null}

              {activitiesQuery.isPending ? (
                <p className="loading-note" role="status">
                  Loading processing activities...
                </p>
              ) : null}
              {activitiesQuery.isError ? (
                <ApiErrorAlert
                  title="Processing activities could not be loaded"
                  error={activitiesQuery.error}
                />
              ) : null}
              {activities && activities.items.length === 0 ? (
                <p className="empty-state">
                  No processing activities match these filters.
                  {canManage ? " Add a processing activity to start the RoPA." : ""}
                </p>
              ) : null}
              {activities && activities.items.length > 0 ? (
                <div className="table-wrap" role="region" aria-label="Processing activities table">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th scope="col">Code</th>
                        <th scope="col">Name</th>
                        <th scope="col">Lawful basis</th>
                        <th scope="col">Role</th>
                        <th scope="col">Status</th>
                        <th scope="col">Special category</th>
                        <th scope="col">Retention</th>
                        <th scope="col">Owner</th>
                        <th scope="col">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {activities.items.map((activity) => (
                        <tr key={activity.id}>
                          <td>{activity.activity_code}</td>
                          <td>
                            {activity.name}
                            <div className="cell-detail">{activity.purpose}</div>
                          </td>
                          <td>{labelFor(activity.lawful_basis)}</td>
                          <td>{labelFor(activity.controller_role)}</td>
                          <td>
                            <StatusBadge tone={activityTone(activity.status)}>
                              {labelFor(activity.status)}
                            </StatusBadge>
                          </td>
                          <td>{activity.special_category_data ? "Yes" : "No"}</td>
                          <td>{activity.retention_period}</td>
                          <td>{activity.owner ? activity.owner.display_name : "Unassigned"}</td>
                          <td>
                            {canManage ? (
                              <Button
                                variant="secondary"
                                onClick={() => openEditActivity(activity)}
                                aria-label={`Edit processing activity ${activity.activity_code}`}
                              >
                                Edit
                              </Button>
                            ) : (
                              <span className="cell-detail">Read only</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
            </div>
          </Card>

          <Card>
            <div className="card-header">
              <div>
                <h2 className="card-title">Data protection impact assessments (DPIA)</h2>
                <p className="card-description">
                  {dpias
                    ? `${dpias.total} DPIA record(s). Approval or rejection requires a recorded DPO opinion.`
                    : "Loading DPIAs..."}
                </p>
              </div>
              {canManage ? (
                <Button
                  variant="secondary"
                  onClick={openCreateDpia}
                  disabled={!activityOptionsQuery.isSuccess || activityOptions.length === 0}
                >
                  Add DPIA
                </Button>
              ) : null}
            </div>
            <div className="card-body">
              {activityOptionsQuery.isError ? (
                <ApiErrorAlert
                  title="Processing activity options could not be loaded"
                  error={activityOptionsQuery.error}
                />
              ) : null}
              {dpiaFormOpen && canManage ? (
                <form
                  className="form-stack"
                  aria-label={editingDpia ? "Edit DPIA" : "Create DPIA"}
                  onSubmit={handleDpiaSubmit}
                >
                  <h3 className="card-title">
                    {editingDpia ? `Edit ${editingDpia.title}` : "New DPIA"}
                  </h3>
                  <div className="form-grid">
                    <div className="field">
                      <label htmlFor={`${fieldId}-dpia-activity`}>Processing activity</label>
                      <select
                        id={`${fieldId}-dpia-activity`}
                        className="select"
                        required
                        disabled={Boolean(editingDpia)}
                        value={dpiaForm.processing_activity_id}
                        onChange={(event) =>
                          setDpiaForm({
                            ...dpiaForm,
                            processing_activity_id: event.target.value,
                          })
                        }
                      >
                        <option value="">Select a processing activity</option>
                        {activityOptions.map((activity) => (
                          <option key={activity.id} value={activity.id}>
                            {activity.activity_code} — {activity.name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-dpia-title`}>DPIA title</label>
                      <input
                        id={`${fieldId}-dpia-title`}
                        className="input"
                        required
                        maxLength={200}
                        value={dpiaForm.title}
                        onChange={(event) =>
                          setDpiaForm({ ...dpiaForm, title: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-dpia-status`}>DPIA status</label>
                      <select
                        id={`${fieldId}-dpia-status`}
                        className="select"
                        value={dpiaForm.status}
                        onChange={(event) =>
                          setDpiaForm({ ...dpiaForm, status: event.target.value as DpiaStatus })
                        }
                      >
                        {dpiaStatuses.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-dpia-screening`}>Screening outcome</label>
                      <select
                        id={`${fieldId}-dpia-screening`}
                        className="select"
                        value={dpiaForm.screening_outcome}
                        onChange={(event) =>
                          setDpiaForm({
                            ...dpiaForm,
                            screening_outcome: event.target.value as DpiaScreening,
                          })
                        }
                      >
                        {dpiaScreenings.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-dpia-risk`}>Risk rating</label>
                      <select
                        id={`${fieldId}-dpia-risk`}
                        className="select"
                        value={dpiaForm.risk_rating}
                        onChange={(event) =>
                          setDpiaForm({
                            ...dpiaForm,
                            risk_rating: event.target.value as PrivacyRiskRating,
                          })
                        }
                      >
                        {privacyRiskRatings.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-dpia-residual`}>Residual risk rating</label>
                      <select
                        id={`${fieldId}-dpia-residual`}
                        className="select"
                        value={dpiaForm.residual_risk_rating}
                        onChange={(event) =>
                          setDpiaForm({
                            ...dpiaForm,
                            residual_risk_rating: event.target.value as PrivacyRiskRating | "",
                          })
                        }
                      >
                        <option value="">Not assessed</option>
                        {privacyRiskRatings.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-dpia-review`}>Next review</label>
                      <input
                        id={`${fieldId}-dpia-review`}
                        type="date"
                        className="input"
                        value={dpiaForm.next_review_at}
                        onChange={(event) =>
                          setDpiaForm({ ...dpiaForm, next_review_at: event.target.value })
                        }
                      />
                    </div>
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-dpia-necessity`}>
                      Necessity and proportionality
                    </label>
                    <textarea
                      id={`${fieldId}-dpia-necessity`}
                      className="textarea"
                      required
                      rows={2}
                      value={dpiaForm.necessity_assessment}
                      onChange={(event) =>
                        setDpiaForm({ ...dpiaForm, necessity_assessment: event.target.value })
                      }
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-dpia-risk-text`}>Risk description</label>
                    <textarea
                      id={`${fieldId}-dpia-risk-text`}
                      className="textarea"
                      required
                      rows={2}
                      value={dpiaForm.risk_description}
                      onChange={(event) =>
                        setDpiaForm({ ...dpiaForm, risk_description: event.target.value })
                      }
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-dpia-mitigation`}>Mitigation measures</label>
                    <textarea
                      id={`${fieldId}-dpia-mitigation`}
                      className="textarea"
                      rows={2}
                      value={dpiaForm.mitigation_measures}
                      onChange={(event) =>
                        setDpiaForm({ ...dpiaForm, mitigation_measures: event.target.value })
                      }
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-dpia-dpo`}>DPO opinion</label>
                    <textarea
                      id={`${fieldId}-dpia-dpo`}
                      className="textarea"
                      rows={2}
                      placeholder="Required before a DPIA can be approved or rejected"
                      value={dpiaForm.dpo_opinion}
                      onChange={(event) =>
                        setDpiaForm({ ...dpiaForm, dpo_opinion: event.target.value })
                      }
                    />
                  </div>
                  {dpiaSaveMutation.isError ? (
                    <ApiErrorAlert title="DPIA could not be saved" error={dpiaSaveMutation.error} />
                  ) : null}
                  <div className="form-actions">
                    <Button type="submit" disabled={dpiaSaveMutation.isPending}>
                      {dpiaSaveMutation.isPending ? "Saving..." : "Save DPIA"}
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      onClick={() => {
                        setDpiaFormOpen(false);
                        setEditingDpia(null);
                      }}
                    >
                      Cancel
                    </Button>
                  </div>
                </form>
              ) : null}

              {dpiasQuery.isPending ? (
                <p className="loading-note" role="status">
                  Loading DPIAs...
                </p>
              ) : null}
              {dpiasQuery.isError ? (
                <ApiErrorAlert title="DPIAs could not be loaded" error={dpiasQuery.error} />
              ) : null}
              {dpias && dpias.items.length === 0 ? (
                <p className="empty-state">No DPIAs recorded yet.</p>
              ) : null}
              {dpias && dpias.items.length > 0 ? (
                <div className="table-wrap" role="region" aria-label="DPIAs table">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th scope="col">Title</th>
                        <th scope="col">Processing activity</th>
                        <th scope="col">Status</th>
                        <th scope="col">Screening</th>
                        <th scope="col">Risk</th>
                        <th scope="col">Residual risk</th>
                        <th scope="col">Next review</th>
                        <th scope="col">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {dpias.items.map((dpia) => (
                        <tr key={dpia.id}>
                          <td>{dpia.title}</td>
                          <td>
                            {dpia.activity_code}
                            <div className="cell-detail">{dpia.activity_name}</div>
                          </td>
                          <td>
                            <StatusBadge tone={dpiaTone(dpia.status)}>
                              {labelFor(dpia.status)}
                            </StatusBadge>
                          </td>
                          <td>{labelFor(dpia.screening_outcome)}</td>
                          <td>
                            <StatusBadge tone={riskTone(dpia.risk_rating)}>
                              {labelFor(dpia.risk_rating)}
                            </StatusBadge>
                          </td>
                          <td>
                            {dpia.residual_risk_rating
                              ? labelFor(dpia.residual_risk_rating)
                              : "Not assessed"}
                          </td>
                          <td>{dpia.next_review_at ?? "Not scheduled"}</td>
                          <td>
                            {canManage ? (
                              <Button
                                variant="secondary"
                                onClick={() => openEditDpia(dpia)}
                                aria-label={`Edit DPIA ${dpia.title}`}
                              >
                                Edit
                              </Button>
                            ) : (
                              <span className="cell-detail">Read only</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
            </div>
          </Card>

          <Card>
            <div className="card-header">
              <div>
                <h2 className="card-title">Data subject requests</h2>
                <p className="card-description">
                  {dsrs
                    ? `${dsrs.total} request(s). Requests past their due date stay marked as overdue until closed.`
                    : "Loading data subject requests..."}
                </p>
              </div>
              {canManage ? (
                <Button variant="secondary" onClick={openCreateDsr}>
                  Add data subject request
                </Button>
              ) : null}
            </div>
            <div className="card-body">
              <div className="field">
                <label htmlFor={`${fieldId}-dsr-status-filter`}>Request status filter</label>
                <select
                  id={`${fieldId}-dsr-status-filter`}
                  className="select"
                  value={dsrStatusFilter}
                  onChange={(event) => setDsrStatusFilter(event.target.value)}
                >
                  <option value="">All statuses</option>
                  {dsrStatuses.map((value) => (
                    <option key={value} value={value}>
                      {labelFor(value)}
                    </option>
                  ))}
                </select>
              </div>

              {dsrFormOpen && canManage ? (
                <form
                  className="form-stack"
                  aria-label="Create data subject request"
                  onSubmit={handleDsrCreate}
                >
                  <h3 className="card-title">New data subject request</h3>
                  <div className="form-grid">
                    <div className="field">
                      <label htmlFor={`${fieldId}-dsr-code`}>Request code</label>
                      <input
                        id={`${fieldId}-dsr-code`}
                        className="input"
                        required
                        maxLength={64}
                        value={dsrForm.request_code}
                        onChange={(event) =>
                          setDsrForm({ ...dsrForm, request_code: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-dsr-type`}>Request type</label>
                      <select
                        id={`${fieldId}-dsr-type`}
                        className="select"
                        value={dsrForm.request_type}
                        onChange={(event) =>
                          setDsrForm({ ...dsrForm, request_type: event.target.value as DsrType })
                        }
                      >
                        {dsrTypes.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-dsr-requester`}>Requester name</label>
                      <input
                        id={`${fieldId}-dsr-requester`}
                        className="input"
                        required
                        maxLength={200}
                        value={dsrForm.requester_name}
                        onChange={(event) =>
                          setDsrForm({ ...dsrForm, requester_name: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-dsr-received`}>Received date</label>
                      <input
                        id={`${fieldId}-dsr-received`}
                        type="date"
                        className="input"
                        required
                        value={dsrForm.received_at}
                        onChange={(event) =>
                          setDsrForm({ ...dsrForm, received_at: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-dsr-due-days`}>Response deadline (days)</label>
                      <input
                        id={`${fieldId}-dsr-due-days`}
                        type="number"
                        className="input"
                        min={7}
                        max={90}
                        required
                        value={dsrForm.due_days}
                        onChange={(event) =>
                          setDsrForm({
                            ...dsrForm,
                            due_days: Number(event.target.value) || 30,
                          })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-dsr-activity`}>Related processing activity</label>
                      <select
                        id={`${fieldId}-dsr-activity`}
                        className="select"
                        value={dsrForm.processing_activity_id}
                        onChange={(event) =>
                          setDsrForm({
                            ...dsrForm,
                            processing_activity_id: event.target.value,
                          })
                        }
                      >
                        <option value="">Not linked</option>
                        {activityOptions.map((activity) => (
                          <option key={activity.id} value={activity.id}>
                            {activity.activity_code} — {activity.name}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                  <label className="checkbox-field" htmlFor={`${fieldId}-dsr-verified`}>
                    <input
                      id={`${fieldId}-dsr-verified`}
                      type="checkbox"
                      checked={dsrForm.identity_verified}
                      onChange={(event) =>
                        setDsrForm({
                          ...dsrForm,
                          identity_verified: event.target.checked,
                        })
                      }
                    />
                    Identity verified
                  </label>
                  <p className="field-hint">
                    The due date is calculated automatically as {dsrForm.due_days} days after the
                    received date (default 30 days; allowed range 7 to 90 days).
                  </p>
                  {dsrCreateMutation.isError ? (
                    <ApiErrorAlert
                      title="Data subject request could not be created"
                      error={dsrCreateMutation.error}
                    />
                  ) : null}
                  <div className="form-actions">
                    <Button type="submit" disabled={dsrCreateMutation.isPending}>
                      {dsrCreateMutation.isPending ? "Saving..." : "Save data subject request"}
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      onClick={() => {
                        setDsrFormOpen(false);
                        setDsrForm(emptyDsrForm());
                        dsrCreateMutation.reset();
                      }}
                    >
                      Cancel
                    </Button>
                  </div>
                </form>
              ) : null}

              {dsrsQuery.isPending ? (
                <p className="loading-note" role="status">
                  Loading data subject requests...
                </p>
              ) : null}
              {dsrsQuery.isError ? (
                <ApiErrorAlert
                  title="Data subject requests could not be loaded"
                  error={dsrsQuery.error}
                />
              ) : null}
              {dsrs && dsrs.items.length === 0 ? (
                <p className="empty-state">No data subject requests match this filter.</p>
              ) : null}
              {dsrs && dsrs.items.length > 0 ? (
                <div className="table-wrap" role="region" aria-label="Data subject requests table">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th scope="col">Code</th>
                        <th scope="col">Type</th>
                        <th scope="col">Requester</th>
                        <th scope="col">Received</th>
                        <th scope="col">Due</th>
                        <th scope="col">Status</th>
                        <th scope="col">Processing activity</th>
                        <th scope="col">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {dsrs.items.map((dsr) => (
                        <tr key={dsr.id}>
                          <td>{dsr.request_code}</td>
                          <td>{labelFor(dsr.request_type)}</td>
                          <td>
                            {dsr.requester_name}
                            <div className="cell-detail">
                              {dsr.identity_verified
                                ? "Identity verified"
                                : "Identity not verified"}
                            </div>
                          </td>
                          <td>{dsr.received_at}</td>
                          <td>
                            {dsr.due_at}
                            {dsr.overdue ? (
                              <div>
                                <StatusBadge tone="warning">Overdue</StatusBadge>
                              </div>
                            ) : null}
                          </td>
                          <td>
                            <StatusBadge tone={dsrTone(dsr.status)}>
                              {labelFor(dsr.status)}
                            </StatusBadge>
                          </td>
                          <td>{dsr.activity_code ?? "Not linked"}</td>
                          <td>
                            <Button
                              variant="secondary"
                              onClick={() => openDsr(dsr)}
                              aria-label={`${canManage ? "Open" : "View"} data subject request ${dsr.request_code}`}
                            >
                              {canManage ? "Open" : "View"}
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}

              {selectedDsr ? (
                <div className="form-stack">
                  {dsrNotice ? (
                    <Alert tone="info" title="Data subject request saved">
                      {dsrNotice}
                    </Alert>
                  ) : null}
                  {canManage ? (
                    <form aria-label="Update data subject request" onSubmit={handleDsrUpdate}>
                      <h3 className="card-title">Update {selectedDsr.request_code}</h3>
                      <p className="card-description">
                        Type: {labelFor(selectedDsr.request_type)} · Received:{" "}
                        {selectedDsr.received_at} · Due: {selectedDsr.due_at}
                      </p>
                      <div className="form-grid">
                        <div className="field">
                          <label htmlFor={`${fieldId}-dsr-update-status`}>Request status</label>
                          <select
                            id={`${fieldId}-dsr-update-status`}
                            className="select"
                            value={dsrEdit.status}
                            onChange={(event) =>
                              setDsrEdit({
                                ...dsrEdit,
                                status: event.target.value as DsrStatus,
                              })
                            }
                          >
                            {dsrStatuses.map((value) => (
                              <option key={value} value={value}>
                                {labelFor(value)}
                              </option>
                            ))}
                          </select>
                        </div>
                      </div>
                      <label className="checkbox-field" htmlFor={`${fieldId}-dsr-update-verified`}>
                        <input
                          id={`${fieldId}-dsr-update-verified`}
                          type="checkbox"
                          checked={dsrEdit.identity_verified}
                          onChange={(event) =>
                            setDsrEdit({
                              ...dsrEdit,
                              identity_verified: event.target.checked,
                            })
                          }
                        />
                        Identity verified
                      </label>
                      <div className="field">
                        <label htmlFor={`${fieldId}-dsr-resolution`}>Resolution summary</label>
                        <textarea
                          id={`${fieldId}-dsr-resolution`}
                          className="textarea"
                          rows={2}
                          placeholder="Required when the request is completed"
                          value={dsrEdit.resolution_summary}
                          onChange={(event) =>
                            setDsrEdit({
                              ...dsrEdit,
                              resolution_summary: event.target.value,
                            })
                          }
                        />
                      </div>
                      {dsrUpdateMutation.isError ? (
                        <ApiErrorAlert
                          title="Data subject request could not be updated"
                          error={dsrUpdateMutation.error}
                        />
                      ) : null}
                      <div className="form-actions">
                        <Button type="submit" disabled={dsrUpdateMutation.isPending}>
                          {dsrUpdateMutation.isPending ? "Saving..." : "Save request"}
                        </Button>
                        <Button
                          type="button"
                          variant="secondary"
                          onClick={() => {
                            setSelectedDsr(null);
                            setDsrNotice(null);
                            dsrUpdateMutation.reset();
                          }}
                        >
                          Close
                        </Button>
                      </div>
                    </form>
                  ) : (
                    <>
                      <p className="field-hint">
                        You need the privacy.manage permission to update this request.
                      </p>
                      <div className="form-actions">
                        <Button
                          type="button"
                          variant="secondary"
                          onClick={() => {
                            setSelectedDsr(null);
                            setDsrNotice(null);
                          }}
                        >
                          Close
                        </Button>
                      </div>
                    </>
                  )}
                </div>
              ) : null}
            </div>
          </Card>

          <Card>
            <div className="card-header">
              <div>
                <h2 className="card-title">Privacy breach register</h2>
                <p className="card-description">
                  {breaches
                    ? `${breaches.total} breach record(s). Track Article 33/34 notification deadlines; this workspace does not send regulator notices.`
                    : "Loading privacy breaches..."}
                </p>
              </div>
              {canManage ? (
                <Button variant="secondary" onClick={openCreateBreach}>
                  Add breach
                </Button>
              ) : null}
            </div>
            <div className="card-body">
              {breachFormOpen && canManage ? (
                <form
                  className="form-stack"
                  aria-label={editingBreach ? "Edit privacy breach" : "Create privacy breach"}
                  onSubmit={handleBreachSubmit}
                >
                  <h3 className="card-title">
                    {editingBreach ? `Edit ${editingBreach.breach_code}` : "New privacy breach"}
                  </h3>
                  <div className="form-grid">
                    <div className="field">
                      <label htmlFor={`${fieldId}-breach-code`}>Breach code</label>
                      <input
                        id={`${fieldId}-breach-code`}
                        className="input"
                        required
                        maxLength={64}
                        value={breachForm.breach_code}
                        onChange={(event) =>
                          setBreachForm({ ...breachForm, breach_code: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-breach-title`}>Breach title</label>
                      <input
                        id={`${fieldId}-breach-title`}
                        className="input"
                        required
                        maxLength={200}
                        value={breachForm.title}
                        onChange={(event) =>
                          setBreachForm({ ...breachForm, title: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-breach-discovered`}>Discovered at</label>
                      <input
                        id={`${fieldId}-breach-discovered`}
                        type="datetime-local"
                        className="input"
                        required
                        value={breachForm.discovered_at}
                        onChange={(event) =>
                          setBreachForm({ ...breachForm, discovered_at: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-breach-occurred`}>Occurred at</label>
                      <input
                        id={`${fieldId}-breach-occurred`}
                        type="datetime-local"
                        className="input"
                        value={breachForm.occurred_at}
                        onChange={(event) =>
                          setBreachForm({ ...breachForm, occurred_at: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-breach-risk`}>Breach risk level</label>
                      <select
                        id={`${fieldId}-breach-risk`}
                        className="select"
                        value={breachForm.risk_level}
                        onChange={(event) =>
                          setBreachForm({
                            ...breachForm,
                            risk_level: event.target.value as PrivacyRiskRating,
                          })
                        }
                      >
                        {privacyRiskRatings.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-breach-status`}>Breach status</label>
                      <select
                        id={`${fieldId}-breach-status`}
                        className="select"
                        value={breachForm.status}
                        onChange={(event) =>
                          setBreachForm({
                            ...breachForm,
                            status: event.target.value as BreachStatus,
                          })
                        }
                      >
                        {breachStatuses.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-breach-notification-due`}>
                        Supervisory notification due
                      </label>
                      <input
                        id={`${fieldId}-breach-notification-due`}
                        type="datetime-local"
                        className="input"
                        value={breachForm.notification_due_at}
                        onChange={(event) =>
                          setBreachForm({
                            ...breachForm,
                            notification_due_at: event.target.value,
                          })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-breach-supervisory-notified`}>
                        Supervisory notified at
                      </label>
                      <input
                        id={`${fieldId}-breach-supervisory-notified`}
                        type="datetime-local"
                        className="input"
                        value={breachForm.supervisory_notified_at}
                        onChange={(event) =>
                          setBreachForm({
                            ...breachForm,
                            supervisory_notified_at: event.target.value,
                          })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-breach-individuals-notified`}>
                        Individuals notified at
                      </label>
                      <input
                        id={`${fieldId}-breach-individuals-notified`}
                        type="datetime-local"
                        className="input"
                        value={breachForm.individuals_notified_at}
                        onChange={(event) =>
                          setBreachForm({
                            ...breachForm,
                            individuals_notified_at: event.target.value,
                          })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-breach-estimate`}>
                        Affected individuals estimate
                      </label>
                      <input
                        id={`${fieldId}-breach-estimate`}
                        type="number"
                        min={0}
                        className="input"
                        value={breachForm.affected_individuals_estimate}
                        onChange={(event) =>
                          setBreachForm({
                            ...breachForm,
                            affected_individuals_estimate: event.target.value,
                          })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-breach-owner`}>Breach owner</label>
                      <select
                        id={`${fieldId}-breach-owner`}
                        className="select"
                        value={breachForm.owner_membership_id}
                        onChange={(event) =>
                          setBreachForm({
                            ...breachForm,
                            owner_membership_id: event.target.value,
                          })
                        }
                      >
                        <option value="">Unassigned</option>
                        {activeMembers.map((member) => (
                          <option key={member.id} value={member.id}>
                            {member.display_name}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                  <label className="checkbox-field" htmlFor={`${fieldId}-breach-required`}>
                    <input
                      id={`${fieldId}-breach-required`}
                      type="checkbox"
                      checked={breachForm.supervisory_notification_required}
                      onChange={(event) =>
                        setBreachForm({
                          ...breachForm,
                          supervisory_notification_required: event.target.checked,
                        })
                      }
                    />
                    Supervisory notification required
                  </label>
                  <div className="field">
                    <label htmlFor={`${fieldId}-breach-description`}>Breach description</label>
                    <textarea
                      id={`${fieldId}-breach-description`}
                      className="textarea"
                      required
                      rows={2}
                      value={breachForm.description}
                      onChange={(event) =>
                        setBreachForm({ ...breachForm, description: event.target.value })
                      }
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-breach-categories`}>Affected data categories</label>
                    <textarea
                      id={`${fieldId}-breach-categories`}
                      className="textarea"
                      required
                      rows={2}
                      value={breachForm.affected_data_categories}
                      onChange={(event) =>
                        setBreachForm({
                          ...breachForm,
                          affected_data_categories: event.target.value,
                        })
                      }
                    />
                  </div>
                  <div className="form-grid">
                    <div className="field">
                      <label htmlFor={`${fieldId}-breach-cause`}>Root cause</label>
                      <textarea
                        id={`${fieldId}-breach-cause`}
                        className="textarea"
                        rows={2}
                        value={breachForm.root_cause}
                        onChange={(event) =>
                          setBreachForm({ ...breachForm, root_cause: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-breach-remediation`}>Remediation summary</label>
                      <textarea
                        id={`${fieldId}-breach-remediation`}
                        className="textarea"
                        rows={2}
                        value={breachForm.remediation_summary}
                        onChange={(event) =>
                          setBreachForm({
                            ...breachForm,
                            remediation_summary: event.target.value,
                          })
                        }
                      />
                    </div>
                  </div>
                  {breachSaveMutation.isError ? (
                    <ApiErrorAlert
                      title="Privacy breach could not be saved"
                      error={breachSaveMutation.error}
                    />
                  ) : null}
                  <div className="form-actions">
                    <Button type="submit" disabled={breachSaveMutation.isPending}>
                      {breachSaveMutation.isPending ? "Saving..." : "Save breach"}
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      onClick={() => {
                        setBreachFormOpen(false);
                        setEditingBreach(null);
                        setBreachForm(emptyBreachForm());
                        breachSaveMutation.reset();
                      }}
                    >
                      Cancel
                    </Button>
                  </div>
                </form>
              ) : null}
              {breachesQuery.isPending ? (
                <p className="loading-note" role="status">
                  Loading privacy breaches...
                </p>
              ) : null}
              {breachesQuery.isError ? (
                <ApiErrorAlert
                  title="Privacy breaches could not be loaded"
                  error={breachesQuery.error}
                />
              ) : null}
              {breaches && breaches.items.length === 0 ? (
                <p className="empty-state">No privacy breaches recorded yet.</p>
              ) : null}
              {breaches && breaches.items.length > 0 ? (
                <div className="table-wrap" role="region" aria-label="Privacy breaches table">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th scope="col">Code</th>
                        <th scope="col">Title</th>
                        <th scope="col">Risk</th>
                        <th scope="col">Status</th>
                        <th scope="col">Notification due</th>
                        <th scope="col">Supervisory notified</th>
                        <th scope="col">Individuals notified</th>
                        <th scope="col">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {breaches.items.map((breach) => (
                        <tr key={breach.id}>
                          <td>{breach.breach_code}</td>
                          <td>
                            {breach.title}
                            <div className="cell-detail">
                              {breach.affected_data_categories}
                              {breach.affected_individuals_estimate !== null
                                ? ` · ~${breach.affected_individuals_estimate} individual(s)`
                                : ""}
                            </div>
                          </td>
                          <td>
                            <StatusBadge tone={riskTone(breach.risk_level)}>
                              {labelFor(breach.risk_level)}
                            </StatusBadge>
                          </td>
                          <td>
                            <StatusBadge tone={breachTone(breach.status)}>
                              {labelFor(breach.status)}
                            </StatusBadge>
                          </td>
                          <td>{breach.notification_due_at ?? "Not set"}</td>
                          <td>{breach.supervisory_notified_at ?? "Not notified"}</td>
                          <td>{breach.individuals_notified_at ?? "Not notified"}</td>
                          <td>
                            {canManage ? (
                              <Button
                                variant="secondary"
                                onClick={() => openEditBreach(breach)}
                                aria-label={`Edit privacy breach ${breach.breach_code}`}
                              >
                                Edit
                              </Button>
                            ) : (
                              <span className="cell-detail">Read only</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
            </div>
          </Card>

          <Card>
            <div className="card-header">
              <div>
                <h2 className="card-title">International transfer register</h2>
                <p className="card-description">
                  {transfers
                    ? `${transfers.total} transfer record(s). Record adequacy, SCC, BCR or derogation safeguards and TIA summaries.`
                    : "Loading transfer records..."}
                </p>
              </div>
              {canManage ? (
                <Button variant="secondary" onClick={openCreateTransfer}>
                  Add transfer
                </Button>
              ) : null}
            </div>
            <div className="card-body">
              {transferFormOpen && canManage ? (
                <form
                  className="form-stack"
                  aria-label={editingTransfer ? "Edit privacy transfer" : "Create privacy transfer"}
                  onSubmit={handleTransferSubmit}
                >
                  <h3 className="card-title">
                    {editingTransfer
                      ? `Edit ${editingTransfer.transfer_code}`
                      : "New international transfer"}
                  </h3>
                  <div className="form-grid">
                    <div className="field">
                      <label htmlFor={`${fieldId}-transfer-code`}>Transfer code</label>
                      <input
                        id={`${fieldId}-transfer-code`}
                        className="input"
                        required
                        maxLength={64}
                        value={transferForm.transfer_code}
                        onChange={(event) =>
                          setTransferForm({ ...transferForm, transfer_code: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-transfer-recipient`}>Recipient name</label>
                      <input
                        id={`${fieldId}-transfer-recipient`}
                        className="input"
                        required
                        maxLength={200}
                        value={transferForm.recipient_name}
                        onChange={(event) =>
                          setTransferForm({
                            ...transferForm,
                            recipient_name: event.target.value,
                          })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-transfer-country`}>Recipient country</label>
                      <input
                        id={`${fieldId}-transfer-country`}
                        className="input"
                        required
                        maxLength={100}
                        value={transferForm.recipient_country}
                        onChange={(event) =>
                          setTransferForm({
                            ...transferForm,
                            recipient_country: event.target.value,
                          })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-transfer-mechanism`}>Transfer mechanism</label>
                      <select
                        id={`${fieldId}-transfer-mechanism`}
                        className="select"
                        value={transferForm.mechanism}
                        onChange={(event) =>
                          setTransferForm({
                            ...transferForm,
                            mechanism: event.target.value as TransferMechanism,
                          })
                        }
                      >
                        {transferMechanisms.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-transfer-status`}>Transfer status</label>
                      <select
                        id={`${fieldId}-transfer-status`}
                        className="select"
                        value={transferForm.status}
                        onChange={(event) =>
                          setTransferForm({
                            ...transferForm,
                            status: event.target.value as TransferStatus,
                          })
                        }
                      >
                        {transferStatuses.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-transfer-activity`}>
                        Transfer processing activity
                      </label>
                      <select
                        id={`${fieldId}-transfer-activity`}
                        className="select"
                        value={transferForm.processing_activity_id}
                        onChange={(event) =>
                          setTransferForm({
                            ...transferForm,
                            processing_activity_id: event.target.value,
                          })
                        }
                      >
                        <option value="">Not linked</option>
                        {activityOptions.map((activity) => (
                          <option key={activity.id} value={activity.id}>
                            {activity.activity_code} — {activity.name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-transfer-review`}>Transfer review date</label>
                      <input
                        id={`${fieldId}-transfer-review`}
                        type="date"
                        className="input"
                        value={transferForm.review_at}
                        onChange={(event) =>
                          setTransferForm({ ...transferForm, review_at: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-transfer-owner`}>Transfer owner</label>
                      <select
                        id={`${fieldId}-transfer-owner`}
                        className="select"
                        value={transferForm.owner_membership_id}
                        onChange={(event) =>
                          setTransferForm({
                            ...transferForm,
                            owner_membership_id: event.target.value,
                          })
                        }
                      >
                        <option value="">Unassigned</option>
                        {activeMembers.map((member) => (
                          <option key={member.id} value={member.id}>
                            {member.display_name}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-transfer-safeguard`}>Safeguard reference</label>
                    <input
                      id={`${fieldId}-transfer-safeguard`}
                      className="input"
                      maxLength={500}
                      value={transferForm.safeguard_reference}
                      onChange={(event) =>
                        setTransferForm({
                          ...transferForm,
                          safeguard_reference: event.target.value,
                        })
                      }
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-transfer-tia`}>TIA summary</label>
                    <textarea
                      id={`${fieldId}-transfer-tia`}
                      className="textarea"
                      rows={2}
                      value={transferForm.tia_summary}
                      onChange={(event) =>
                        setTransferForm({ ...transferForm, tia_summary: event.target.value })
                      }
                    />
                  </div>
                  {transferSaveMutation.isError ? (
                    <ApiErrorAlert
                      title="Transfer record could not be saved"
                      error={transferSaveMutation.error}
                    />
                  ) : null}
                  <div className="form-actions">
                    <Button type="submit" disabled={transferSaveMutation.isPending}>
                      {transferSaveMutation.isPending ? "Saving..." : "Save transfer"}
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      onClick={() => {
                        setTransferFormOpen(false);
                        setEditingTransfer(null);
                        setTransferForm(emptyTransferForm());
                        transferSaveMutation.reset();
                      }}
                    >
                      Cancel
                    </Button>
                  </div>
                </form>
              ) : null}
              {transfersQuery.isPending ? (
                <p className="loading-note" role="status">
                  Loading transfer records...
                </p>
              ) : null}
              {transfersQuery.isError ? (
                <ApiErrorAlert
                  title="Transfer records could not be loaded"
                  error={transfersQuery.error}
                />
              ) : null}
              {transfers && transfers.items.length === 0 ? (
                <p className="empty-state">No international transfers recorded yet.</p>
              ) : null}
              {transfers && transfers.items.length > 0 ? (
                <div className="table-wrap" role="region" aria-label="Privacy transfers table">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th scope="col">Code</th>
                        <th scope="col">Recipient</th>
                        <th scope="col">Country</th>
                        <th scope="col">Mechanism</th>
                        <th scope="col">Safeguard</th>
                        <th scope="col">Processing activity</th>
                        <th scope="col">Status</th>
                        <th scope="col">Review</th>
                        <th scope="col">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {transfers.items.map((transfer) => (
                        <tr key={transfer.id}>
                          <td>{transfer.transfer_code}</td>
                          <td>{transfer.recipient_name}</td>
                          <td>{transfer.recipient_country}</td>
                          <td>{labelFor(transfer.mechanism)}</td>
                          <td>{transfer.safeguard_reference ?? "Not set"}</td>
                          <td>{transfer.activity_code ?? "Not linked"}</td>
                          <td>
                            <StatusBadge tone={transferTone(transfer.status)}>
                              {labelFor(transfer.status)}
                            </StatusBadge>
                          </td>
                          <td>{transfer.review_at ?? "Not scheduled"}</td>
                          <td>
                            {canManage ? (
                              <Button
                                variant="secondary"
                                onClick={() => openEditTransfer(transfer)}
                                aria-label={`Edit privacy transfer ${transfer.transfer_code}`}
                              >
                                Edit
                              </Button>
                            ) : (
                              <span className="cell-detail">Read only</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
            </div>
          </Card>

          <Card>
            <div className="card-header">
              <div>
                <h2 className="card-title">Consent and legitimate interest register</h2>
                <p className="card-description">
                  {consents
                    ? `${consents.total} consent record(s). Store pseudonymous subject references only; never enter direct identifiers.`
                    : "Loading consent records..."}
                </p>
              </div>
              {canManage ? (
                <Button variant="secondary" onClick={openCreateConsent}>
                  Add consent
                </Button>
              ) : null}
            </div>
            <div className="card-body">
              {consentFormOpen && canManage ? (
                <form
                  className="form-stack"
                  aria-label={editingConsent ? "Edit privacy consent" : "Create privacy consent"}
                  onSubmit={handleConsentSubmit}
                >
                  <h3 className="card-title">
                    {editingConsent
                      ? `Edit ${editingConsent.consent_code}`
                      : "New consent or legitimate interest record"}
                  </h3>
                  <div className="form-grid">
                    <div className="field">
                      <label htmlFor={`${fieldId}-consent-code`}>Consent code</label>
                      <input
                        id={`${fieldId}-consent-code`}
                        className="input"
                        required
                        maxLength={64}
                        value={consentForm.consent_code}
                        onChange={(event) =>
                          setConsentForm({ ...consentForm, consent_code: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-consent-subject`}>
                        Subject reference (pseudonymous)
                      </label>
                      <input
                        id={`${fieldId}-consent-subject`}
                        className="input"
                        required
                        maxLength={120}
                        value={consentForm.subject_reference}
                        onChange={(event) =>
                          setConsentForm({
                            ...consentForm,
                            subject_reference: event.target.value,
                          })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-consent-basis`}>Consent lawful basis</label>
                      <select
                        id={`${fieldId}-consent-basis`}
                        className="select"
                        value={consentForm.lawful_basis}
                        onChange={(event) =>
                          setConsentForm({
                            ...consentForm,
                            lawful_basis: event.target.value as ConsentLawfulBasis,
                          })
                        }
                      >
                        {consentLawfulBases.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-consent-status`}>Consent status</label>
                      <select
                        id={`${fieldId}-consent-status`}
                        className="select"
                        value={consentForm.status}
                        onChange={(event) =>
                          setConsentForm({
                            ...consentForm,
                            status: event.target.value as ConsentStatus,
                          })
                        }
                      >
                        {consentStatuses.map((value) => (
                          <option key={value} value={value}>
                            {labelFor(value)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-consent-granted`}>Consent granted date</label>
                      <input
                        id={`${fieldId}-consent-granted`}
                        type="date"
                        className="input"
                        required
                        value={consentForm.granted_at}
                        onChange={(event) =>
                          setConsentForm({ ...consentForm, granted_at: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-consent-withdrawn`}>Consent withdrawn date</label>
                      <input
                        id={`${fieldId}-consent-withdrawn`}
                        type="date"
                        className="input"
                        value={consentForm.withdrawn_at}
                        onChange={(event) =>
                          setConsentForm({ ...consentForm, withdrawn_at: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-consent-expires`}>Consent expiry date</label>
                      <input
                        id={`${fieldId}-consent-expires`}
                        type="date"
                        className="input"
                        value={consentForm.expires_at}
                        onChange={(event) =>
                          setConsentForm({ ...consentForm, expires_at: event.target.value })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor={`${fieldId}-consent-activity`}>
                        Consent processing activity
                      </label>
                      <select
                        id={`${fieldId}-consent-activity`}
                        className="select"
                        value={consentForm.processing_activity_id}
                        onChange={(event) =>
                          setConsentForm({
                            ...consentForm,
                            processing_activity_id: event.target.value,
                          })
                        }
                      >
                        <option value="">Not linked</option>
                        {activityOptions.map((activity) => (
                          <option key={activity.id} value={activity.id}>
                            {activity.activity_code} — {activity.name}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-consent-purpose`}>Consent purpose</label>
                    <textarea
                      id={`${fieldId}-consent-purpose`}
                      className="textarea"
                      required
                      rows={2}
                      value={consentForm.purpose}
                      onChange={(event) =>
                        setConsentForm({ ...consentForm, purpose: event.target.value })
                      }
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-consent-evidence`}>
                      Consent evidence reference
                    </label>
                    <input
                      id={`${fieldId}-consent-evidence`}
                      className="input"
                      maxLength={500}
                      value={consentForm.evidence_reference}
                      onChange={(event) =>
                        setConsentForm({
                          ...consentForm,
                          evidence_reference: event.target.value,
                        })
                      }
                    />
                  </div>
                  <div className="field">
                    <label htmlFor={`${fieldId}-consent-notes`}>Consent notes</label>
                    <textarea
                      id={`${fieldId}-consent-notes`}
                      className="textarea"
                      rows={2}
                      value={consentForm.notes}
                      onChange={(event) =>
                        setConsentForm({ ...consentForm, notes: event.target.value })
                      }
                    />
                  </div>
                  {consentSaveMutation.isError ? (
                    <ApiErrorAlert
                      title="Consent record could not be saved"
                      error={consentSaveMutation.error}
                    />
                  ) : null}
                  <div className="form-actions">
                    <Button type="submit" disabled={consentSaveMutation.isPending}>
                      {consentSaveMutation.isPending ? "Saving..." : "Save consent"}
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      onClick={() => {
                        setConsentFormOpen(false);
                        setEditingConsent(null);
                        setConsentForm(emptyConsentForm());
                        consentSaveMutation.reset();
                      }}
                    >
                      Cancel
                    </Button>
                  </div>
                </form>
              ) : null}
              {consentsQuery.isPending ? (
                <p className="loading-note" role="status">
                  Loading consent records...
                </p>
              ) : null}
              {consentsQuery.isError ? (
                <ApiErrorAlert
                  title="Consent records could not be loaded"
                  error={consentsQuery.error}
                />
              ) : null}
              {consents && consents.items.length === 0 ? (
                <p className="empty-state">No consent or legitimate interest records yet.</p>
              ) : null}
              {consents && consents.items.length > 0 ? (
                <div className="table-wrap" role="region" aria-label="Privacy consents table">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th scope="col">Code</th>
                        <th scope="col">Subject reference</th>
                        <th scope="col">Purpose</th>
                        <th scope="col">Basis</th>
                        <th scope="col">Status</th>
                        <th scope="col">Granted</th>
                        <th scope="col">Withdrawn</th>
                        <th scope="col">Processing activity</th>
                        <th scope="col">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {consents.items.map((consent) => (
                        <tr key={consent.id}>
                          <td>{consent.consent_code}</td>
                          <td>{consent.subject_reference}</td>
                          <td>{consent.purpose}</td>
                          <td>{labelFor(consent.lawful_basis)}</td>
                          <td>
                            <StatusBadge tone={consentTone(consent.status)}>
                              {labelFor(consent.status)}
                            </StatusBadge>
                          </td>
                          <td>{consent.granted_at}</td>
                          <td>{consent.withdrawn_at ?? "Not withdrawn"}</td>
                          <td>{consent.activity_code ?? "Not linked"}</td>
                          <td>
                            {canManage ? (
                              <Button
                                variant="secondary"
                                onClick={() => openEditConsent(consent)}
                                aria-label={`Edit privacy consent ${consent.consent_code}`}
                              >
                                Edit
                              </Button>
                            ) : (
                              <span className="cell-detail">Read only</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
            </div>
          </Card>
        </>
      ) : null}
    </>
  );
}
