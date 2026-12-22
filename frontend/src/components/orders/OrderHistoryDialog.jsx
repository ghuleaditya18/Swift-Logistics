import { useEffect, useState } from "react";
import { ArrowRight, Clock, User } from "lucide-react";

import Dialog from "../common/Dialog";
import Button from "../common/Button";
import { getOrderEvents } from "../../api/orders";
import {
  formatDateTime,
  formatFieldLabel,
  getErrorMessage,
} from "../../utils/formatters";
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

function OrderHistoryDialog({ open, order, onClose }) {
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(Boolean(open && order?.id));
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open || !order?.id) return undefined;

    let active = true;
    const loadEvents = async () => {
      try {
        const data = await getOrderEvents(order.id);
        if (!active) return;
        setEvents(data?.items || []);
      } catch (err) {
        if (!active) return;
        setError(getErrorMessage(err, "Unable to load order status history."));
      } finally {
        if (active) setLoading(false);
      }
    };

    loadEvents();

    return () => {
      active = false;
    };
  }, [open, order?.id]);

  if (!order) return null;

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Order Status History"
      description={`${order.number} · ${order.customer_name}`}
      size="medium"
      footer={
        <Button type="button" variant="secondary" onClick={onClose}>
          Close
        </Button>
      }
    >
      {loading ? (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center justify-center gap-2 py-8 text-xs text-slate-600"
        >
          <span className="data-table__spinner" aria-hidden="true" />
          <span>Loading status history...</span>
        </div>
      ) : error ? (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700"
        >
          {error}
        </div>
      ) : events.length === 0 ? (
        <p className="py-6 text-center text-xs text-slate-500">
          No status history events recorded for this order yet.
        </p>
      ) : (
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
      )}
    </Dialog>
  );
}

export default OrderHistoryDialog;
