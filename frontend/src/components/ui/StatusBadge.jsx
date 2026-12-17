import {
  CheckCircle2,
  Lock,
  Shield,
  ShieldAlert,
  UserCheck,
  XCircle,
} from 'lucide-react'

const BADGE_STYLES = {
  active: {
    classes: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    icon: CheckCircle2,
  },
  inactive: {
    classes: 'bg-slate-100 text-slate-700 border-slate-300',
    icon: XCircle,
  },
  locked: {
    classes: 'bg-red-50 text-red-700 border-red-200',
    icon: Lock,
  },
  admin: {
    classes: 'bg-navy-900/10 text-navy-900 border-navy-900/20',
    icon: ShieldAlert,
  },
  manager: {
    classes: 'bg-orange-50 text-orange-700 border-orange-200',
    icon: Shield,
  },
  agent: {
    classes: 'bg-sky-50 text-sky-700 border-sky-200',
    icon: UserCheck,
  },
}

export function StatusBadge({ variant = 'active', label, className = '' }) {
  const config = BADGE_STYLES[variant] || BADGE_STYLES.active
  const Icon = config.icon

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${config.classes} ${className}`}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{label}</span>
    </span>
  )
}
