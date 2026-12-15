import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { ApiClient } from "../../api/client";
import { SourcesCatalog } from "./SourcesCatalog";
it("lists registered sources and opens a selected source for editing", async () => {
 const choose = vi.fn();
 const client = { getSources: vi.fn().mockResolvedValue([
   { source_id: "orders", kind: "http_json", revision: "r1", refresh_seconds: 60 },
   { source_id: "sales", kind: "parquet", revision: "r2", refresh_seconds: 90 },
 ]) } as unknown as ApiClient;
 render(<SourcesCatalog client={client} reloadKey={0} onSelect={choose}/>);
 fireEvent.click(await screen.findByRole("button", { name: "Open orders" }));
 expect(choose).toHaveBeenCalledWith("orders");
 expect(screen.getByText("HTTP JSON · every 60 s")).toBeInTheDocument();
 expect(screen.getByText("Parquet · every 90 s")).toBeInTheDocument();
});
