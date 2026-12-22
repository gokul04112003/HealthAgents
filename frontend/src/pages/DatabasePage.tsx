import { useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, Database, RefreshCw, Search, ShieldCheck, Table2 } from "lucide-react";
import { EditorialPageHeader } from "../components/MotionPrimitives";
import { useAuth } from "../hooks/useAuth";
import { hospitalApi } from "../services/api";

interface TableMeta {
  table_name: string;
  row_count: number;
  columns: { name: string; type: string; pk: boolean }[];
}

export function DatabasePage() {
  const { session, openAuthModal } = useAuth();
  const [tables, setTables] = useState<TableMeta[]>([]);
  const [selectedTable, setSelectedTable] = useState<string>("");
  const [columns, setColumns] = useState<string[]>([]);
  const [rows, setRows] = useState<Record<string, unknown>[]>([]);
  const [totalRows, setTotalRows] = useState(0);
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const [loadingTables, setLoadingTables] = useState(false);
  const [loadingRows, setLoadingRows] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const limit = 100;

  const loadTables = async () => {
    if (session?.role !== "staff") return;
    setLoadingTables(true);
    setError(null);
    try {
      const list = await hospitalApi.getDatabaseTables();
      setTables(list);
      if (list.length > 0 && (!selectedTable || !list.some((t) => t.table_name === selectedTable))) {
        setSelectedTable(list[0].table_name);
        setOffset(0);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load database tables");
    } finally {
      setLoadingTables(false);
    }
  };

  const loadRows = async (tableName: string, nextOffset: number) => {
    if (session?.role !== "staff" || !tableName) return;
    setLoadingRows(true);
    setError(null);
    try {
      const data = await hospitalApi.getDatabaseTableRows(tableName, limit, nextOffset);
      setColumns(data.columns);
      setRows(data.rows);
      setTotalRows(data.total_rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load table rows");
    } finally {
      setLoadingRows(false);
    }
  };

  useEffect(() => {
    void loadTables();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.role]);

  useEffect(() => {
    if (selectedTable) {
      void loadRows(selectedTable, offset);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedTable, offset, session?.role]);

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((row) =>
      columns.some((col) => {
        const val = row[col];
        return val !== null && val !== undefined && String(val).toLowerCase().includes(q);
      })
    );
  }, [rows, columns, search]);

  if (session?.role !== "staff") {
    return (
      <div className="surface-card mx-auto max-w-lg p-8 text-center">
        <div className="mx-auto flex h-12 w-12 items-center justify-center bg-[var(--volt)] text-[var(--volt-ink)]">
          <ShieldCheck className="h-6 w-6" />
        </div>
        <h2 className="font-display mt-4 text-lg font-bold uppercase tracking-tight">
          Staff Access Required for Database Viewer
        </h2>
        <p className="mt-2 text-sm text-[var(--text-secondary)]">
          Sign in as Hospital Staff to browse SQLite tables, inspect records, and audit live hospital data.
        </p>
        <button
          type="button"
          onClick={openAuthModal}
          className="volt-btn mt-5 px-5 py-2.5 font-mono-id text-xs font-bold uppercase tracking-wider"
        >
          Staff Sign In
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <EditorialPageHeader
          kicker="/ SQLITE HOSPITAL.DB"
          title="Database Viewer"
          meta={`${tables.length} Tables`}
        />
        <button
          type="button"
          onClick={() => {
            void loadTables();
            if (selectedTable) void loadRows(selectedTable, offset);
          }}
          className="inline-flex items-center gap-1.5 border border-[var(--border-subtle)] px-3.5 py-2 font-mono-id text-xs uppercase tracking-wider text-[var(--text-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--text-primary)]"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loadingTables || loadingRows ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="border border-rose-500/40 bg-rose-500/10 p-3 font-mono-id text-xs text-rose-400">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Table List */}
        <aside className="surface-card p-4 lg:col-span-3">
          <div className="mb-3 flex items-center gap-2 border-b border-[var(--border-subtle)] pb-2.5 font-mono-id text-[11px] uppercase tracking-wider text-[var(--volt-text)]">
            <Database className="h-3.5 w-3.5" />
            <span>Tables ({tables.length})</span>
          </div>
          <ul className="space-y-1">
            {tables.map((t) => {
              const active = t.table_name === selectedTable;
              return (
                <li key={t.table_name}>
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedTable(t.table_name);
                      setOffset(0);
                      setSearch("");
                    }}
                    className={`flex w-full items-center justify-between border px-3 py-2 text-left font-mono-id text-xs transition ${
                      active
                        ? "border-[var(--volt-text)] bg-[var(--volt)]/12 text-[var(--volt-text)]"
                        : "border-transparent text-[var(--text-secondary)] hover:border-[var(--border-subtle)] hover:text-[var(--text-primary)]"
                    }`}
                  >
                    <span className="flex items-center gap-2 truncate">
                      <Table2 className="h-3.5 w-3.5 shrink-0" />
                      <span className="truncate">{t.table_name}</span>
                    </span>
                    <span className="ml-2 shrink-0 text-[10px] text-[var(--text-muted)]">
                      {t.row_count}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </aside>

        {/* Table Rows */}
        <section className="surface-card p-4 lg:col-span-9">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
            <div>
              <div className="font-mono-id text-xs font-bold uppercase tracking-wider text-[var(--text-primary)]">
                {selectedTable || "Select a table"}
              </div>
              <div className="font-mono-id text-[10px] text-[var(--text-muted)]">
                Showing {filteredRows.length} of {totalRows} total rows (offset {offset})
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--text-muted)]" />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Filter loaded rows..."
                  className="border border-[var(--border-subtle)] bg-[var(--bg-canvas)] py-1.5 pl-8 pr-3 font-mono-id text-xs outline-none focus:border-[var(--volt-text)]"
                />
              </div>

              <button
                type="button"
                disabled={offset === 0 || loadingRows}
                onClick={() => setOffset((prev) => Math.max(0, prev - limit))}
                className="inline-flex items-center gap-1 border border-[var(--border-subtle)] px-2.5 py-1.5 font-mono-id text-[11px] disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                Prev
              </button>
              <button
                type="button"
                disabled={offset + limit >= totalRows || loadingRows}
                onClick={() => setOffset((prev) => prev + limit)}
                className="inline-flex items-center gap-1 border border-[var(--border-subtle)] px-2.5 py-1.5 font-mono-id text-[11px] disabled:opacity-40"
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          {loadingRows ? (
            <div className="h-48 animate-pulse border border-[var(--border-subtle)] bg-[var(--bg-elevated)]/50" />
          ) : filteredRows.length === 0 ? (
            <div className="border border-[var(--border-subtle)] bg-[var(--bg-elevated)]/40 p-6 text-center font-mono-id text-xs text-[var(--text-muted)]">
              No matching rows in {selectedTable}.
            </div>
          ) : (
            <div className="max-h-[600px] overflow-auto border border-[var(--border-subtle)]">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] font-mono-id text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                  <tr>
                    {columns.map((col) => (
                      <th key={col} className="whitespace-nowrap px-3 py-2.5">
                        {col}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)]">
                  {filteredRows.map((row, idx) => (
                    <tr key={idx} className="hover:bg-[var(--bg-elevated)]/40">
                      {columns.map((col) => {
                        const val = row[col];
                        return (
                          <td
                            key={col}
                            className="max-w-xs truncate whitespace-nowrap px-3 py-2 font-mono-id text-[11px] text-[var(--text-secondary)]"
                            title={val === null || val === undefined ? "NULL" : String(val)}
                          >
                            {val === null || val === undefined ? (
                              <span className="text-[var(--text-muted)]/60">NULL</span>
                            ) : (
                              String(val)
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
