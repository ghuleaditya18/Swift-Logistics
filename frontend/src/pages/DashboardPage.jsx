import {
  Activity,
  Database,
  Package,
  Truck,
} from "lucide-react";

const modules = [
  {
    title: "Order Management",
    description: "Manage customer orders and delivery workflows.",
    icon: Package,
  },
  {
    title: "Driver Management",
    description: "Manage drivers and delivery assignments.",
    icon: Truck,
  },
  {
    title: "Database",
    description: "PostgreSQL database infrastructure.",
    icon: Database,
  },
  {
    title: "System Status",
    description: "Application infrastructure and service monitoring.",
    icon: Activity,
  },
];

function DashboardPage() {
  return (
    <main className="min-h-screen bg-slate-50">
      <header className="bg-[#3144D3] px-6 py-5 text-white shadow-sm">
        <div className="mx-auto max-w-7xl">
          <h1 className="text-2xl font-bold">Swift Logistics</h1>
          <p className="mt-1 text-sm text-blue-100">
            Order Management System
          </p>
        </div>
      </header>

      <section className="mx-auto max-w-7xl px-6 py-12">
        <div className="mb-8">
          <h2 className="text-3xl font-bold text-[#111A33]">
            Welcome to Swift Logistics
          </h2>
          <p className="mt-2 text-slate-500">
            Your centralized logistics management workspace.
          </p>
        </div>

        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {modules.map((module) => {
            const Icon = module.icon;

            return (
              <article
                key={module.title}
                className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm"
              >
                <div className="mb-5 inline-flex rounded-lg bg-blue-50 p-3 text-[#3144D3]">
                  <Icon size={24} />
                </div>

                <h3 className="text-lg font-semibold text-[#111A33]">
                  {module.title}
                </h3>

                <p className="mt-2 text-sm leading-6 text-slate-500">
                  {module.description}
                </p>
              </article>
            );
          })}
        </div>

        <div className="mt-8 rounded-xl border border-amber-200 bg-amber-50 p-5">
          <p className="font-medium text-[#111A33]">
            Development foundation
          </p>
          <p className="mt-1 text-sm text-slate-600">
            The application foundation is being prepared for the
            implementation of the OMS modules.
          </p>
        </div>
      </section>
    </main>
  );
}

export default DashboardPage;