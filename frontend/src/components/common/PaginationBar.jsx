import { ChevronLeft, ChevronRight } from "lucide-react";
import { getPageNumbers } from "../../utils/formatters";

function PaginationBar({
  total = 0,
  page = 1,
  pageSize = 10,
  totalPages = 1,
  itemLabel = "items",
  loading = false,
  onPageChange,
  pageSizeOptions = null,
  onPageSizeChange = null,
  showPageCount = false,
  navAriaLabel = "Pagination",
}) {
  const safePages = Math.max(1, totalPages);
  const startRecord = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const endRecord = Math.min(page * pageSize, total);
  const pageNumbers = getPageNumbers(page, safePages);

  return (
    <div className="table-pagination">
      <div className="table-pagination__left">
        <p className="table-pagination__summary">
          Showing{" "}
          <strong>
            {startRecord}–{endRecord}
          </strong>{" "}
          of <strong>{total}</strong> {itemLabel}
          {showPageCount && (
            <span className="table-pagination__page-meta">
              {" "}
              · Page {page} of {safePages}
            </span>
          )}
        </p>

        {Array.isArray(pageSizeOptions) &&
          pageSizeOptions.length > 0 &&
          typeof onPageSizeChange === "function" && (
            <label className="table-pagination__rows-label">
              <span>Rows per page:</span>
              <select
                value={pageSize}
                onChange={(event) =>
                  onPageSizeChange(Number(event.target.value))
                }
                aria-label="Rows per page"
                className="table-pagination__rows-select"
              >
                {pageSizeOptions.map((size) => (
                  <option key={size} value={size}>
                    {size}
                  </option>
                ))}
              </select>
            </label>
          )}
      </div>

      <nav aria-label={navAriaLabel} className="table-pagination__nav">
        <button
          type="button"
          disabled={page <= 1 || loading}
          onClick={() => onPageChange(page - 1)}
          aria-label="Previous page"
          className="table-page-btn"
        >
          <ChevronLeft size={14} aria-hidden="true" />
          <span className="hidden sm:inline">Previous</span>
        </button>

        {pageNumbers.map((pageNumber) => {
          const isCurrent = pageNumber === page;

          return (
            <button
              key={pageNumber}
              type="button"
              disabled={loading}
              onClick={() => onPageChange(pageNumber)}
              aria-current={isCurrent ? "page" : undefined}
              className={`table-page-btn ${
                isCurrent ? "table-page-btn--active" : ""
              }`}
            >
              {pageNumber}
            </button>
          );
        })}

        <button
          type="button"
          disabled={page >= safePages || loading}
          onClick={() => onPageChange(page + 1)}
          aria-label="Next page"
          className="table-page-btn"
        >
          <span className="hidden sm:inline">Next</span>
          <ChevronRight size={14} aria-hidden="true" />
        </button>
      </nav>
    </div>
  );
}

export default PaginationBar;
