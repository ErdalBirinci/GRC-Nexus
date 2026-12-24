import { useOutletContext } from "react-router-dom";

export interface AdminOutletContext {
  organizationId: string;
  csrfToken: string | null;
}

export function useAdminContext(): AdminOutletContext {
  return useOutletContext<AdminOutletContext>();
}
