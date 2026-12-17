import DataTable from "../../components/common/DataTable";

const users = [
  {
    id: 1,
    name: "Rahul Sharma",
    email: "rahul@example.com",
    role: "ADMIN",
    status: "Active",
  },
  {
    id: 2,
    name: "Priya Patil",
    email: "priya@example.com",
    role: "DISPATCHER",
    status: "Active",
  },
  {
    id: 3,
    name: "Amit Verma",
    email: "amit@example.com",
    role: "DRIVER",
    status: "Inactive",
  },
];

const columns = [
  {
    key: "name",
    label: "Name",
  },
  {
    key: "email",
    label: "Email Address",
  },
  {
    key: "role",
    label: "Role",
  },
  {
    key: "status",
    label: "Status",
    render: (value) => (
      <span
        className={`user-status user-status--${value.toLowerCase()}`}
      >
        {value}
      </span>
    ),
  },
];

function TableTest() {
  return (
    <section style={{ padding: "24px" }}>
      <h2 style={{ marginBottom: "20px" }}>
        DataTable Component Test
      </h2>

      <DataTable
        columns={columns}
        data={users}
        rowKey="id"
      />
    </section>
  );
}

export default TableTest;