import { useMutation, useQueryClient } from "@tanstack/react-query";

import { logoutSession } from "../api/auth";
import { redirectToPath, safeRedirectPath } from "../lib/redirect";

export function useLogout() {
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: (csrfToken: string | null) => logoutSession(csrfToken),
    onSuccess: (result) => {
      queryClient.clear();
      redirectToPath(safeRedirectPath(result.redirect_url));
    },
  });

  return {
    logout: mutation.mutate,
    isPending: mutation.isPending,
    error: mutation.error,
    reset: mutation.reset,
  };
}
