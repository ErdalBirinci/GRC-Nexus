import { ApiError } from "../api/client";
import { Alert } from "./Alert";

interface ApiErrorAlertProps {
  title: string;
  error: unknown;
  hint?: string;
}

export function ApiErrorAlert({ title, error, hint }: ApiErrorAlertProps) {
  const message = error instanceof ApiError ? error.message : "The request could not be completed.";
  const requestId = error instanceof ApiError ? error.requestId : null;

  return (
    <Alert tone="danger" title={title}>
      <p>{message}</p>
      {requestId ? (
        <p className="request-id">
          Request ID: <code>{requestId}</code>
        </p>
      ) : null}
      {hint ? <p className="alert-hint">{hint}</p> : null}
    </Alert>
  );
}
