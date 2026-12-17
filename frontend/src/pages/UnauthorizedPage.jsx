import { ShieldOff } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Button, Card } from '../components/ui'

export function UnauthorizedPage() {
  return (
    <Card className="mx-auto max-w-lg text-center" padding="p-8">
      <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-red-100 text-red-600">
        <ShieldOff className="h-6 w-6" aria-hidden="true" />
      </div>
      <h2 className="mt-4 text-xl font-semibold text-navy-900">Access Denied</h2>
      <p className="mt-2 text-sm text-slate-600">
        Your current role does not have permission to view this page. Contact an
        administrator if you require elevated access.
      </p>
      <div className="mt-6 flex justify-center">
        <Link to="/dashboard">
          <Button variant="primary">Return to Dashboard</Button>
        </Link>
      </div>
    </Card>
  )
}
