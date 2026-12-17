import {
  Package,
  Truck,
  MapPinned,
  ClipboardList,
} from "lucide-react";


const dashboardModules = [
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
    title: "Live Operations",
    description: "Monitor active deliveries and driver locations.",
    icon: MapPinned,
  },
  {
    title: "Reports",
    description: "Review operational reports and delivery performance.",
    icon: ClipboardList,
  },
];


function Dashboard() {

  return (

    <section aria-labelledby="dashboard-heading">

      {/* Page Introduction */}
      <div className="mb-8">

        <p className="mb-2 text-sm font-medium text-[#3144D3]">
          OVERVIEW
        </p>

        <h1
          id="dashboard-heading"
          className="text-2xl font-bold text-[#111A33]"
        >
          Welcome to Swift Logistics
        </h1>

        <p className="mt-2 text-sm text-slate-500">
          Manage your logistics operations from one workspace.
        </p>

      </div>

      {/* Dashboard Modules */}
      <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 xl:grid-cols-4">

        {dashboardModules.map((module) => {

          const Icon = module.icon;

          return (

            <article
              key={module.title}
              className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition-shadow hover:shadow-md"
            >

              <div className="mb-5 inline-flex rounded-lg bg-blue-50 p-3 text-[#3144D3]">

                <Icon size={23} />

              </div>

              <h2 className="text-base font-semibold text-[#111A33]">
                {module.title}
              </h2>

              <p className="mt-2 text-sm leading-6 text-slate-500">
                {module.description}
              </p>

            </article>

          );

        })}

      </div>

      {/* Data Placeholder */}
      <div className="mt-8 rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center">

        <h2 className="text-base font-semibold text-[#111A33]">
          Operational Overview
        </h2>

        <p className="mt-2 text-sm text-slate-500">
          Dashboard statistics will appear here after integration
          with the reporting APIs.
        </p>

      </div>

    </section>

  );

}

export default Dashboard;