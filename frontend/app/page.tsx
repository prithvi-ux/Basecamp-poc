"use client";

import { useEffect, useMemo, useState } from "react";
import { createClient } from "@/lib/supabase/client";

type CardEntry = {
  title: string;
  url: string | null;
  status: string | null;
  updated_at?: string;
  hours?: number;
};

type Group = {
  resource: string;
  project: string;
  number_of_cards: number;
  total_hours?: number;
  cards: CardEntry[];
};

type FlatRow = CardEntry & { resource: string; project: string };

type SyncRun = {
  status: "running" | "success" | "error";
  started_at: string;
  finished_at: string | null;
  projects_synced: number;
  cards_synced: number;
  comments_synced: number;
  time_entries_synced: number;
  error: string | null;
};

type Tab = "status" | "daily";
type SortKey = "resource" | "project" | "title" | "status" | "updated_at" | "hours";
type SortDir = "asc" | "desc";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:5000";

function yesterday(): string {
  const d = new Date();
  d.setDate(d.getDate() - 1);
  return d.toISOString().slice(0, 10);
}

function timeAgo(iso: string): string {
  const seconds = Math.floor((Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return "just now";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

function statusColor(status: string | null): string {
  const s = (status ?? "").toLowerCase();
  if (/(done|production|complete|resolved|delivered)/.test(s))
    return "bg-emerald-400/15 text-emerald-300 ring-1 ring-inset ring-emerald-400/30";
  if (/(progress|testing|review|qa)/.test(s))
    return "bg-cyan-400/15 text-cyan-300 ring-1 ring-inset ring-cyan-400/30";
  if (/(bug|hold|blocked|not now)/.test(s))
    return "bg-rose-400/15 text-rose-300 ring-1 ring-inset ring-rose-400/30";
  if (/(backlog|triage|ready|todo)/.test(s))
    return "bg-fuchsia-400/15 text-fuchsia-300 ring-1 ring-inset ring-fuchsia-400/30";
  return "bg-zinc-400/15 text-zinc-300 ring-1 ring-inset ring-zinc-400/30";
}

function SortArrow({ active, dir }: { active: boolean; dir: SortDir }) {
  if (!active) return <span className="ml-1 text-zinc-600">↕</span>;
  return (
    <span className="ml-1 text-fuchsia-400">{dir === "asc" ? "↑" : "↓"}</span>
  );
}

function StatCard({
  label,
  value,
  gradient,
}: {
  label: string;
  value: string | number;
  gradient: string;
}) {
  return (
    <div className="relative overflow-hidden rounded-2xl border border-white/10 bg-white/[0.03] p-5 backdrop-blur">
      <div
        className={`absolute -right-6 -top-6 h-24 w-24 rounded-full opacity-30 blur-2xl ${gradient}`}
      />
      <p className="text-xs font-medium uppercase tracking-wider text-zinc-400">
        {label}
      </p>
      <p className="mt-2 text-3xl font-bold text-zinc-50">{value}</p>
    </div>
  );
}

export default function Home() {
  const [tab, setTab] = useState<Tab>("status");
  const [statusGroups, setStatusGroups] = useState<Group[] | null>(null);
  const [dailyGroups, setDailyGroups] = useState<Group[] | null>(null);
  const [date, setDate] = useState(yesterday());
  const [error, setError] = useState<string | null>(null);
  const [userEmail, setUserEmail] = useState<string | null>(null);
  const [syncStatus, setSyncStatus] = useState<SyncRun | null>(null);
  const [syncing, setSyncing] = useState(false);

  const [resourceFilter, setResourceFilter] = useState("all");
  const [projectFilter, setProjectFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [sortKey, setSortKey] = useState<SortKey>("updated_at");
  const [sortDir, setSortDir] = useState<SortDir>("desc");

  async function authedFetch(path: string, options: RequestInit = {}) {
    const supabase = createClient();
    const {
      data: { session },
    } = await supabase.auth.getSession();
    return fetch(`${API_BASE}${path}`, {
      ...options,
      headers: {
        ...options.headers,
        ...(session ? { Authorization: `Bearer ${session.access_token}` } : {}),
      },
    });
  }

  async function signOut() {
    const supabase = createClient();
    await supabase.auth.signOut();
    window.location.href = "/login";
  }

  async function loadStatusReport() {
    setError(null);
    try {
      const res = await authedFetch(`/reports/resource-status`);
      if (!res.ok) throw new Error(`API returned ${res.status}`);
      const body = await res.json();
      setStatusGroups(body.data);
    } catch (err) {
      setError(String(err));
    }
  }

  async function loadDailyReport() {
    setError(null);
    try {
      const res = await authedFetch(`/reports/daily-work?date=${date}`);
      if (!res.ok) throw new Error(`API returned ${res.status}`);
      const body = await res.json();
      setDailyGroups(body.data);
    } catch (err) {
      setError(String(err));
    }
  }

  async function loadSyncStatus() {
    try {
      const res = await authedFetch(`/sync/status`);
      if (!res.ok) return;
      const body = await res.json();
      setSyncStatus(body.latest);
    } catch {
      // status widget is non-critical -- fail silently
    }
  }

  async function runSync() {
    setSyncing(true);
    try {
      const res = await authedFetch(`/sync/run`, { method: "POST" });
      if (!res.ok) throw new Error(`Sync failed: ${res.status}`);
      await Promise.all([loadSyncStatus(), loadStatusReport(), tab === "daily" ? loadDailyReport() : Promise.resolve()]);
    } catch (err) {
      setError(String(err));
    } finally {
      setSyncing(false);
    }
  }

  useEffect(() => {
    const supabase = createClient();
    supabase.auth.getUser().then(({ data }) => setUserEmail(data.user?.email ?? null));
  }, []);

  useEffect(() => {
    loadStatusReport();
    loadSyncStatus();
  }, []);

  useEffect(() => {
    if (tab !== "daily") return;
    loadDailyReport();
  }, [tab, date]);

  function switchTab(next: Tab) {
    setTab(next);
    setResourceFilter("all");
    setProjectFilter("all");
    setSearch("");
    setSortKey(next === "daily" ? "hours" : "updated_at");
    setSortDir("desc");
  }

  const groups = tab === "status" ? statusGroups : dailyGroups;

  const rows: FlatRow[] = useMemo(() => {
    if (!groups) return [];
    return groups.flatMap((g) =>
      g.cards.map((c) => ({ ...c, resource: g.resource, project: g.project }))
    );
  }, [groups]);

  const resources = useMemo(
    () => Array.from(new Set(rows.map((r) => r.resource))).sort(),
    [rows]
  );
  const projects = useMemo(
    () => Array.from(new Set(rows.map((r) => r.project))).sort(),
    [rows]
  );

  const filtered = rows.filter((r) => {
    if (resourceFilter !== "all" && r.resource !== resourceFilter) return false;
    if (projectFilter !== "all" && r.project !== projectFilter) return false;
    if (search && !r.title.toLowerCase().includes(search.toLowerCase())) return false;
    return true;
  });

  const sorted = [...filtered].sort((a, b) => {
    let av: string | number = a[sortKey] ?? "";
    let bv: string | number = b[sortKey] ?? "";
    if (sortKey === "updated_at") {
      av = a.updated_at ? new Date(a.updated_at).getTime() : 0;
      bv = b.updated_at ? new Date(b.updated_at).getTime() : 0;
    } else if (sortKey === "hours") {
      av = a.hours ?? 0;
      bv = b.hours ?? 0;
    } else if (typeof av === "string") {
      av = av.toLowerCase();
      bv = (bv as string).toLowerCase();
    }
    if (av < bv) return sortDir === "asc" ? -1 : 1;
    if (av > bv) return sortDir === "asc" ? 1 : -1;
    return 0;
  });

  function toggleSort(key: SortKey) {
    if (key === sortKey) {
      setSortDir(sortDir === "asc" ? "desc" : "asc");
    } else {
      setSortKey(key);
      setSortDir(key === "updated_at" || key === "hours" ? "desc" : "asc");
    }
  }

  const totalResources = resources.length;
  const totalProjects = projects.length;
  const totalHours = groups?.reduce((sum, g) => sum + (g.total_hours ?? 0), 0) ?? 0;

  const header = (key: SortKey, label: string) => (
    <th
      onClick={() => toggleSort(key)}
      className="cursor-pointer select-none whitespace-nowrap px-4 py-3 font-semibold text-zinc-200 transition-colors hover:text-fuchsia-300"
    >
      {label}
      <SortArrow active={sortKey === key} dir={sortDir} />
    </th>
  );

  if (error) {
    return (
      <div className="flex min-h-screen items-center justify-center p-8">
        <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-6 py-4 text-rose-300">
          <p className="font-semibold">Failed to load report</p>
          <p className="mt-1 text-sm text-rose-400">{error}</p>
          <p className="mt-2 text-xs text-zinc-500">
            Is the Flask backend running at {API_BASE}?
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen">
      <main className="mx-auto max-w-7xl px-6 py-10">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="bg-gradient-to-r from-fuchsia-400 via-pink-300 to-cyan-300 bg-clip-text text-4xl font-extrabold tracking-tight text-transparent">
              Basecamp Pulse
            </h1>
            <p className="mt-1 text-sm text-zinc-400">
              {tab === "status"
                ? "Every open card, by resource and project."
                : "Consolidated work log for a single day."}
            </p>
          </div>

          <div className="flex gap-1 rounded-full border border-white/10 bg-white/[0.03] p-1">
            <button
              onClick={() => switchTab("status")}
              className={`rounded-full px-4 py-1.5 text-sm font-medium transition-all ${
                tab === "status"
                  ? "bg-gradient-to-r from-fuchsia-500 to-cyan-500 text-white shadow-lg shadow-fuchsia-500/20"
                  : "text-zinc-400 hover:text-zinc-100"
              }`}
            >
              Current Status
            </button>
            <button
              onClick={() => switchTab("daily")}
              className={`rounded-full px-4 py-1.5 text-sm font-medium transition-all ${
                tab === "daily"
                  ? "bg-gradient-to-r from-fuchsia-500 to-cyan-500 text-white shadow-lg shadow-fuchsia-500/20"
                  : "text-zinc-400 hover:text-zinc-100"
              }`}
            >
              Daily Work Report
            </button>
          </div>

          <div className="flex items-center gap-3 text-sm text-zinc-400">
            {userEmail && <span>{userEmail}</span>}
            <button
              onClick={signOut}
              className="rounded-lg border border-white/10 px-3 py-1.5 transition hover:border-rose-400/40 hover:text-rose-300"
            >
              Sign out
            </button>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-3 rounded-xl border border-white/10 bg-white/[0.02] px-4 py-2.5 text-sm">
          {syncStatus ? (
            <span className="text-zinc-400">
              {syncStatus.status === "error" ? (
                <span className="text-rose-400">Last sync failed {timeAgo(syncStatus.started_at)}</span>
              ) : syncStatus.status === "running" ? (
                <span className="text-cyan-300">Sync in progress…</span>
              ) : (
                <>
                  Last synced <span className="text-zinc-200">{timeAgo(syncStatus.started_at)}</span>
                  {" · "}
                  {syncStatus.cards_synced} cards, {syncStatus.comments_synced} new comments, {syncStatus.time_entries_synced} time entries
                </>
              )}
            </span>
          ) : (
            <span className="text-zinc-500">No sync recorded yet</span>
          )}
          <button
            onClick={runSync}
            disabled={syncing}
            className="ml-auto rounded-lg bg-gradient-to-r from-fuchsia-500 to-cyan-500 px-3 py-1.5 text-xs font-semibold text-white shadow-md shadow-fuchsia-500/20 transition hover:opacity-90 disabled:opacity-50"
          >
            {syncing ? "Syncing…" : "Sync Now"}
          </button>
        </div>

        <div className="mt-6 grid grid-cols-2 gap-4 sm:grid-cols-4">
          <StatCard
            label={tab === "status" ? "Open Cards" : "Entries"}
            value={rows.length}
            gradient="bg-fuchsia-500"
          />
          <StatCard label="Resources" value={totalResources} gradient="bg-cyan-500" />
          <StatCard label="Projects" value={totalProjects} gradient="bg-orange-500" />
          {tab === "daily" ? (
            <StatCard
              label="Hours Logged"
              value={totalHours.toFixed(1)}
              gradient="bg-emerald-500"
            />
          ) : (
            <StatCard label="Showing" value={`${sorted.length}/${rows.length}`} gradient="bg-violet-500" />
          )}
        </div>

        <div className="mt-6 flex flex-wrap items-center gap-3">
          <select
            value={resourceFilter}
            onChange={(e) => setResourceFilter(e.target.value)}
            className="rounded-lg border border-white/10 bg-white/[0.04] px-3 py-2 text-sm text-zinc-100 outline-none transition focus:border-fuchsia-400/50 focus:ring-2 focus:ring-fuchsia-400/20"
          >
            <option value="all">All resources</option>
            {resources.map((r) => (
              <option key={r} value={r} className="bg-zinc-900">
                {r}
              </option>
            ))}
          </select>

          <select
            value={projectFilter}
            onChange={(e) => setProjectFilter(e.target.value)}
            className="rounded-lg border border-white/10 bg-white/[0.04] px-3 py-2 text-sm text-zinc-100 outline-none transition focus:border-fuchsia-400/50 focus:ring-2 focus:ring-fuchsia-400/20"
          >
            <option value="all">All projects</option>
            {projects.map((p) => (
              <option key={p} value={p} className="bg-zinc-900">
                {p}
              </option>
            ))}
          </select>

          <input
            type="text"
            placeholder="Search card name…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="min-w-[220px] flex-1 rounded-lg border border-white/10 bg-white/[0.04] px-3 py-2 text-sm text-zinc-100 outline-none transition placeholder:text-zinc-500 focus:border-fuchsia-400/50 focus:ring-2 focus:ring-fuchsia-400/20"
          />

          {tab === "daily" && (
            <input
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
              className="rounded-lg border border-white/10 bg-white/[0.04] px-3 py-2 text-sm text-zinc-100 outline-none transition focus:border-fuchsia-400/50 focus:ring-2 focus:ring-fuchsia-400/20"
            />
          )}
        </div>

        <div className="mt-6 overflow-hidden rounded-2xl border border-white/10 bg-white/[0.02] backdrop-blur">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-white/10 bg-white/[0.03]">
                <tr>
                  {header("resource", "Resource")}
                  {header("project", "Project")}
                  {header("title", "Card Name")}
                  {header("status", "Status")}
                  {tab === "daily"
                    ? header("hours", "Hours")
                    : header("updated_at", "Last Updated")}
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {sorted.map((r, i) => (
                  <tr
                    key={`${r.resource}-${r.project}-${r.url ?? r.title}-${i}`}
                    className="transition-colors hover:bg-white/[0.04]"
                  >
                    <td className="px-4 py-3 font-medium text-zinc-100">{r.resource}</td>
                    <td className="px-4 py-3 text-zinc-400">{r.project}</td>
                    <td className="px-4 py-3">
                      {r.url ? (
                        <a
                          href={r.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-cyan-300 decoration-cyan-300/40 hover:underline"
                        >
                          {r.title}
                        </a>
                      ) : (
                        <span className="text-zinc-300">{r.title}</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${statusColor(r.status)}`}>
                        {r.status ?? "—"}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-zinc-400">
                      {tab === "daily"
                        ? `${r.hours?.toFixed(1)}h`
                        : r.updated_at
                        ? new Date(r.updated_at).toLocaleDateString()
                        : "—"}
                    </td>
                  </tr>
                ))}
                {groups !== null && sorted.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-4 py-10 text-center text-zinc-500">
                      {tab === "daily"
                        ? `No time logged on ${date}.`
                        : "No cards match these filters."}
                    </td>
                  </tr>
                )}
                {groups === null && (
                  <tr>
                    <td colSpan={5} className="px-4 py-10 text-center text-zinc-500">
                      Loading…
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </main>
    </div>
  );
}
