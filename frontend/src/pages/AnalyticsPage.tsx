import { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { EditorialPageHeader } from "../components/MotionPrimitives";
import { hospitalApi } from "../services/api";
import type { AnalyticsData } from "../types/hospital";

export function AnalyticsPage() {
  const [data, setData] = useState<AnalyticsData | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    hospitalApi
      .getAnalytics()
      .then(setData)
      .finally(() => setLoading(false));
  }, []);

  if (loading || !data) {
    return <div className="surface-card h-80 animate-pulse rounded-2xl" />;
  }

  return (
    <div className="space-y-6">
      <EditorialPageHeader
        kicker="/ 07 — UTILIZATION & REPORTS"
        title="Clinical Analytics"
        meta={`${data.summary.total_schedule_slots} SLOTS TRACKED`}
      />
      {/* Top Summary Strip */}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <div className="surface-card rounded-2xl p-4">
          <div className="text-xs text-[var(--text-muted)]">Total Schedule Slots</div>
          <div className="font-display mt-1 text-2xl font-bold">
            {data.summary.total_schedule_slots}
          </div>
        </div>
        <div className="surface-card rounded-2xl p-4">
          <div className="text-xs text-[var(--text-muted)]">Open Slots</div>
          <div className="font-display mt-1 text-2xl font-bold text-emerald-600 dark:text-emerald-400">
            {data.summary.available_schedule_slots}
          </div>
        </div>
        <div className="surface-card rounded-2xl p-4">
          <div className="text-xs text-[var(--text-muted)]">Booked Slots</div>
          <div className="font-display mt-1 text-2xl font-bold text-amber-600 dark:text-amber-400">
            {data.summary.booked_schedule_slots}
          </div>
        </div>
        <div className="surface-card rounded-2xl p-4">
          <div className="text-xs text-[var(--text-muted)]">Utilization Rate</div>
          <div className="font-display mt-1 text-2xl font-bold">
            {data.summary.total_schedule_slots > 0
              ? `${((data.summary.booked_schedule_slots / data.summary.total_schedule_slots) * 100).toFixed(1)}%`
              : "0%"}
          </div>
        </div>
      </div>

      {/* Charts Grid */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="surface-card rounded-2xl p-5">
          <h2 className="font-display mb-4 text-base font-semibold">
            Department-Wise Doctors &amp; Appointments
          </h2>
          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.department_report}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border-subtle)" />
                <XAxis dataKey="department_name" tick={{ fontSize: 11, fill: "var(--text-muted)" }} />
                <YAxis tick={{ fontSize: 11, fill: "var(--text-muted)" }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "var(--bg-surface)",
                    borderColor: "var(--border-subtle)",
                    borderRadius: "0.75rem",
                  }}
                />
                <Legend />
                <Bar dataKey="doctor_count" name="Doctors" fill="#0d9488" radius={[4, 4, 0, 0]} />
                <Bar dataKey="appointment_count" name="Appointments" fill="#0284c7" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="surface-card rounded-2xl p-5">
          <h2 className="font-display mb-4 text-base font-semibold">
            Daily Appointment Volume
          </h2>
          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.daily_breakdown}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border-subtle)" />
                <XAxis dataKey="date" tick={{ fontSize: 11, fill: "var(--text-muted)" }} />
                <YAxis tick={{ fontSize: 11, fill: "var(--text-muted)" }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "var(--bg-surface)",
                    borderColor: "var(--border-subtle)",
                    borderRadius: "0.75rem",
                  }}
                />
                <Legend />
                <Bar dataKey="booked" name="Booked" fill="#0d9488" radius={[4, 4, 0, 0]} />
                <Bar dataKey="cancelled" name="Cancelled" fill="#e11d48" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      </div>
    </div>
  );
}
