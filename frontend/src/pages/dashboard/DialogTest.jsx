import { useState } from "react";

import Dialog from "../../components/common/Dialog";
import Button from "../../components/common/Button";

function DialogTest() {
  const [open, setOpen] = useState(false);

  return (
    <section style={{ padding: "32px" }}>

      <h2>Dialog Component Test</h2>

      <p style={{ margin: "12px 0 20px", color: "#64748b" }}>
        Test the reusable Swift Logistics dialog component.
      </p>

      <Button onClick={() => setOpen(true)}>
        Open Dialog
      </Button>

      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title="Add New User"
        description="Enter the user's details to create an account."
        size="medium"
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => setOpen(false)}
            >
              Cancel
            </Button>

            <Button
              onClick={() => setOpen(false)}
            >
              Save User
            </Button>
          </>
        }
      >
        <p style={{ fontSize: "13px", color: "#64748b" }}>
          This is a test of the reusable dialog component.
          The actual user form will be integrated in the Users screen.
        </p>
      </Dialog>

    </section>
  );
}

export default DialogTest;