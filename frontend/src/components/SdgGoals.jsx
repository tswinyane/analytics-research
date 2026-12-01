import { useEffect, useRef, useState } from "react";
import DataTable from "./DataTable";
import LoadingSpinner from "./LoadingSpinner";
import { fetchSdgOverview, fetchSdgPublications } from "../api/client";

const PAGE_SIZE = 10;

// The 17 UN Sustainable Development Goals as coloured tiles with publication counts.
// Clicking a goal opens a window listing its publications (newest first, paginated).
export default function SdgGoals({ publicationYears = [] }) {
  const [overview, setOverview] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedGoal, setSelectedGoal] = useState(null);
  const [publications, setPublications] = useState({ rows: [], total: 0, page: 1, total_pages: 1 });
  const [publicationsLoading, setPublicationsLoading] = useState(false);
  const [page, setPage] = useState(1);
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const requestRef = useRef(0);
  const yearsKey = (publicationYears ?? []).join(",");

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    fetchSdgOverview({ publicationYears })
      .then((payload) => {
        if (!cancelled) setOverview(payload);
      })
      .catch((requestError) => {
        if (!cancelled) setError(requestError.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [yearsKey]);

  useEffect(() => {
    const timeoutId = window.setTimeout(() => setSearch(searchInput.trim()), 350);
    return () => window.clearTimeout(timeoutId);
  }, [searchInput]);

  useEffect(() => {
    setPage(1);
  }, [search]);

  useEffect(() => {
    if (!selectedGoal) return;
    const requestId = requestRef.current + 1;
    requestRef.current = requestId;
    setPublicationsLoading(true);
    fetchSdgPublications(selectedGoal.goal, { page, pageSize: PAGE_SIZE, search, publicationYears })
      .then((payload) => {
        if (requestRef.current === requestId) setPublications(payload);
      })
      .catch((requestError) => {
        if (requestRef.current === requestId) {
          setPublications({ rows: [], total: 0, page: 1, total_pages: 1, error: requestError.message });
        }
      })
      .finally(() => {
        if (requestRef.current === requestId) setPublicationsLoading(false);
      });
  }, [selectedGoal, page, search, yearsKey]);

  useEffect(() => {
    if (!selectedGoal) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape") setSelectedGoal(null);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [selectedGoal]);

  const openGoal = (goal) => {
    setSelectedGoal(goal);
    setPage(1);
    setSearchInput("");
    setSearch("");
    setPublications({ rows: [], total: 0, page: 1, total_pages: 1 });
  };

  const goals = overview?.goals ?? [];

  return (
    <section className="panel sdg-panel">
      <div className="panel-header">
        <div>
          <h2>Sustainable Development Goals</h2>
          {overview ? (
            <p className="sdg-subtitle">
              {overview.publications_with_sdg.toLocaleString()} of {overview.total_publications.toLocaleString()}{" "}
              publications relate to at least one goal
              {(publicationYears ?? []).length ? ` (${publicationYears.join(", ")})` : ""}. Click a goal to see its
              publications.
            </p>
          ) : null}
        </div>
      </div>
      {loading && !overview ? (
        <LoadingSpinner label="Loading SDGs..." />
      ) : error ? (
        <p className="empty-state">Could not load the SDGs: {error}</p>
      ) : (
        <div className="sdg-grid">
          {goals.map((goal) => (
            <button
              type="button"
              className="sdg-tile"
              key={`sdg-${goal.goal}`}
              style={{ "--sdg-color": goal.color }}
              onClick={() => openGoal(goal)}
              aria-label={`SDG ${goal.goal}: ${goal.title}, ${goal.publication_count} publications`}
            >
              <span className="sdg-tile-number">{goal.goal}</span>
              <span className="sdg-tile-title">{goal.title}</span>
              <span className="sdg-tile-count">
                <strong>{goal.publication_count.toLocaleString()}</strong>
                <span>publication{goal.publication_count === 1 ? "" : "s"}</span>
              </span>
            </button>
          ))}
        </div>
      )}

      {selectedGoal ? (
        <div className="modal-backdrop" role="presentation" onClick={() => setSelectedGoal(null)}>
          <section
            className="modal-panel modal-panel-wide sdg-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="sdg-modal-title"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="sdg-modal-header" style={{ "--sdg-color": selectedGoal.color }}>
              <span className="sdg-modal-number">{selectedGoal.goal}</span>
              <div>
                <h2 id="sdg-modal-title">
                  SDG {selectedGoal.goal}: {selectedGoal.title}
                </h2>
                <p>
                  {publicationsLoading && !publications.total
                    ? "Loading publications..."
                    : `${publications.total.toLocaleString()} publication${publications.total === 1 ? "" : "s"}${
                        search ? ` matching "${search}"` : ""
                      }`}
                </p>
              </div>
              <button className="icon-button" type="button" aria-label="Close" onClick={() => setSelectedGoal(null)}>
                x
              </button>
            </div>
            <label className="filter-field sdg-search">
              <span>Publication title</span>
              <input
                type="search"
                value={searchInput}
                onChange={(event) => setSearchInput(event.target.value)}
                placeholder="Search publication title"
              />
            </label>
            <DataTable
              title="Publications"
              rows={publications.rows}
              loading={publicationsLoading}
              columns={[
                {
                  key: "title",
                  label: "Title",
                  render: (row) =>
                    row.uri ? (
                      <a className="publication-link" href={row.uri} target="_blank" rel="noreferrer">
                        {row.title}
                      </a>
                    ) : (
                      row.title
                    ),
                },
                { key: "year", label: "Year" },
                { key: "journal", label: "Journal", render: (row) => row.journal || "Not available" },
                {
                  key: "authors",
                  label: "Authors",
                  render: (row) => {
                    const names = row.authors ?? [];
                    if (!names.length) return "Not available";
                    const extra = (row.author_count ?? names.length) - names.length;
                    return `${names.join("; ")}${extra > 0 ? ` +${extra} more` : ""}`;
                  },
                },
                { key: "citations", label: "Citations" },
              ]}
            />
            {publications.total_pages > 1 ? (
              <div className="pagination-row">
                <button
                  className="secondary-button"
                  type="button"
                  disabled={publicationsLoading || page <= 1}
                  onClick={() => setPage((current) => Math.max(current - 1, 1))}
                >
                  Previous
                </button>
                <span>
                  Page {publications.page.toLocaleString()} of {publications.total_pages.toLocaleString()}
                </span>
                <button
                  className="secondary-button"
                  type="button"
                  disabled={publicationsLoading || page >= publications.total_pages}
                  onClick={() => setPage((current) => Math.min(current + 1, publications.total_pages))}
                >
                  Next
                </button>
              </div>
            ) : null}
          </section>
        </div>
      ) : null}
    </section>
  );
}
