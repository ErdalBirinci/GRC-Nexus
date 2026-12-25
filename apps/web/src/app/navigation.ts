export interface PlannedModule {
  label: string;
  description: string;
}

/** Future modules are shown as non-interactive labels until their phase is delivered. */
export const plannedModules: readonly PlannedModule[] = [
  { label: "My Workspace", description: "Assigned work and personal review queues. Planned." },
  { label: "Audits", description: "Audit plans, tests and findings. Planned." },
  { label: "Actions", description: "Corrective actions and owners. Planned." },
  { label: "Documents", description: "Controlled document register. Planned." },
  { label: "Reports", description: "Management reports and exports. Planned." },
];
