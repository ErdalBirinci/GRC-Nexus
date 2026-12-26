import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { fetchSearchResults } from "../api/search";
import { useWorkspaceAccess } from "../app/useWorkspaceAccess";
import { Alert } from "../components/Alert";
import { ApiErrorAlert } from "../components/ApiErrorAlert";
import { Button } from "../components/Button";
import { Card } from "../components/Card";

export function SearchPage() {
  const access = useWorkspaceAccess();
  const [searchParams, setSearchParams] = useSearchParams();
  const submitted = (searchParams.get("q") ?? "").trim();
  const [draft, setDraft] = useState(submitted);

  const searchEnabled =
    Boolean(access.organizationId) && access.permissionsQuery.isSuccess && submitted.length >= 2;

  const resultsQuery = useQuery({
    queryKey: ["search", access.organizationId, submitted, access.identity],
    queryFn: () => fetchSearchResults(access.organizationId, submitted),
    enabled: searchEnabled,
    retry: false,
  });

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = draft.trim();
    if (trimmed.length >= 2) {
      setSearchParams({ q: trimmed });
    } else {
      setSearchParams({});
    }
  };

  const groups = resultsQuery.data?.groups ?? [];
  const resultCount = groups.reduce((total, group) => total + group.items.length, 0);

  return (
    <>
      <header className="page-header">
        <div>
          <p className="eyebrow">Workspace search</p>
          <h1>Global search</h1>
          <p className="page-lede">
            Search records across the modules you can access. Results stay inside the selected
            organization.
          </p>
        </div>
        <span className="meta-chip">Permission-aware</span>
      </header>

      <Card>
        <div className="card-body">
          <form
            className="filter-row"
            role="search"
            aria-label="Search workspace"
            onSubmit={handleSubmit}
          >
            <div className="field">
              <label htmlFor="global-search-query">Search records</label>
              <input
                id="global-search-query"
                className="input"
                type="search"
                value={draft}
                maxLength={100}
                placeholder="Control code, risk title, DSR code..."
                onChange={(event) => setDraft(event.target.value)}
              />
              <p className="field-hint">Enter at least 2 characters.</p>
            </div>
            <Button type="submit" disabled={draft.trim().length < 2}>
              Search
            </Button>
          </form>
        </div>
      </Card>

      {submitted.length === 1 ? (
        <div className="admin-section">
          <Alert tone="info" title="Search text is too short">
            Enter at least 2 characters to search.
          </Alert>
        </div>
      ) : null}

      {!access.organizationId && access.organizationsQuery.isSuccess ? (
        <div className="admin-section">
          <Alert tone="info" title="No active organizations">
            Your account has no active organization memberships.
          </Alert>
        </div>
      ) : null}

      {access.organizationsQuery.isPending ? (
        <p className="loading-note" role="status">
          Loading organizations...
        </p>
      ) : null}

      {access.organizationsQuery.isError ? (
        <ApiErrorAlert title="Organization access failed" error={access.organizationsQuery.error} />
      ) : null}

      {searchEnabled && resultsQuery.isPending ? (
        <p className="loading-note" role="status">
          Searching...
        </p>
      ) : null}

      {searchEnabled && resultsQuery.isError ? (
        <div className="admin-section">
          <ApiErrorAlert title="Search failed" error={resultsQuery.error} />
        </div>
      ) : null}

      {searchEnabled && resultsQuery.isSuccess ? (
        <section className="admin-section" aria-labelledby="search-results-heading">
          <div className="admin-section-header">
            <div>
              <h2 id="search-results-heading">Search results</h2>
              <p>
                {resultCount === 0
                  ? `No records matched "${submitted}".`
                  : `${resultCount} result(s) for "${submitted}".`}
              </p>
            </div>
          </div>
          {groups.map((group) => (
            <Card key={group.kind} aria-label={`${group.label} results`}>
              <div className="card-header">
                <h3 className="card-title">{group.label}</h3>
              </div>
              <div className="card-body">
                <ul className="detail-list">
                  {group.items.map((item) => (
                    <li key={item.id}>
                      <Link className="text-link" to={item.href}>
                        {item.title}
                      </Link>
                      {item.subtitle ? <p className="meta-text">{item.subtitle}</p> : null}
                    </li>
                  ))}
                </ul>
              </div>
            </Card>
          ))}
        </section>
      ) : null}
    </>
  );
}
