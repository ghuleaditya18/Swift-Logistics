import { LoadingIndicator } from './LoadingIndicator'

export function Table({
  caption,
  columns = [],
  data = [],
  rowKey = 'id',
  loading = false,
  emptyState = null,
  className = '',
}) {
  if (loading && data.length === 0) {
    return (
      <div className="flex items-center justify-center rounded-xl border border-slate-200 bg-white py-14">
        <LoadingIndicator label="Loading records..." />
      </div>
    )
  }

  if (!loading && data.length === 0 && emptyState) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white px-6 py-12 text-center">
        {emptyState}
      </div>
    )
  }

  return (
    <div
      tabIndex={0}
      role="region"
      aria-label={caption || 'Data table'}
      className={`crm-table-wrapper rounded-xl border border-slate-200 bg-white shadow-xs ${className}`}
    >
      <table className="w-full min-w-[680px] text-left text-sm">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead>
          <tr className="border-b border-slate-200 bg-slate-100/80">
            {columns.map((column) => (
              <th
                key={column.key}
                scope="col"
                className={`px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-navy-900 bg-slate-100/80 ${
                  column.headerClassName || ''
                }`}
              >
                {column.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {data.map((row, rowIndex) => {
            const key =
              typeof rowKey === 'function' ? rowKey(row) : row[rowKey] ?? rowIndex
            return (
              <tr
                key={key}
                className="transition-colors hover:bg-slate-50/80"
              >
                {columns.map((column, colIndex) => {
                  const content = column.render
                    ? column.render(row)
                    : row[column.key]
                  if (colIndex === 0) {
                    return (
                      <th
                        key={column.key}
                        scope="row"
                        className={`px-4 py-2.5 text-[13px] font-normal text-slate-900 ${
                          column.cellClassName || ''
                        }`}
                      >
                        {content}
                      </th>
                    )
                  }
                  return (
                    <td
                      key={column.key}
                      className={`px-4 py-2.5 text-[13px] font-normal text-slate-700 ${
                        column.cellClassName || ''
                      }`}
                    >
                      {content}
                    </td>
                  )
                })}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
