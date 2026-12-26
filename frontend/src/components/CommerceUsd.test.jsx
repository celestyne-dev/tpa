import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { formatMoney, spokenMoney } from "@/commerce/currency";
import { PromotionCodeField } from "@/commerce/pages/CheckoutPage";
import { OrderSummary } from "@/commerce/OrderSummary";
import { Money } from "@/components/commerce/Money";
import { Provider } from "react-redux";
import { MemoryRouter } from "react-router";
import { createAppStore } from "@/store";

const renderWithRouter = (ui) =>
  render(
    <Provider store={createAppStore()}>
      <MemoryRouter>{ui}</MemoryRouter>
    </Provider>,
  );

const usd = (minor) => ({
  amount_minor: minor,
  currency: "USD",
  amount: (minor / 100).toFixed(2),
  formatted: `USD ${(minor / 100).toFixed(2)}`,
});

describe("USD-first prices", () => {
  it("shows dollars to shoppers and announces the currency name", () => {
    expect(formatMoney(usd(1999))).toBe("$19.99");
    expect(spokenMoney(usd(1999))).toBe("19.99 US dollars");
    render(<Money value={usd(450)} negative />);
    expect(screen.getByText("−$4.50")).toHaveAttribute("aria-hidden");
    expect(screen.getByText(/minus\s*4.50 US dollars/)).toHaveClass("sr-only");
  });

  it("keeps the server's exact label for unknown currencies", () => {
    expect(formatMoney({ amount: "x", currency: "USD", formatted: "USD 1.00" })).toBe("USD 1.00");
  });

  it("lists the discount and the total in USD", () => {
    const quote = {
      currency: "USD",
      lines: [
        {
          product_id: "a",
          title: "Calm Workbook",
          unit: usd(1999),
          discount: usd(200),
          compare_at: null,
          problem: null,
        },
      ],
      subtotal: usd(1999),
      discount: usd(200),
      promotion: { code: "WELCOME10", automatic: false, label: "Welcome" },
      tax: null,
      total: usd(1799),
      tax_note: "Prices include any applicable taxes.",
    };
    renderWithRouter(<OrderSummary quote={quote} compact />);
    expect(screen.getByText("Discount (WELCOME10)")).toBeInTheDocument();
    expect(screen.getByText("Total in USD")).toBeInTheDocument();
    expect(screen.getAllByText("$17.99").length).toBeGreaterThan(0);
  });
});

describe("discount code", () => {
  const base = { promotion: null, promotion_code: "", promotion_error: null };

  it("sends the typed code to the server and shows its answer", async () => {
    const user = userEvent.setup();
    const onApply = vi.fn();
    const { rerender } = render(<PromotionCodeField quote={base} applied="" onApply={onApply} />);
    await user.click(screen.getByRole("button", { name: "Have a discount code?" }));
    await user.type(screen.getByLabelText("Discount code"), " spring10 ");
    await user.click(screen.getByRole("button", { name: "Apply" }));
    expect(onApply).toHaveBeenCalledWith("SPRING10");
    rerender(
      <PromotionCodeField
        quote={{ ...base, promotion_code: "SPRING10", promotion_error: "This code has expired." }}
        applied="SPRING10"
        onApply={onApply}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("This code has expired.");
    expect(screen.getByLabelText("Discount code")).toHaveAttribute("aria-invalid", "true");
    rerender(
      <PromotionCodeField
        quote={{ ...base, promotion_code: "SPRING10", promotion: { code: "SPRING10" } }}
        applied="SPRING10"
        onApply={onApply}
      />,
    );
    expect(screen.getByRole("status")).toHaveTextContent("SPRING10 applied.");
    await user.click(screen.getByRole("button", { name: "Remove" }));
    expect(onApply).toHaveBeenLastCalledWith("");
  });
});
