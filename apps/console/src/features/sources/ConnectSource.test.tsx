import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../../api/client";
import { ConnectSource } from "./ConnectSource";

const profile = (overrides: Record<string, unknown> = {}) => ({
  source_id: "sales",
  source_revision: "rev-1",
  fields: { time: { data_type: "datetime", nullable: false }, value: { data_type: "number", nullable: false } },
  proposed_mapping: {
    event_time: "time",
    value: "value",
    available_at: { constant: "2026-10-23" },
    revision: { constant: "1" },
    series_id: { constant: "sales" },
    frequency: { constant: "1d" },
    timezone: { constant: "UTC" },
    calendar: { constant: "gregorian" },
    missing_values: { constant: [""] },
  },
  unresolved: [],
  assumptions: ["Field types describe a sample of at most 100 rows."],
  sample_rows: [{ time: "2026-10-23", value: 3 }],
  ...overrides,
});

const completeMapping = {
  event_time: "time",
  value: "value",
  available_at: { constant: "2026-10-23" },
  revision: { constant: "1" },
  series_id: { constant: "sales" },
  unit: { constant: "count" },
  frequency: { constant: "1d" },
  timezone: { constant: "UTC" },
  calendar: { constant: "gregorian" },
  missing_values: { constant: [""] },
};

describe("ConnectSource", () => {
  it("previews a local Parquet path with the existing column mapping", async () => {
    const client = {
      inspectSource: vi.fn().mockResolvedValue(profile()),
      previewSource: vi.fn().mockRejectedValueOnce(new ApiError(422, "source_unavailable", { reason: "parquet_extra_required" })).mockResolvedValue(profile()),
      saveSource: vi.fn(),
    };
    render(<ConnectSource client={client} sourceId="sales" />);
    await screen.findByText("Profile ready.");
    fireEvent.change(screen.getByLabelText("Source type"), { target: { value: "parquet" } });
    expect(screen.getByLabelText("Path or URL")).toHaveAccessibleDescription(/sales\.parquet/);
    fireEvent.click(screen.getByLabelText("Parquet null as a missing value"));
    fireEvent.change(screen.getByLabelText("Path or URL"), { target: { value: "/data/sales.parquet" } });
    fireEvent.click(screen.getByRole("button", { name: "Analyze source" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Install forecast-anything[parquet]");
    fireEvent.click(screen.getByRole("button", { name: "Analyze source" }));
    await screen.findByRole("status");
    expect(client.previewSource).toHaveBeenCalledWith(expect.objectContaining({
      kind: "parquet", location: "/data/sales.parquet",
      mapping: { ...profile().proposed_mapping, missing_values: { constant: ["", null] } },
    }));
  });

  it("previews and registers Google Sheets without credentials and passes the header row", async () => {
    const user = userEvent.setup();
    const client = {
      inspectSource: vi.fn().mockRejectedValueOnce(new Error("source_not_found")).mockResolvedValue(profile()),
      previewSource: vi.fn().mockResolvedValue(profile()),
      saveSource: vi.fn().mockResolvedValue({ source_id: "sales", kind: "google_sheets", profile: profile() }),
    };
    render(<ConnectSource client={client} sourceId="sales" />);
    await user.selectOptions(screen.getByLabelText("Source type"), "google_sheets");
    expect(screen.getByLabelText("Path or URL")).toHaveAccessibleDescription(/spreadsheet_id\/gid/);
    expect(screen.queryByLabelText("Sheet", { exact: true })).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Path or URL"), { target: { value: "fictional_orders/0" } });
    fireEvent.change(screen.getByLabelText("JSON mapping"), { target: { value: JSON.stringify(completeMapping) } });
    fireEvent.change(screen.getByLabelText("Header row"), { target: { value: "2" } });
    await user.click(screen.getByRole("button", { name: "Analyze source" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Profile ready for review");
    const spec = {
      source_id: "sales",
      kind: "google_sheets",
      location: "fictional_orders/0",
      refresh_seconds: 3600,
      mapping: { ...completeMapping, header_row: { constant: 2 } },
    };
    expect(client.previewSource).toHaveBeenCalledExactlyOnceWith(spec);
    await user.click(screen.getByRole("button", { name: "Activate source" }));
    await waitFor(() => expect(client.saveSource).toHaveBeenCalledExactlyOnceWith(spec));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Source active."));
  });

  it.each([
    ["sheets_invalid_export_or_tab", /numeric tab ID exists/],
    ["sheets_access_denied_or_missing", /opened without signing in/],
    ["unexpected_sheets_response", /did not return an Excel file/],
  ])("explains the Google Sheets failure %s and leaves activation disabled", async (reason, message) => {
    const user = userEvent.setup();
    const client = {
      inspectSource: vi.fn().mockRejectedValue(new Error("source_not_found")),
      previewSource: vi.fn().mockRejectedValue(new ApiError(422, "source_unavailable", { reason })),
      saveSource: vi.fn(),
    };
    render(<ConnectSource client={client} sourceId="sales" />);
    await user.selectOptions(screen.getByLabelText("Source type"), "google_sheets");
    fireEvent.change(screen.getByLabelText("Path or URL"), { target: { value: "fictional_orders/0" } });
    await user.click(screen.getByRole("button", { name: "Analyze source" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.getByRole("button", { name: "Activate source" })).toBeDisabled();
    expect(client.saveSource).not.toHaveBeenCalled();
  });

  it("previews and activates using explicit guided roles without JSON editing", async () => {
    const user = userEvent.setup();
    const client = {
      inspectSource: vi.fn().mockRejectedValueOnce(new Error("source_not_found")).mockResolvedValue(profile()),
      previewSource: vi.fn().mockResolvedValue(profile()),
      saveSource: vi.fn().mockResolvedValue({ source_id: "sales", profile: profile() }),
    };
    const activated = vi.fn();
    render(<ConnectSource client={client} sourceId="sales" onActivated={activated} />);
    await user.type(screen.getByLabelText("Path or URL"), "/data/sales.csv");
    fireEvent.change(screen.getByLabelText("Observation date — field"), { target: { value: "time" } });
    fireEvent.change(screen.getByLabelText("Value — field"), { target: { value: "value" } });
    fireEvent.change(screen.getByLabelText("Revision — field"), { target: { value: "1" } });
    expect(screen.getByLabelText("Available from — field")).toHaveValue("");
    fireEvent.change(screen.getByLabelText("Available from — type"), { target: { value: "constant" } });
    fireEvent.change(screen.getByLabelText("Available from — field"), { target: { value: "2026-10-23" } });
    fireEvent.change(screen.getByLabelText("Series — field"), { target: { value: "sales" } });
    fireEvent.change(screen.getByLabelText("Unit — field"), { target: { value: "count" } });
    fireEvent.change(screen.getByLabelText("Frequency"), { target: { value: "1d" } });
    fireEvent.change(screen.getByLabelText("Time zone"), { target: { value: "UTC" } });
    await user.click(screen.getByRole("button", { name: "Analyze source" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/profile ready/i);
    expect(client.previewSource).toHaveBeenCalledWith(expect.objectContaining({ mapping: completeMapping }));
    await user.click(screen.getByRole("button", { name: "Activate source" }));
    await waitFor(() => expect(activated).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByLabelText("Unit — field"), { target: { value: "EUR" } });
    expect(screen.getByRole("button", { name: "Activate source" })).toBeDisabled();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("preserves advanced scalar constants and unknown keys through guided edits", async () => {
    const user = userEvent.setup();
    const client = { inspectSource: vi.fn().mockResolvedValue(profile()), previewSource: vi.fn().mockResolvedValue(profile()), saveSource: vi.fn() };
    render(<ConnectSource client={client} sourceId="sales" />);
    await screen.findByText("Profile ready.");
    fireEvent.change(screen.getByLabelText("JSON mapping"), { target: { value: JSON.stringify({ ...completeMapping, revision: { constant: 7 }, extension: { custom: true } }) } });
    fireEvent.change(screen.getByLabelText("Unit — field"), { target: { value: "EUR" } });
    await user.type(screen.getByLabelText("Path or URL"), "/data/sales.csv");
    await user.click(screen.getByRole("button", { name: "Analyze source" }));
    await screen.findByRole("status");
    expect(client.previewSource).toHaveBeenCalledWith(expect.objectContaining({ mapping: expect.objectContaining({ revision: { constant: 7 }, extension: { custom: true }, unit: { constant: "EUR" } }) }));
  });

  it("keeps malformed advanced JSON editable and blocks preview and activation", async () => {
    const user = userEvent.setup();
    const client = { inspectSource: vi.fn().mockResolvedValue(profile()), previewSource: vi.fn(), saveSource: vi.fn() };
    render(<ConnectSource client={client} sourceId="sales" />);
    await screen.findByText("Profile ready.");
    await user.type(screen.getByLabelText("Path or URL"), "/data/sales.csv");
    fireEvent.change(screen.getByLabelText("JSON mapping"), { target: { value: "{broken" } });
    expect(screen.getByLabelText("JSON mapping")).toHaveValue("{broken");
    expect(screen.getByRole("button", { name: "Analyze source" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Activate source" })).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent(/valid JSON/);
  });

  it("clears the previous profile when switching source while the replacement is loading", async () => {
    const first = { inspectSource: vi.fn().mockResolvedValue(profile()), previewSource: vi.fn(), saveSource: vi.fn() };
    const second = { inspectSource: vi.fn().mockImplementation(() => new Promise(() => {})), previewSource: vi.fn(), saveSource: vi.fn() };
    const { rerender } = render(<ConnectSource client={first} sourceId="sales" />);
    await screen.findByText("Profile ready.");
    fireEvent.change(screen.getByLabelText("Path or URL"), { target: { value: "/data/sales.csv" } });
    // Reload a resolved profile for this draft before switching the workspace.
    first.previewSource.mockResolvedValue(profile());
    fireEvent.click(screen.getByRole("button", { name: "Analyze source" }));
    await screen.findByText("Profile ready.");
    rerender(<ConnectSource client={second} sourceId="other" />);
    expect(screen.queryByText("Preview: sales")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Activate source" })).toBeDisabled();
  });

  it("ignores an old workspace unauthorized response while the current preview remains busy", async () => {
    let rejectOld: (reason: unknown) => void = () => {};
    let finishCurrent: (result: ReturnType<typeof profile>) => void = () => {};
    const oldClient = { inspectSource: vi.fn().mockRejectedValue(new Error("source_not_found")), previewSource: vi.fn().mockImplementation(() => new Promise((_, reject) => { rejectOld = reject; })), saveSource: vi.fn() };
    const currentClient = { inspectSource: vi.fn().mockRejectedValue(new Error("source_not_found")), previewSource: vi.fn().mockImplementation(() => new Promise((resolve) => { finishCurrent = resolve; })), saveSource: vi.fn() };
    const { rerender } = render(<ConnectSource client={oldClient} sourceId="sales" />);
    fireEvent.change(screen.getByLabelText("Path or URL"), { target: { value: "/data/sales.csv" } });
    fireEvent.click(screen.getByRole("button", { name: "Analyze source" }));
    rerender(<ConnectSource client={currentClient} sourceId="current" />);
    fireEvent.change(screen.getByLabelText("Path or URL"), { target: { value: "/data/current.csv" } });
    fireEvent.click(screen.getByRole("button", { name: "Analyze source" }));
    await act(async () => rejectOld(new ApiError(401, "unauthorized", {})));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Working…" })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "Working…" })[0]).toBeDisabled();
    await act(async () => finishCurrent(profile({ source_id: "current" })));
    expect(screen.getByText("Preview: current")).toBeVisible();
    expect(screen.getByRole("button", { name: "Analyze source" })).toBeEnabled();
  });

  it("asks for a unit clarification and prevents activation while unresolved", async () => {
    const client = {
      inspectSource: vi.fn().mockResolvedValue(profile({ unresolved: ["unit"] })),
      previewSource: vi.fn(),
      saveSource: vi.fn(),
    };

    render(<ConnectSource client={client} sourceId="sales" />);

    expect(await screen.findByText("Unit needs clarification")).toBeVisible();
    expect(screen.getByRole("button", { name: "Activate source" })).toBeDisabled();
    expect(client.saveSource).not.toHaveBeenCalled();
  });

  it("shows authentication errors without clearing entered source details", async () => {
    const client = {
      inspectSource: vi.fn().mockRejectedValue(new Error("unauthorized")),
      previewSource: vi.fn(),
      saveSource: vi.fn(),
    };

    render(<ConnectSource client={client} sourceId="sales" />);
    fireEvent.change(screen.getByLabelText("Path or URL"), { target: { value: "/data/sales.csv" } });

    expect(await screen.findByRole("alert")).toHaveTextContent(/session|token/i);
    expect(screen.getByLabelText("Path or URL")).toHaveValue("/data/sales.csv");
  });

  it("previews a corrected mapping, saves it, then reloads the persisted profile", async () => {
    const user = userEvent.setup();
    const savedProfile = profile();
    const client = {
      inspectSource: vi.fn().mockRejectedValueOnce(new Error("source_not_found")).mockResolvedValueOnce(savedProfile),
      previewSource: vi.fn().mockResolvedValue(savedProfile),
      saveSource: vi.fn().mockResolvedValue({ source_id: "sales", profile: savedProfile }),
    };

    render(<ConnectSource client={client} sourceId="sales" />);
    await user.type(screen.getByLabelText("Path or URL"), "/data/sales.csv");
    fireEvent.change(screen.getByLabelText("JSON mapping"), { target: { value: JSON.stringify(completeMapping) } });
    await user.click(screen.getByRole("button", { name: "Analyze source" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/profile ready/i);
    await user.click(screen.getByRole("button", { name: "Activate source" }));

    await waitFor(() => expect(client.inspectSource).toHaveBeenCalledTimes(2));
    expect(client.previewSource).toHaveBeenCalledWith(expect.objectContaining({ source_id: "sales", mapping: completeMapping }));
    expect(client.saveSource).toHaveBeenCalledWith(expect.objectContaining({ source_id: "sales", mapping: completeMapping }));
    expect(await screen.findByText(/source active/i)).toBeVisible();
  });

  it("does not activate an older source draft after the user edits it", async () => {
    const user = userEvent.setup();
    let finishSave: (value: unknown) => void = () => {};
    const api = {
      inspectSource: vi.fn().mockRejectedValueOnce(new Error("source_not_found")).mockResolvedValue(profile()),
      previewSource: vi.fn().mockResolvedValue(profile()),
      saveSource: vi.fn().mockImplementation(() => new Promise((resolve) => { finishSave = resolve; })),
    };
    const activated = vi.fn();
    const changed = vi.fn();
    render(<ConnectSource client={api} sourceId="sales" onActivated={activated} onDraftChange={changed} />);
    await user.type(screen.getByLabelText("Path or URL"), "/data/sales.csv");
    fireEvent.change(screen.getByLabelText("JSON mapping"), { target: { value: JSON.stringify(completeMapping) } });
    await user.click(screen.getByRole("button", { name: "Analyze source" }));
    await user.click(screen.getByRole("button", { name: "Activate source" }));
    fireEvent.change(screen.getByLabelText("Path or URL"), { target: { value: "/data/other.csv" } });
    await act(async () => finishSave({ source_id: "sales", profile: profile(), job_id: "old-job" }));
    expect(changed).toHaveBeenCalled();
    expect(activated).not.toHaveBeenCalled();
    expect(screen.queryByText(/source active/i)).not.toBeInTheDocument();
  });

  it("asks which Excel sheet to read and sends the choice", async () => {
    const client = {
      inspectSource: vi.fn().mockResolvedValue(profile()),
      previewSource: vi.fn()
        .mockRejectedValueOnce(new ApiError(422, "source_sheet_required", { sheets: ["Sales", "Costs 2026"] }))
        .mockResolvedValue(profile()),
      saveSource: vi.fn(),
    };
    render(<ConnectSource client={client} sourceId="sales" />);
    await screen.findByText("Profile ready.");
    expect(screen.queryByLabelText("Sheet")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Source type"), { target: { value: "excel" } });
    expect(screen.getByLabelText("Path or URL")).toHaveAccessibleDescription(/sales\.xlsx/);
    fireEvent.change(screen.getByLabelText("Path or URL"), { target: { value: "/data/sales.xlsx" } });
    fireEvent.click(screen.getByRole("button", { name: "Analyze source" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Sales, Costs 2026");
    fireEvent.change(screen.getByLabelText("Sheet"), { target: { value: "Sales" } });
    fireEvent.change(screen.getByLabelText("Header row"), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("Header row"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Analyze source" }));
    await screen.findByRole("status");
    expect(client.previewSource).toHaveBeenLastCalledWith(expect.objectContaining({
      kind: "excel", location: "/data/sales.xlsx",
      mapping: { ...profile().proposed_mapping, sheet: { constant: "Sales" } },
    }));
  });
});

it("loads the registered configuration and preserves a source credential", async () => {
  const client = {
    inspectSource: vi.fn().mockResolvedValue(profile()), previewSource: vi.fn(), saveSource: vi.fn(),
    getSourceConfiguration: vi.fn().mockResolvedValue({ source_id: "sales", kind: "csv", location: "/data/actual.csv", mapping: completeMapping, refresh_seconds: 90, has_secret_ref: true }),
  };
  render(<ConnectSource client={client} sourceId="sales" />);
  await waitFor(() => expect(screen.getByLabelText("Path or URL")).toHaveValue("/data/actual.csv"));
  expect(screen.getByLabelText("Refresh every (seconds)")).toHaveValue(90);
  expect(screen.getByLabelText("Unit — field")).toHaveValue("count");
  expect(screen.getByRole("button", { name: "Activate source" })).toBeDisabled();
  expect(screen.getByText(/credential configured/)).toBeVisible();
});
