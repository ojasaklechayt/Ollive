import { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api";
import type { MetricsSummary } from "../types";

const WINDOWS = ["1h", "6h", "24h", "7d"] as const;
const GROUP_BYS = ["model", "provider"] as const;
type Window = (typeof WINDOWS)[number];
type GroupBy = (typeof GROUP_BYS)[number];

function StatCard({ label, value, sub }: { label: string; value: string | number; sub?: string }) {
  return (
    <div className="rounded-lg border border-gray-200 bg-white p-4">
      <p className="text-xs font-medium uppercase tracking-wide text-gray-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold text-gray-900">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-gray-400">{sub}</p>}
    </div>
  );
}

function fmt(ms: number | null | undefined) {
  if (ms == null) return "—";
  if (ms >= 1000) return `${(ms / 1000).toFixed(1)}s`;
  return `${ms}ms`;
}

function fmtBucket(iso: string) {
  const d = new Date(iso);
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export default function Dashboard() {
  const [window, setWindow] = useState<Window>("1h");
  const [groupBy, setGroupBy] = useState<GroupBy>("model");
  const [data, setData] = useState<MetricsSummary | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    api.metrics
      .summary(window, groupBy)
      .then(setData)
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  }, [window, groupBy]);

  return (
    <div className="h-full overflow-y-auto bg-gray-50 p-6">
      {/* Controls */}
      <div className="mb-6 flex items-center gap-4">
        <h1 className="text-lg font-bold text-gray-900">Metrics Dashboard</h1>
        <div className="ml-auto flex items-center gap-3">
          <div className="flex rounded-md border border-gray-200 bg-white text-sm overflow-hidden">
            {WINDOWS.map((w) => (
              <button
                key={w}
                onClick={() => setWindow(w)}
                className={`px-3 py-1.5 ${
                  window === w ? "bg-olive-600 text-white" : "text-gray-600 hover:bg-gray-50"
                }`}
              >
                {w}
              </button>
            ))}
          </div>
          <div className="flex rounded-md border border-gray-200 bg-white text-sm overflow-hidden">
            {GROUP_BYS.map((g) => (
              <button
                key={g}
                onClick={() => setGroupBy(g)}
                className={`px-3 py-1.5 ${
                  groupBy === g ? "bg-olive-600 text-white" : "text-gray-600 hover:bg-gray-50"
                }`}
              >
                {g}
              </button>
            ))}
          </div>
        </div>
      </div>

      {error && (
        <div className="mb-4 rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {loading && !data && (
        <p className="text-sm text-gray-400">Loading…</p>
      )}

      {data && (
        <>
          {/* Summary cards */}
          <div className="mb-6 grid grid-cols-2 gap-4 sm:grid-cols-4">
            <StatCard label="Total Requests" value={data.total_requests.toLocaleString()} />
            <StatCard
              label="Error Rate"
              value={`${(data.error_rate * 100).toFixed(1)}%`}
              sub={`${data.error_count} errors`}
            />
            <StatCard
              label="p95 Latency"
              value={fmt(data.p95_latency_ms)}
              sub={`p50: ${fmt(data.p50_latency_ms)} · p99: ${fmt(data.p99_latency_ms)}`}
            />
            <StatCard
              label="p95 TTFT"
              value={fmt(data.p95_ttft_ms)}
              sub={`p50: ${fmt(data.p50_ttft_ms)}`}
            />
          </div>

          <div className="mb-6 grid grid-cols-2 gap-4 sm:grid-cols-2">
            <StatCard
              label="Requests / min"
              value={data.requests_per_min.toFixed(2)}
            />
            <StatCard
              label="Tokens / min"
              value={data.tokens_per_min.toFixed(1)}
            />
          </div>

          {/* Time series */}
          {data.timeseries.length > 0 && (
            <div className="mb-6 rounded-lg border border-gray-200 bg-white p-4">
              <h2 className="mb-4 text-sm font-semibold text-gray-700">Latency &amp; Throughput</h2>
              <ResponsiveContainer width="100%" height={220}>
                <LineChart data={data.timeseries} margin={{ top: 4, right: 16, bottom: 0, left: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
                  <XAxis
                    dataKey="bucket"
                    tickFormatter={fmtBucket}
                    tick={{ fontSize: 11 }}
                    interval="preserveStartEnd"
                  />
                  <YAxis yAxisId="latency" tick={{ fontSize: 11 }} unit="ms" />
                  <YAxis yAxisId="req" orientation="right" tick={{ fontSize: 11 }} />
                  <Tooltip
                    labelFormatter={(v) => new Date(v as string).toLocaleString()}
                    formatter={(v, name) =>
                      name === "p95 Latency (ms)" ? [`${v}ms`, name] : [v, name]
                    }
                  />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Line
                    yAxisId="latency"
                    type="monotone"
                    dataKey="p95_latency_ms"
                    name="p95 Latency (ms)"
                    stroke="#7c8c00"
                    dot={false}
                    strokeWidth={2}
                  />
                  <Line
                    yAxisId="req"
                    type="monotone"
                    dataKey="requests"
                    name="Requests"
                    stroke="#6b7280"
                    dot={false}
                    strokeWidth={1.5}
                    strokeDasharray="4 2"
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* By-group bar */}
          {data.by_group.length > 0 && (
            <div className="mb-6 rounded-lg border border-gray-200 bg-white p-4">
              <h2 className="mb-4 text-sm font-semibold text-gray-700">
                Requests by {data.group_by}
              </h2>
              <ResponsiveContainer width="100%" height={200}>
                <BarChart
                  data={data.by_group}
                  margin={{ top: 4, right: 16, bottom: 0, left: 0 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
                  <XAxis dataKey="group" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="total_requests" name="Total" fill="#7c8c00" radius={[3, 3, 0, 0]} />
                  <Bar dataKey="error_count" name="Errors" fill="#ef4444" radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Recent failures */}
          {data.recent_failures.length > 0 && (
            <div className="rounded-lg border border-gray-200 bg-white p-4">
              <h2 className="mb-3 text-sm font-semibold text-gray-700">Recent Failures</h2>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-gray-100 text-left text-gray-500">
                      <th className="pb-2 pr-4">Time</th>
                      <th className="pb-2 pr-4">Provider</th>
                      <th className="pb-2 pr-4">Model</th>
                      <th className="pb-2 pr-4">Status</th>
                      <th className="pb-2 pr-4">Latency</th>
                      <th className="pb-2">Error</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.recent_failures.map((f) => (
                      <tr key={f.event_id} className="border-b border-gray-50">
                        <td className="py-1.5 pr-4 text-gray-400">
                          {f.started_at ? new Date(f.started_at).toLocaleString() : "—"}
                        </td>
                        <td className="py-1.5 pr-4 font-medium">{f.provider}</td>
                        <td className="py-1.5 pr-4 text-gray-600">{f.model}</td>
                        <td className="py-1.5 pr-4">
                          <span className="rounded-full bg-red-100 px-2 py-0.5 text-red-700">
                            {f.status}
                          </span>
                        </td>
                        <td className="py-1.5 pr-4 text-gray-600">{fmt(f.latency_ms)}</td>
                        <td className="py-1.5 max-w-xs truncate text-gray-500">
                          {f.error_type ?? ""}{f.error_message ? `: ${f.error_message}` : ""}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {data.total_requests === 0 && (
            <div className="rounded-lg border border-dashed border-gray-300 bg-white p-12 text-center text-sm text-gray-400">
              No inference logs in the selected window. Send some chat messages to see data here.
            </div>
          )}
        </>
      )}
    </div>
  );
}
