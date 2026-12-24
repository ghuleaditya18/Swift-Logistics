import { useEffect, useState } from "react";

import Dialog from "../common/Dialog";
import Button from "../common/Button";
import OrderTimeline from "./OrderTimeline";
import { getOrderEvents } from "../../api/orders";
import { getErrorMessage } from "../../utils/formatters";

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
      ) : (
        <OrderTimeline events={events} />
      )}
    </Dialog>
  );
}

export default OrderHistoryDialog;
