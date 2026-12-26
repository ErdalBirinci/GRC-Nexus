import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import {
  downloadImportTemplate,
  exportRegisterXlsx,
  importCsv,
  type ImportKind,
  type ImportResult,
} from "../api/imports";
import { Alert } from "./Alert";
import { ApiErrorAlert } from "./ApiErrorAlert";
import { Button } from "./Button";
import { Card } from "./Card";

interface RegisterImportPanelProps {
  organizationId: string;
  csrfToken: string | null;
  kind: ImportKind;
  title: string;
  invalidateKey: string;
}

function saveBlob(blob: Blob, filename: string) {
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

export function RegisterImportPanel({
  organizationId,
  csrfToken,
  kind,
  title,
  invalidateKey,
}: RegisterImportPanelProps) {
  const fieldId = useId();
  const queryClient = useQueryClient();
  const [csvText, setCsvText] = useState("");
  const [result, setResult] = useState<ImportResult | null>(null);

  const importMutation = useMutation({
    mutationFn: (dryRun: boolean) => importCsv(organizationId, kind, csvText, dryRun, csrfToken),
    onSuccess: async (response) => {
      setResult(response);
      if (!response.dry_run && response.created > 0) {
        await queryClient.invalidateQueries({ queryKey: [invalidateKey] });
      }
    },
  });

  const downloadMutation = useMutation({
    mutationFn: async (mode: "template" | "export") => {
      const blob =
        mode === "template"
          ? await downloadImportTemplate(organizationId, kind)
          : await exportRegisterXlsx(organizationId, kind);
      saveBlob(blob, mode === "template" ? `${kind}-template.xlsx` : `${kind}.xlsx`);
    },
  });

  const actionsDisabled = importMutation.isPending || !csvText.trim();

  return (
    <Card aria-labelledby={`${fieldId}-import-heading`}>
      <div className="card-header">
        <div>
          <p className="card-kicker">Bulk data</p>
          <h3 id={`${fieldId}-import-heading`} className="card-title">
            {title} CSV import and XLSX export
          </h3>
          <p className="card-description">
            Download the template, validate CSV rows before importing, or export the current
            register to XLSX.
          </p>
        </div>
      </div>
      <div className="card-body">
        <div className="form-stack">
          <div className="field">
            <label htmlFor={`${fieldId}-csv`}>{title} CSV data</label>
            <textarea
              id={`${fieldId}-csv`}
              className="input"
              rows={5}
              value={csvText}
              aria-label={`${title} CSV data`}
              placeholder="Paste CSV text including the header row"
              onChange={(event) => {
                setCsvText(event.target.value);
                setResult(null);
                importMutation.reset();
              }}
            />
            <p className="field-hint">Pipe or comma separated. The first row must be the header.</p>
          </div>
          <div className="button-row">
            <Button
              size="sm"
              variant="secondary"
              disabled={actionsDisabled}
              onClick={() => {
                setResult(null);
                importMutation.mutate(true);
              }}
            >
              Validate CSV
            </Button>
            <Button
              size="sm"
              disabled={actionsDisabled}
              onClick={() => {
                setResult(null);
                importMutation.mutate(false);
              }}
            >
              Import rows
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={downloadMutation.isPending}
              onClick={() => downloadMutation.mutate("template")}
            >
              Download template
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={downloadMutation.isPending}
              onClick={() => downloadMutation.mutate("export")}
            >
              Export XLSX
            </Button>
          </div>

          {downloadMutation.error ? (
            <ApiErrorAlert title="Download failed" error={downloadMutation.error} />
          ) : null}
          {importMutation.error ? (
            <ApiErrorAlert title={`${title} import failed`} error={importMutation.error} />
          ) : null}
          {result ? (
            <Alert
              tone={result.errors.length > 0 ? "danger" : "info"}
              title={result.dry_run ? "CSV validation complete" : "CSV import complete"}
            >
              <p>
                {result.dry_run
                  ? `Dry run: ${result.total_rows} row(s), ${result.total_rows - result.errors.length} valid, ${result.errors.length} error(s).`
                  : `Imported ${result.created} row(s).`}
              </p>
              {result.errors.length > 0 ? (
                <ul>
                  {result.errors.map((item) => (
                    <li key={`${item.row}-${item.message}`}>
                      Row {item.row}: {item.message}
                    </li>
                  ))}
                </ul>
              ) : null}
            </Alert>
          ) : null}
        </div>
      </div>
    </Card>
  );
}
