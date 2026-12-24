import { ArrowRight, Clock, User } from "lucide-react";

import { formatDateTime, formatFieldLabel } from "../../utils/formatters";
import { STATUS_BADGE_STYLES } from "./orderStatusUtils";

function StatusPill({ status }) {
  return (
    <span
      className={`inline-flex whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-semibold ${
        STATUS_BADGE_STYLES[status] ||
        "border-slate-200 bg-slate-100 text-slate-600"
      }`}
    >
      {formatFieldLabel(status)}
    </span>
  );
}

function OrderTimeline({
  events = [],
  emptyMessage = "No status history events recorded for this order yet.",
}) {
  if (!events || events.length === 0) {
    return (
      <p className="py-6 text-center text-xs text-slate-500">{emptyMessage}</p>
    );
  }

  return (
    <ol
      aria-label="Order status timeline"
      className="relative space-y-4 border-l-2 border-slate-200 pl-4"
    >
      {events.map((ev) => (
        <li key={ev.id} className="relative">
          <span
            aria-hidden="true"
            className="absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-white bg-[#3144D3] ring-2 ring-[#EEF1FF]"
          />

          <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                {ev.old_status ? (
                  <>
                    <StatusPill status={ev.old_status} />
                    <ArrowRight
                      size={12}
                      className="text-slate-400"
                      aria-hidden="true"
                    />
                    <StatusPill status={ev.new_status} />
                  </>
                ) : (
                  <StatusPill status={ev.new_status} />
                )}
              </div>

              <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
                <Clock size={11} aria-hidden="true" />
                {formatDateTime(ev.event_at, { includeSeconds: true })}
              </span>
            </div>

            {ev.reason && (
              <p className="mt-2 text-xs text-[#111A33]">{ev.reason}</p>
            )}

            <p className="mt-1.5 inline-flex items-center gap-1 text-[11px] text-slate-500">
              <User size={11} aria-hidden="true" />
              <span>
                {ev.actor_full_name
                  ? `${ev.actor_full_name} (${ev.actor_email || "Staff"})`
                  : ev.actor_email || "System"}
                {ev.actor_role
                  ? ` (${formatFieldLabel(ev.actor_role)})`
                  : ""}
              </span>
            </p>
          </div>
        </li>
      ))}
    </ol>
  );
}

export default OrderTimeline;
