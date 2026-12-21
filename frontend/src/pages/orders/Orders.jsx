import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Plus, ChevronLeft, ChevronRight, RefreshCw } from "lucide-react";

import DataTable from "../../components/common/DataTable";
import Button from "../../components/common/Button";
import { getOrders } from "../../api/orders";
import {
  formatDateTime,
  formatFieldLabel,
  getErrorMessage,
  getPageNumbers,
} from "../../utils/formatters";

const PAGE_SIZE = 10;

function StatusBadge({ status }) {
  const styles = {
    pending: "border-amber-200 bg-amber-50 text-amber-700",
    assigned: "border-blue-200 bg-blue-50 text-[#3144D3]",
    in_transit: "border-indigo-200 bg-indigo-50 text-indigo-700",
    delivered: "border-emerald-200 bg-emerald-50 text-emerald-700",
    failed: "border-red-200 bg-red-50 text-red-700",
    cancelled: "border-slate-200 bg-slate-100 text-slate-600",
  };

  const label = formatFieldLabel(status || "pending");
  return (
    <span
      className={`inline-flex whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
        styles[status] || "border-slate-200 bg-slate-100 text-slate-600"
      }`}
    >
      {label}
    </span>
  );
}

function Orders() {
  const navigate = useNavigate();
  const location = useLocation();
  const [createdOrder, setCreatedOrder] = useState(
    () => location.state?.createdOrder || null,
  );

  const [orders, setOrders] = useState([]);
  const [total, setTotal] = useState(0);
  const [pages, setPages] = useState(1);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let isCurrent = true;

    const loadOrders = async () => {
      try {
        setError("");
        const data = await getOrders({ page, page_size: PAGE_SIZE });
        if (!isCurrent) return;
        setOrders(data.items || []);
        setTotal(data.total || 0);
        setPages(Math.max(1, data.pages || 1));
      } catch (err) {
        if (!isCurrent) return;
        setError(getErrorMessage(err, "Unable to load orders."));
      } finally {
        if (isCurrent) {
          setLoading(false);
        }
      }
    };

    loadOrders();

    return () => {
      isCurrent = false;
    };
  }, [page, reloadKey]);

  const columns = [
    {
      key: "number",
      label: "Order #",
      width: "17%",
      render: (value) => (
        <span className="whitespace-nowrap font-semibold text-[#111A33]">
          {value}
        </span>
      ),
    },
    {
      key: "customer_name",
      label: "Customer",
      width: "21%",
      render: (value, row) => (
        <div className="min-w-0">
          <span className="block truncate font-medium text-[#111A33]">
            {value}
          </span>
          <span className="block text-[11px] text-slate-500">
            {row.customer_phone}
          </span>
        </div>
      ),
    },
    {
      key: "route",
      label: "Route",
      width: "24%",
      render: (_, row) => (
        <span
          title={`${row.pickup_address} -> ${row.drop_address}`}
          className="block max-w-[230px] truncate text-xs text-slate-600"
        >
          {row.pickup_address} → {row.drop_address}
        </span>
      ),
    },
    {
      key: "category",
      label: "Parcel",
      width: "12%",
      render: (value, row) => (
        <span className="whitespace-nowrap text-xs text-slate-600">
          {formatFieldLabel(value)} · {Number(row.weight_kg).toFixed(1)} kg
        </span>
      ),
    },
    {
      key: "total",
      label: "Price",
      width: "10%",
      render: (value) => (
        <span className="whitespace-nowrap font-semibold text-[#111A33]">
          ₹{Number(value).toFixed(2)}
        </span>
      ),
    },
    {
      key: "status",
      label: "Status",
      width: "10%",
      render: (value) => <StatusBadge status={value} />,
    },
    {
      key: "created_at",
      label: "Created",
      width: "16%",
      render: (value) => (
        <span className="whitespace-nowrap text-xs text-slate-500">
          {formatDateTime(value)}
        </span>
      ),
    },
  ];

  const startRecord = total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const endRecord = Math.min(page * PAGE_SIZE, total);
  const pageNumbers = getPageNumbers(page, pages);

  return (
    <div className="w-full space-y-3 px-4 py-3 lg:px-7 lg:py-3.5">
      {/* TOP BAR */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="min-w-0 flex-1 text-[13px] leading-snug text-slate-500 sm:text-sm">
          Create and monitor customer delivery orders.
        </p>

        <div className="flex items-center gap-2">
          <Button
            variant="secondary"
            size="small"
            disabled={loading}
            onClick={() => {
              setLoading(true);
              setReloadKey((k) => k + 1);
            }}
            aria-label="Refresh orders"
          >
            <RefreshCw
              size={14}
              aria-hidden="true"
              className={loading ? "animate-spin" : ""}
            />
            Refresh
          </Button>

          <Button size="small" onClick={() => navigate("/orders/new")}>
            <Plus size={15} aria-hidden="true" />
            New Order
          </Button>
        </div>
      </div>

      {createdOrder && (
        <div
          role="status"
          className="flex items-center justify-between gap-3 rounded-lg border border-green-200 bg-green-50 px-3.5 py-2.5 text-xs font-medium text-green-800"
        >
          <span>
            Order <strong>{createdOrder.number}</strong> created cleanly
            (Tracking code: <code>{createdOrder.tracking_code}</code>, Price:{" "}
            <strong>₹{Number(createdOrder.total).toFixed(2)}</strong>).
          </span>
          <button
            type="button"
            onClick={() => setCreatedOrder(null)}
            className="font-bold"
            aria-label="Dismiss order confirmation"
          >
            ×
          </button>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2 text-xs font-medium text-red-700"
        >
          {error}
        </div>
      )}

      <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs">
        {/* Mobile Order Cards (< 768px) */}
        <div className="md:hidden" aria-busy={loading}>
          {loading ? (
            <div className="data-table__state" role="status" aria-live="polite">
              <span className="data-table__spinner" aria-hidden="true" />
              <span>Loading data...</span>
            </div>
          ) : orders.length === 0 ? (
            <div className="data-table__state px-4 text-center">
              <span className="data-table__empty-title">No orders found.</span>
            </div>
          ) : (
            <div className="divide-y divide-slate-200">
              {orders.map((order) => (
                <article key={order.id} className="space-y-2 p-3.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-[13px] font-bold text-[#111A33]">
                        {order.number}
                      </p>
                      <p className="text-xs font-medium text-slate-700">
                        {order.customer_name} · {order.customer_phone}
                      </p>
                    </div>
                    <StatusBadge status={order.status} />
                  </div>

                  <p className="text-xs text-slate-600">
                    {order.pickup_address} → {order.drop_address}
                  </p>

                  <div className="flex items-center justify-between text-xs text-slate-500">
                    <span>
                      {formatFieldLabel(order.category)} ·{" "}
                      {Number(order.weight_kg).toFixed(1)} kg
                    </span>
                    <span className="font-bold text-[#111A33]">
                      ₹{Number(order.total).toFixed(2)}
                    </span>
                  </div>
                </article>
              ))}
            </div>
          )}
        </div>

        {/* Desktop & Tablet Table */}
        <div className="hidden md:block">
          <DataTable
            columns={columns}
            data={orders}
            loading={loading}
            compact
            emptyMessage="No orders found."
            className="rounded-none! border-0!"
          />
        </div>

        {/* PAGINATION */}
        <div className="flex flex-col items-center justify-between gap-2.5 border-t border-slate-200 px-3.5 py-3 sm:flex-row sm:px-4 sm:py-2.5">
          <p className="text-center text-xs text-slate-500 sm:text-left">
            Showing{" "}
            <span className="font-semibold text-[#111A33]">
              {startRecord}–{endRecord}
            </span>{" "}
            of <span className="font-semibold text-[#111A33]">{total}</span>{" "}
            orders
          </p>

          <div className="flex flex-wrap items-center justify-center gap-1.5">
            <button
              type="button"
              disabled={page <= 1 || loading}
              onClick={() => setPage((p) => p - 1)}
              className="flex h-9 items-center gap-1 rounded-lg border border-slate-200 px-2.5 text-xs font-medium text-slate-600 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40 sm:h-7 sm:rounded-md sm:px-2"
              aria-label="Previous page"
            >
              <ChevronLeft size={14} />
              <span className="hidden sm:inline">Previous</span>
            </button>

            {pageNumbers.map((pageNumber) => (
              <button
                key={pageNumber}
                type="button"
                disabled={loading}
                onClick={() => setPage(pageNumber)}
                aria-current={pageNumber === page ? "page" : undefined}
                className={`flex h-9 min-w-[36px] items-center justify-center rounded-lg border px-2 text-xs font-semibold transition sm:h-7 sm:min-w-[28px] sm:rounded-md ${
                  pageNumber === page
                    ? "border-[#3144D3] bg-[#3144D3] text-white"
                    : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                }`}
              >
                {pageNumber}
              </button>
            ))}

            <button
              type="button"
              disabled={page >= pages || loading}
              onClick={() => setPage((p) => p + 1)}
              className="flex h-9 items-center gap-1 rounded-lg border border-slate-200 px-2.5 text-xs font-medium text-slate-600 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40 sm:h-7 sm:rounded-md sm:px-2"
              aria-label="Next page"
            >
              <span className="hidden sm:inline">Next</span>
              <ChevronRight size={14} />
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}

export default Orders;
