import { useQuery } from "@tanstack/react-query";

import { authSessionQueryKey, fetchAuthSession } from "../api/auth";
import { ApiError } from "../api/client";

export function useAuthSession() {
  const query = useQuery({
    queryKey: authSessionQueryKey,
    queryFn: fetchAuthSession,
    retry: false,
  });
  const unauthenticated =
    query.isError && query.error instanceof ApiError && query.error.status === 401;

  return { ...query, unauthenticated };
}
