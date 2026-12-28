function getCellValue(row, column) {
  if (typeof column.accessor === "function") {
    return column.accessor(row);
  }

  if (typeof column.accessor === "string") {
    return column.accessor
      .split(".")
      .reduce((value, key) => value?.[key], row);
  }

  return row[column.key];
}

function DataTable({
  columns = [],
  data = [],
  loading = false,
  emptyMessage = "No records found.",
  rowKey = "id",
  compact = false,
  autoWidth = false,
  className = "",
}) {
  const getRowKey = (row, index) => {
    if (typeof rowKey === "function") {
      return rowKey(row, index);
    }

    return row?.[rowKey] ?? index;
  };

  return (
    <div
      aria-busy={loading}
      className={`data-table-wrapper ${
        compact ? "data-table-wrapper--compact" : ""
      } ${autoWidth ? "data-table-wrapper--auto" : ""} ${className}`}
    >

      <div className="data-table-scroll">

        <table className="data-table">

          {/* Table Header */}
          <thead>
            <tr>
              {columns.map((column) => (
                <th
                  key={column.key}
                  className={column.headerClassName || ""}
                  style={{ width: column.width }}
                  scope="col"
                >
                  {column.label}
                </th>
              ))}
            </tr>
          </thead>

          {/* Table Body */}
          <tbody>

            {/* Loading State */}
            {loading ? (
              <tr>
                <td colSpan={Math.max(columns.length, 1)}>
                  <div className="data-table__state" role="status" aria-live="polite">
                    <span className="data-table__spinner" aria-hidden="true" />
                    <span>Loading data...</span>
                  </div>
                </td>
              </tr>
            ) : data.length === 0 ? (

              /* Empty State */
              <tr>
                <td colSpan={Math.max(columns.length, 1)}>
                  <div className="data-table__state">
                    <span className="data-table__empty-title">
                      {emptyMessage}
                    </span>
                  </div>
                </td>
              </tr>

            ) : (

              /* Data Rows */
              data.map((row, rowIndex) => (
                <tr key={getRowKey(row, rowIndex)}>

                  {columns.map((column) => {
                    const value = getCellValue(row, column);

                    return (
                      <td
                        key={column.key}
                        className={column.cellClassName || ""}
                      >
                        {column.render
                          ? column.render(value, row, rowIndex)
                          : value ?? "—"}
                      </td>
                    );
                  })}

                </tr>
              ))

            )}

          </tbody>

        </table>

      </div>

    </div>
  );
}

export default DataTable;