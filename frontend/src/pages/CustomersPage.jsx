import { Card, CardDescription, CardHeader, CardTitle } from '../components/ui'

export function CustomersPage() {
  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
          Customers
        </h2>
        <p className="mt-1 text-sm font-normal text-slate-600">
          Manage customer accounts, contacts, and logistics relationships.
        </p>
      </div>

      <Card>
        <CardHeader>
          <div>
            <CardTitle>Customers Directory</CardTitle>
            <CardDescription>
              Customer listing, search, and account profile endpoints will be
              connected in the next development phase.
            </CardDescription>
          </div>
        </CardHeader>

        <p className="text-sm font-normal leading-relaxed text-slate-600">
          Customer database records are provisioned and ready for API
          integration.
        </p>
      </Card>
    </div>
  )
}
