import { useOutletContext } from "react-router-dom";

export interface AdminOutletContext {
  organizationId: string;
  csrfToken: string | null;
  permissions: string[] | null;
}

export function useAdminContext(): AdminOutletContext {
  return useOutletContext<AdminOutletContext>();
}
