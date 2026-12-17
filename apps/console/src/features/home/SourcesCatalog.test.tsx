import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { ApiClient } from "../../api/client";
import { SourcesCatalog } from "./SourcesCatalog";
it.each([
 ["excel", "Excel"],
 ["http_json", "HTTP JSON"],
 ["google_sheets", "Google Sheets"],
])("labels a registered %s source and opens it for editing", async (kind, label) => {
 const choose = vi.fn();
 const client = { getSources: vi.fn().mockResolvedValue([
   { source_id: "orders", kind, revision: "r1", refresh_seconds: 60 },
   { source_id: "sales", kind: "parquet", revision: "r2", refresh_seconds: 90 },
 ]) } as unknown as ApiClient;
 render(<SourcesCatalog client={client} reloadKey={0} onSelect={choose}/>);
 fireEvent.click(await screen.findByRole("button", { name: "Open orders" }));
 expect(choose).toHaveBeenCalledWith("orders");
 expect(screen.getByText(`${label} · every 60 s`)).toBeInTheDocument();
 expect(screen.getByText("Parquet · every 90 s")).toBeInTheDocument();
});
