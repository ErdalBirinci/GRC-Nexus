export interface PlannedModule {
  label: string;
  description: string;
}

/** Future modules are shown as non-interactive labels until their phase is delivered. */
export const plannedModules: readonly PlannedModule[] = [
  { label: "My Workspace", description: "Assigned work and personal review queues. Planned." },
  { label: "Reports", description: "Management reports and exports. Planned." },
];
