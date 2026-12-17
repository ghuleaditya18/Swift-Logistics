export function Card({ children, className = '', padding = 'p-5' }) {
  return (
    <section
      className={`rounded-xl border border-slate-200 bg-white shadow-xs ${padding} ${className}`}
    >
      {children}
    </section>
  )
}

export function CardHeader({ children, className = '' }) {
  return (
    <div
      className={`flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-4 mb-4 ${className}`}
    >
      {children}
    </div>
  )
}

export function CardTitle({ children, className = '' }) {
  return (
    <h3 className={`text-[15px] font-semibold text-navy-900 ${className}`}>
      {children}
    </h3>
  )
}

export function CardDescription({ children, className = '' }) {
  return (
    <p className={`mt-1 text-[13px] font-normal text-slate-500 ${className}`}>
      {children}
    </p>
  )
}
