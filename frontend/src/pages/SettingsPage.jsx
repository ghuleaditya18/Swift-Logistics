import { Card, CardDescription, CardHeader, CardTitle } from '../components/ui'

export function SettingsPage() {
  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-semibold tracking-tight text-navy-900">
          Settings
        </h2>
        <p className="mt-1 text-sm font-normal text-slate-600">
          Workspace preferences and operational configuration for CRM
          management.
        </p>
      </div>

      <Card>
        <CardHeader>
          <div>
            <CardTitle>CRM Workspace Configuration</CardTitle>
            <CardDescription>
              Organization-level CRM settings and operational preferences will
              appear here as additional modules are enabled.
            </CardDescription>
          </div>
        </CardHeader>

        <p className="text-sm font-normal leading-relaxed text-slate-600">
          Access to this section is restricted to Administrators and Managers.
        </p>
      </Card>
    </div>
  )
}
