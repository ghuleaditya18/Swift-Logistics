import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import DriverDashboard from "./DriverDashboard";
import DriverJobDetails from "./DriverJobDetails";
import { AuthContext } from "../../context/useAuth";
import * as driverJobsApi from "../../api/driverJobs";

const VALID_PNG_BYTES = new Uint8Array([
  0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a,
  0x00, 0x00, 0x00, 0x0d, 0x49, 0x48, 0x44, 0x52,
]);

const VALID_JPEG_BYTES = new Uint8Array([
  0xff, 0xd8, 0xff, 0xe0, 0x00, 0x10, 0x4a, 0x46, 0x49, 0x46,
]);

const SAMPLE_DRIVER = {
  id: "drv-1",
  user_id: "u-drv-1",
  full_name: "Kiran Deshpande",
  phone: "+919822000111",
  email: "kiran@swiftlogistics.com",
  vehicle_no: "MH12AB1234",
  licence_no: "MH1220260001",
  status: "available",
  is_verified: true,
};

const ASSIGNED_JOB = {
  id: "ord-assigned",
  number: "ORD-20261228-0001",
  status: "assigned",
  version: 2,
  customer_name: "Neha Kulkarni",
  customer_phone: "+919876543210",
  pickup_address: "Plot 14, Hinjewadi Phase 2, Pune",
  pickup_lat: 18.59127,
  pickup_lng: 73.73891,
  drop_address: "MG Road Camp, Pune",
  drop_lat: 18.51672,
  drop_lng: 73.87895,
  category: "electronics",
  weight_kg: 4.5,
  description: "Laptop hardware kit",
  instructions: "Call gate security before entry",
  assigned_at: "2026-12-28T06:30:00Z",
  accepted_at: null,
  picked_up_at: null,
  delivered_at: null,
  failed_at: null,
};

const IN_TRANSIT_JOB = {
  ...ASSIGNED_JOB,
  id: "ord-transit",
  number: "ORD-20261228-0002",
  status: "in_transit",
  accepted_at: "2026-12-28T06:35:00Z",
  picked_up_at: "2026-12-28T06:50:00Z",
};

function renderDriverApp(initialPath = "/jobs") {
  return render(
    <AuthContext.Provider
      value={{
        user: {
          id: "u-drv-1",
          email: "kiran@swiftlogistics.com",
          full_name: "Kiran Deshpande",
          role: "driver",
        },
        role: "driver",
        isAuthenticated: true,
        loading: false,
      }}
    >
      <MemoryRouter initialEntries={[initialPath]}>
        <Routes>
          <Route path="/jobs" element={<DriverDashboard />} />
          <Route path="/jobs/:id" element={<DriverJobDetails />} />
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>,
  );
}

describe("DR-3 Driver Phone Screens & DR-4 Proof of Delivery", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders driver profile, assigned job cards, tel: link, empty state, and error recovery", async () => {
    const jobsSpy = vi
      .spyOn(driverJobsApi, "getDriverJobs")
      .mockRejectedValueOnce({
        response: { data: { error: { message: "Network offline" } } },
      })
      .mockResolvedValueOnce({
        driver: SAMPLE_DRIVER,
        items: [ASSIGNED_JOB],
        total: 1,
      })
      .mockResolvedValueOnce({
        driver: SAMPLE_DRIVER,
        items: [],
        total: 0,
      });

    renderDriverApp("/jobs");

    expect(
      await screen.findByText(/Network offline/i),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Retry/i }));

    expect(
      await screen.findByText("Kiran Deshpande"),
    ).toBeInTheDocument();
    expect(screen.getByText(/MH12AB1234/)).toBeInTheDocument();
    expect(screen.getByText("ORD-20261228-0001")).toBeInTheDocument();
    expect(screen.getByText("Neha Kulkarni")).toBeInTheDocument();
    expect(screen.getByText("Plot 14, Hinjewadi Phase 2, Pune")).toBeInTheDocument();
    expect(screen.getByText("MG Road Camp, Pune")).toBeInTheDocument();
    expect(screen.getByText("4.50 kg")).toBeInTheDocument();
    expect(screen.getByText("Call gate security before entry")).toBeInTheDocument();

    const callLink = screen.getByRole("link", { name: /Call Neha Kulkarni/i });
    expect(callLink).toHaveAttribute("href", "tel:%2B919876543210");

    fireEvent.click(
      screen.getByRole("button", { name: /Refresh assigned jobs/i }),
    );
    expect(
      await screen.findByText(/No active jobs assigned right now/i),
    ).toBeInTheDocument();
    expect(jobsSpy).toHaveBeenCalledTimes(3);
  });

  it("supports Accept Job, Start Delivery, Customer Calling, and Pickup/Drop navigation links", async () => {
    vi.spyOn(driverJobsApi, "getDriverJobDetail").mockResolvedValue(ASSIGNED_JOB);
    const acceptSpy = vi
      .spyOn(driverJobsApi, "acceptDriverJob")
      .mockResolvedValue({
        ...ASSIGNED_JOB,
        accepted_at: "2026-12-28T06:35:00Z",
      });
    const startSpy = vi
      .spyOn(driverJobsApi, "startDriverJob")
      .mockResolvedValue({
        ...ASSIGNED_JOB,
        status: "in_transit",
        version: 3,
        accepted_at: "2026-12-28T06:35:00Z",
        picked_up_at: "2026-12-28T06:50:00Z",
      });

    renderDriverApp("/jobs/ord-assigned");

    expect(
      (await screen.findAllByText("ORD-20261228-0001")).length,
    ).toBeGreaterThan(0);

    const callCustomerLink = screen.getByRole("link", {
      name: /Call Customer \(\+919876543210\)/i,
    });
    expect(callCustomerLink).toHaveAttribute("href", "tel:%2B919876543210");

    const pickupNav = screen.getByRole("link", { name: /Navigate to Pickup/i });
    expect(pickupNav).toHaveAttribute("target", "_blank");
    expect(pickupNav.getAttribute("href")).toContain("google.com/maps/dir/");
    expect(pickupNav.getAttribute("href")).toContain("18.59127");

    const dropNav = screen.getByRole("link", {
      name: /Navigate to Drop Location/i,
    });
    expect(dropNav).toHaveAttribute("target", "_blank");
    expect(dropNav.getAttribute("href")).toContain("18.51672");

    // Mark as Delivered & Report Delivery Failure are hidden when assigned
    expect(
      screen.queryByRole("button", { name: /Mark as Delivered/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Report Delivery Failure/i }),
    ).not.toBeInTheDocument();

    // Accept Job
    fireEvent.click(screen.getByRole("button", { name: /Accept Job/i }));
    await waitFor(() => {
      expect(acceptSpy).toHaveBeenCalledWith("ord-assigned", {
        expected_version: 2,
      });
    });
    expect(
      await screen.findByText(/Job accepted\. Ready to start delivery when picked up\./i),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Accept Job/i }),
    ).not.toBeInTheDocument();

    // Start Delivery -> switches actions immediately to Delivered & Failure
    fireEvent.click(screen.getByRole("button", { name: /Start Delivery/i }));
    await waitFor(() => {
      expect(startSpy).toHaveBeenCalledWith("ord-assigned", {
        expected_version: 2,
      });
    });
    expect(
      await screen.findByRole("button", { name: /Mark as Delivered/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Report Delivery Failure/i }),
    ).toBeInTheDocument();
  });

  it("validates release reason and submits Release Job to return to job list", async () => {
    vi.spyOn(driverJobsApi, "getDriverJobDetail").mockResolvedValue(ASSIGNED_JOB);
    vi.spyOn(driverJobsApi, "getDriverJobs").mockResolvedValue({
      driver: SAMPLE_DRIVER,
      items: [],
      total: 0,
    });
    const releaseSpy = vi
      .spyOn(driverJobsApi, "releaseDriverJob")
      .mockResolvedValue({ ...ASSIGNED_JOB, status: "pending" });

    renderDriverApp("/jobs/ord-assigned");

    fireEvent.click(await screen.findByRole("button", { name: /Release Job/i }));
    const dialog = await screen.findByRole("dialog");

    fireEvent.click(within(dialog).getByRole("button", { name: /Confirm Release/i }));
    expect(
      await within(dialog).findByText(/Please enter a reason for releasing this job\./i),
    ).toBeInTheDocument();
    expect(releaseSpy).not.toHaveBeenCalled();

    fireEvent.change(within(dialog).getByLabelText(/Release Reason/i), {
      target: { value: "Vehicle breakdown near Wakad" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: /Confirm Release/i }));

    await waitFor(() => {
      expect(releaseSpy).toHaveBeenCalledWith("ord-assigned", {
        reason: "Vehicle breakdown near Wakad",
        expected_version: 2,
      });
    });
    expect(await screen.findByText(/My Jobs/i)).toBeInTheDocument();
  });

  it("validates failure reason and submits Report Delivery Failure", async () => {
    vi.spyOn(driverJobsApi, "getDriverJobDetail").mockResolvedValue(IN_TRANSIT_JOB);
    vi.spyOn(driverJobsApi, "getDriverJobs").mockResolvedValue({
      driver: SAMPLE_DRIVER,
      items: [],
      total: 0,
    });
    const failSpy = vi
      .spyOn(driverJobsApi, "failDriverJob")
      .mockResolvedValue({ ...IN_TRANSIT_JOB, status: "failed" });

    renderDriverApp("/jobs/ord-transit");

    fireEvent.click(
      await screen.findByRole("button", { name: /Report Delivery Failure/i }),
    );
    const dialog = await screen.findByRole("dialog");

    fireEvent.click(within(dialog).getByRole("button", { name: /Confirm Failure/i }));
    expect(
      await within(dialog).findByText(/Please enter a reason for delivery failure\./i),
    ).toBeInTheDocument();

    fireEvent.change(within(dialog).getByLabelText(/Failure Reason/i), {
      target: { value: "Customer phone unreachable at drop address" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: /Confirm Failure/i }));

    await waitFor(() => {
      expect(failSpy).toHaveBeenCalledWith("ord-transit", {
        reason: "Customer phone unreachable at drop address",
        expected_version: 2,
      });
    });
    expect(await screen.findByText(/My Jobs/i)).toBeInTheDocument();
  });

  it("validates receiver name, file type/size/signature spoofing, photo preview/replace/remove, and photo submission errors", async () => {
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:proof-preview");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});

    vi.spyOn(driverJobsApi, "getDriverJobDetail").mockResolvedValue(IN_TRANSIT_JOB);
    const deliverSpy = vi
      .spyOn(driverJobsApi, "deliverDriverJob")
      .mockRejectedValueOnce({
        response: {
          status: 409,
          data: { error: { message: "Order was modified by another request." } },
        },
      })
      .mockResolvedValueOnce({
        ...IN_TRANSIT_JOB,
        status: "delivered",
        invoice_number: "INV-20261228-0009",
      });

    renderDriverApp("/jobs/ord-transit");

    fireEvent.click(
      await screen.findByRole("button", { name: /Mark as Delivered/i }),
    );
    const dialog = await screen.findByRole("dialog");

    // 1. Missing receiver name & missing proof blocked
    fireEvent.click(
      within(dialog).getByRole("button", { name: /Confirm Delivery/i }),
    );
    expect(
      await within(dialog).findByText(/Receiver name is required/i),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText(/Upload a delivery photograph/i),
    ).toBeInTheDocument();
    expect(deliverSpy).not.toHaveBeenCalled();

    // 2. Reject oversized (> 5 MB) file
    const fileInput = dialog.querySelector("#pod-photo-input");
    const bigFile = new File(["x"], "huge.jpg", { type: "image/jpeg" });
    Object.defineProperty(bigFile, "size", { value: 6 * 1024 * 1024 });
    fireEvent.change(fileInput, { target: { files: [bigFile] } });
    expect(
      await within(dialog).findByText(/5 MB or smaller/i),
    ).toBeInTheDocument();

    // 3. Reject unsupported extension (.webp)
    const webpFile = new File(["RIFF"], "bad.webp", { type: "image/webp" });
    fireEvent.change(fileInput, { target: { files: [webpFile] } });
    expect(
      await within(dialog).findByText(/Only JPEG, JPG, and PNG images/i),
    ).toBeInTheDocument();

    // 4. Reject spoofed .png content without PNG magic bytes
    const spoofedPng = new File(["not-a-real-png"], "fake.png", {
      type: "image/png",
    });
    fireEvent.change(fileInput, { target: { files: [spoofedPng] } });
    expect(
      await within(dialog).findByText(/File content must be a valid JPEG or PNG/i),
    ).toBeInTheDocument();

    // 5. Upload valid JPEG, verify preview, Remove, then upload valid PNG
    const validJpeg = new File([VALID_JPEG_BYTES], "handover.jpg", {
      type: "image/jpeg",
    });
    fireEvent.change(fileInput, { target: { files: [validJpeg] } });
    expect(
      await within(dialog).findByAltText(/Selected delivery photograph preview/i),
    ).toHaveAttribute("src", "blob:proof-preview");
    expect(within(dialog).getByText(/handover\.jpg/i)).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: /Remove/i }));
    expect(
      within(dialog).queryByAltText(/Selected delivery photograph preview/i),
    ).not.toBeInTheDocument();

    const validPng = new File([VALID_PNG_BYTES], "doorstep.png", {
      type: "image/png",
    });
    fireEvent.change(fileInput, { target: { files: [validPng] } });
    await within(dialog).findByAltText(/Selected delivery photograph preview/i);

    fireEvent.change(within(dialog).getByLabelText(/Receiver Name/i), {
      target: { value: "  Suresh Menon  " },
    });

    // 6. API error displays cleanly in dialog
    fireEvent.click(
      within(dialog).getByRole("button", { name: /Confirm Delivery/i }),
    );
    expect(
      await within(dialog).findByText(/Order was modified by another request/i),
    ).toBeInTheDocument();

    // 7. Retry delivery succeeds with trimmed receiver_name & invoice message
    fireEvent.click(
      within(dialog).getByRole("button", { name: /Confirm Delivery/i }),
    );

    await waitFor(() => {
      expect(deliverSpy).toHaveBeenCalledTimes(2);
    });
    const sentForm = deliverSpy.mock.calls[1][1];
    expect(sentForm).toBeInstanceOf(FormData);
    expect(sentForm.get("receiver_name")).toBe("Suresh Menon");
    expect(sentForm.get("proof_type")).toBe("photo");
    expect(sentForm.get("proof_file")).toBeInstanceOf(File);

    expect(
      await screen.findByText(/Delivery completed for ORD-20261228-0002 · Invoice INV-20261228-0009 generated/i),
    ).toBeInTheDocument();
  });

  it("supports drawn signature pad capture, clearing, empty rejection, and signature POD submission", async () => {
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:sig-preview");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});

    const mockCtx = {
      setTransform: vi.fn(),
      fillRect: vi.fn(),
      beginPath: vi.fn(),
      arc: vi.fn(),
      fill: vi.fn(),
      moveTo: vi.fn(),
      lineTo: vi.fn(),
      stroke: vi.fn(),
      fillStyle: "#ffffff",
      strokeStyle: "#111A33",
      lineWidth: 2,
      lineCap: "round",
      lineJoin: "round",
    };
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(mockCtx);
    vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((cb) => {
      cb(new Blob([VALID_PNG_BYTES], { type: "image/png" }));
    });

    vi.spyOn(driverJobsApi, "getDriverJobDetail").mockResolvedValue(IN_TRANSIT_JOB);
    const deliverSpy = vi
      .spyOn(driverJobsApi, "deliverDriverJob")
      .mockResolvedValue({
        ...IN_TRANSIT_JOB,
        status: "delivered",
        invoice_number: "INV-20261228-0010",
      });

    renderDriverApp("/jobs/ord-transit");

    fireEvent.click(
      await screen.findByRole("button", { name: /Mark as Delivered/i }),
    );
    const dialog = await screen.findByRole("dialog");

    fireEvent.change(within(dialog).getByLabelText(/Receiver Name/i), {
      target: { value: "Ananya Joshi" },
    });
    fireEvent.click(
      within(dialog).getByRole("tab", { name: /Drawn Signature/i }),
    );

    // Reject saving empty signature
    fireEvent.click(
      within(dialog).getByRole("button", { name: /Save Signature/i }),
    );
    expect(
      await within(dialog).findByText(/Draw the receiver's signature before saving\./i),
    ).toBeInTheDocument();

    // Draw stroke -> Clear -> Draw stroke -> Save
    const canvas = within(dialog).getByLabelText("Signature canvas");
    fireEvent.pointerDown(canvas, { pointerId: 1, clientX: 20, clientY: 30 });
    fireEvent.pointerMove(canvas, { pointerId: 1, clientX: 80, clientY: 60 });
    fireEvent.pointerUp(canvas, { pointerId: 1, clientX: 80, clientY: 60 });

    fireEvent.click(
      within(dialog).getByRole("button", { name: /Clear Signature/i }),
    );
    fireEvent.click(
      within(dialog).getByRole("button", { name: /Save Signature/i }),
    );
    expect(
      await within(dialog).findByText(/Draw the receiver's signature before saving\./i),
    ).toBeInTheDocument();

    // Draw again and save valid signature PNG
    fireEvent.pointerDown(canvas, { pointerId: 2, clientX: 25, clientY: 35 });
    fireEvent.pointerMove(canvas, { pointerId: 2, clientX: 95, clientY: 75 });
    fireEvent.pointerUp(canvas, { pointerId: 2, clientX: 95, clientY: 75 });
    fireEvent.click(
      within(dialog).getByRole("button", { name: /Save Signature/i }),
    );

    expect(
      await within(dialog).findByAltText(/Saved receiver signature preview/i),
    ).toHaveAttribute("src", "blob:sig-preview");

    fireEvent.click(
      within(dialog).getByRole("button", { name: /Confirm Delivery/i }),
    );

    await waitFor(() => {
      expect(deliverSpy).toHaveBeenCalledTimes(1);
    });
    const sentForm = deliverSpy.mock.calls[0][1];
    expect(sentForm.get("receiver_name")).toBe("Ananya Joshi");
    expect(sentForm.get("proof_type")).toBe("signature");
    expect(sentForm.get("proof_file")).toBeInstanceOf(File);
    expect(sentForm.get("proof_file").name).toBe("signature.png");
  });
});
