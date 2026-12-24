export interface PlannedModule {
  label: string;
  description: string;
}

/** Future modules are shown as non-interactive labels until their phase is delivered. */
export const plannedModules: readonly PlannedModule[] = [
  { label: "My Workspace", description: "Assigned work and personal review queues. Planned." },
  { label: "ISMS & Controls", description: "Control register and assessments. Planned." },
  { label: "Risk Management", description: "Risk register and treatment plans. Planned." },
  { label: "Evidence", description: "Private evidence files and reviews. Planned." },
  { label: "Audits", description: "Audit plans, tests and findings. Planned." },
  { label: "Actions", description: "Corrective actions and owners. Planned." },
  { label: "Documents", description: "Controlled document register. Planned." },
  { label: "Reports", description: "Management reports and exports. Planned." },
];
