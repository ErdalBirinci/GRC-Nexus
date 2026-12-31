import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";

import {
  exportAuditEvents,
  fetchAuditEvents,
  type AuditExportFormat,
} from "../../api/administration";
import { ApiErrorAlert } from "../../components/ApiErrorAlert";
import { Button } from "../../components/Button";
import { useAdminContext } from "./AdminContext";

const PAGE_SIZE = 25;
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

function downloadBlob(blob: Blob, filename: string) {
  if (typeof URL.createObjectURL !== "function") {
    return;
  }
  try {
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  } catch {
    // Download is unavailable in some embedded and test environments.
  }
}

function formatMetadata(metadata: Record<string, unknown>): string {
  const entries = Object.entries(metadata);
  if (entries.length === 0) {
    return "None";
  }
  return entries
    .map(([key, value]) => {
      const rendered = Array.isArray(value) ? value.join(", ") : String(value);
      return `${key}: ${rendered}`;
    })
    .join("; ");
}

export function AuditEventsPage() {
  const { organizationId } = useAdminContext();
  const [offset, setOffset] = useState(0);

  const auditQuery = useQuery({
    queryKey: ["admin", "audit", organizationId, offset],
    queryFn: () => fetchAuditEvents(organizationId, { limit: PAGE_SIZE, offset }),
    placeholderData: (previousData) => previousData,
    retry: false,
  });

  const exportMutation = useMutation({
    mutationFn: (format: AuditExportFormat) => exportAuditEvents(organizationId, format),
    onSuccess: (blob, format) => {
      downloadBlob(blob, `grc-nexus-audit-events-synthetic-demo.${format}`);
    },
  });

  const items = auditQuery.data?.items ?? [];
  const hasNextPage = auditQuery.data?.items.length === PAGE_SIZE;
  const rangeStart = auditQuery.data ? auditQuery.data.offset + 1 : 0;

  return (
    <section className="admin-section" aria-labelledby="audit-heading">
      <div className="admin-section-header">
        <div>
          <h2 id="audit-heading">Audit events</h2>
          <p>
            Newest tenant audit events first. Platform sign-in events are not included in this
            tenant view.
          </p>
        </div>
        <div className="table-actions">
          <Button
            variant="secondary"
            size="sm"
            disabled={exportMutation.isPending || !organizationId}
            onClick={() => exportMutation.mutate("csv")}
          >
            {exportMutation.isPending ? "Exporting..." : "Export CSV"}
          </Button>
          <Button
            variant="secondary"
            size="sm"
            disabled={exportMutation.isPending || !organizationId}
            onClick={() => exportMutation.mutate("json")}
          >
            Export JSON
          </Button>
        </div>
      </div>

      {exportMutation.isError ? (
        <ApiErrorAlert title="Audit events could not be exported" error={exportMutation.error} />
      ) : null}

      {auditQuery.isPending ? (
        <p className="loading-note" role="status">
          Loading audit events...
        </p>
      ) : null}

      {auditQuery.isError ? (
        <ApiErrorAlert
          title="Audit events could not be loaded"
          error={auditQuery.error}
          hint="This screen needs the audit.read permission."
        />
      ) : null}

      {auditQuery.isSuccess && items.length === 0 && offset === 0 ? (
        <p className="empty-state">No audit events have been recorded for this organization.</p>
      ) : null}

      {auditQuery.isSuccess && items.length === 0 && offset > 0 ? (
        <>
          <p className="empty-state">No more audit events on this page.</p>
          <div className="pagination">
            <p className="pagination-status" aria-live="polite">
              End of audit events.
            </p>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
            >
              Previous page
            </Button>
          </div>
        </>
      ) : null}

      {auditQuery.isSuccess && items.length > 0 ? (
        <>
          <div
            className="table-wrap"
            role="region"
            aria-label="Audit events table"
            aria-busy={auditQuery.isFetching}
            tabIndex={0}
          >
            <table className="data-table">
              <caption className="sr-only">Organization audit events</caption>
              <thead>
                <tr>
                  <th scope="col">Time</th>
                  <th scope="col">Action</th>
                  <th scope="col">Entity</th>
                  <th scope="col">Actor</th>
                  <th scope="col">Request ID</th>
                  <th scope="col">Metadata</th>
                </tr>
              </thead>
              <tbody>
                {items.map((event) => (
                  <tr key={event.id}>
                    <td>
                      <time dateTime={event.occurred_at}>{formatTimestamp(event.occurred_at)}</time>
                    </td>
                    <td>
                      <code>{event.action}</code>
                    </td>
                    <td>
                      <p className="cell-primary">{event.entity_type}</p>
                      {event.entity_id ? (
                        <p className="mono-break cell-subtle">{event.entity_id}</p>
                      ) : (
                        <p className="cell-subtle">No entity ID</p>
                      )}
                    </td>
                    <td>
                      {event.actor_user_id ? (
                        <p className="mono-break cell-subtle">{event.actor_user_id}</p>
                      ) : (
                        <span className="cell-subtle">Not set</span>
                      )}
                    </td>
                    <td>
                      {event.request_id ? (
                        <code className="mono-break">{event.request_id}</code>
                      ) : (
                        <span className="cell-subtle">Not set</span>
                      )}
                    </td>
                    <td>
                      <span className="meta-value">{formatMetadata(event.safe_metadata)}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="pagination">
            <p className="pagination-status" aria-live="polite">
              Showing events {rangeStart} to {rangeStart + items.length - 1}.
            </p>
            <div className="table-actions">
              <Button
                variant="secondary"
                size="sm"
                disabled={offset === 0 || auditQuery.isFetching}
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              >
                Previous page
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={!hasNextPage || auditQuery.isFetching}
                onClick={() => setOffset(offset + PAGE_SIZE)}
              >
                Next page
              </Button>
            </div>
          </div>
        </>
      ) : null}
    </section>
  );
}
