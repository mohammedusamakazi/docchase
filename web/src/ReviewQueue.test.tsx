import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DocumentCard } from "./pages/ReviewQueue";

const doc = {
  id: 1, case_id: 2, filename: "bill.jpg", doc_type: "purchase_bill", status: "needs_review",
  fields: { invoice_number: "SS/101", total_amount: "11800.00" },
  confidence: { invoice_number: 0.99, total_amount: 0.3 },
  checks: { problems: ["taxable value plus taxes does not equal the total"] },
  route: "vision", media_type: "image/jpeg",
};

describe("DocumentCard", () => {
  afterEach(cleanup);

  it("highlights uncertain fields and shows failed checks", () => {
    render(<DocumentCard doc={doc} onSave={() => {}} />);
    expect(screen.getByText(/does not equal the total/)).toBeTruthy();
    const total = screen.getByDisplayValue("11800.00").closest("label");
    expect(total?.className).toBe("uncertain");
    const number = screen.getByDisplayValue("SS/101").closest("label");
    expect(number?.className).toBe("");
  });

  it("sends the corrected values", () => {
    const onSave = vi.fn();
    render(<DocumentCard doc={doc} onSave={onSave} />);
    fireEvent.change(screen.getByDisplayValue("11800.00"), { target: { value: "11801.00" } });
    fireEvent.click(screen.getByText("Confirm and file"));
    expect(onSave).toHaveBeenCalledWith({ invoice_number: "SS/101", total_amount: "11801.00" }, true);
  });
});
