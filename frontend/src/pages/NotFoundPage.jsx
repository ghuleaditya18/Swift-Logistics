import { FileQuestion } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Button, Card } from '../components/ui'

export function NotFoundPage() {
  return (
    <div className="flex min-h-dvh items-center justify-center bg-slate-50 px-4">
      <Card className="w-full max-w-md text-center" padding="p-8">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-navy-900/10 text-navy-900">
          <FileQuestion className="h-6 w-6" aria-hidden="true" />
        </div>
        <h1 className="mt-4 text-xl font-bold text-navy-900">Page Not Found</h1>
        <p className="mt-2 text-sm text-slate-600">
          The CRM page you requested could not be found.
        </p>
        <div className="mt-6 flex justify-center">
          <Link to="/dashboard">
            <Button variant="primary">Go to Dashboard</Button>
          </Link>
        </div>
      </Card>
    </div>
  )
}
