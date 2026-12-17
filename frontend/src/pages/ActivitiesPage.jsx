import { Card, CardDescription, CardHeader, CardTitle } from '../components/ui'

export function ActivitiesPage() {
  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
          Activities
        </h2>
        <p className="mt-1 text-sm font-normal text-slate-600">
          Track customer calls, emails, follow-ups, and operational notes.
        </p>
      </div>

      <Card>
        <CardHeader>
          <div>
            <CardTitle>Activities & Follow-Ups</CardTitle>
            <CardDescription>
              Activity timeline and interaction logging endpoints will be
              connected in the next development phase.
            </CardDescription>
          </div>
        </CardHeader>

        <p className="text-sm font-normal leading-relaxed text-slate-600">
          Activity records are provisioned in the backend database and ready for
          API integration.
        </p>
      </Card>
    </div>
  )
}
