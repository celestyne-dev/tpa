import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeAll, describe, expect, it } from "vitest";
import { createFakeAdminApi } from "@/test/adminFake";
import { preloadAdminApp, renderApp } from "@/test/utils";

beforeAll(preloadAdminApp);

const sidebar = () => screen.getAllByRole("navigation", { name: "Admin" })[0];

describe("Commerce Studio", () => {
  it("is one area that links to the existing commerce screens", async () => {
    renderApp("/admin/commerce", { adminApi: createFakeAdminApi() });
    expect(
      await screen.findByRole("heading", { level: 1, name: "Commerce Studio" }),
    ).toBeInTheDocument();
    expect(within(sidebar()).getByRole("link", { name: "Commerce Studio" })).toBeInTheDocument();
    const tabs = screen.getByRole("navigation", { name: "Commerce Studio" });
    for (const label of ["Products", "Orders & refunds", "Promotions", "Currency", "Payments"]) {
      expect(within(tabs).getByRole("link", { name: label })).toBeInTheDocument();
    }
    expect(await screen.findByText("Prices still needed in USD")).toBeInTheDocument();
    expect(await screen.findByText("Active promotions")).toBeInTheDocument();
  });

  it("shows the checkout funnel per mode and the USD readiness summary", async () => {
    const user = userEvent.setup();
    const adminApi = createFakeAdminApi();
    renderApp("/admin/commerce", { adminApi });
    const funnel = (await screen.findByRole("heading", { name: "Checkout funnel" })).closest(
      "section",
    );
    expect(await within(funnel).findByText("50%")).toBeInTheDocument();
    expect(within(funnel).getByText("Checkouts started").nextSibling).toHaveTextContent("4");
    expect(within(funnel).getByRole("row", { name: /USD/ })).toHaveTextContent("USD 15.00");
    expect(within(funnel).getByText(/nobody is emailed about them/)).toBeInTheDocument();
    await user.click(within(funnel).getByRole("button", { name: "Test" }));
    expect(await within(funnel).findByText(/never counted as revenue/)).toBeInTheDocument();
    expect(adminApi.commerceStudio.funnel).toHaveBeenLastCalledWith({ mode: "test" });
    expect(await screen.findByText("USD readiness")).toBeInTheDocument();
    expect(screen.getByText("Not yet")).toBeInTheDocument();
  });

  it("is hidden from editorial roles", async () => {
    renderApp("/admin", { adminApi: createFakeAdminApi({ role: "editor" }) });
    await screen.findByRole("heading", { level: 1, name: "Dashboard" });
    expect(
      within(sidebar()).queryByRole("link", { name: "Commerce Studio" }),
    ).not.toBeInTheDocument();
  });
});

describe("promotions", () => {
  it("lists promotions, creates one and duplicates another", async () => {
    const user = userEvent.setup();
    const adminApi = createFakeAdminApi();
    renderApp("/admin/commerce/promotions", { adminApi });
    expect(await screen.findByText("WELCOME10")).toBeInTheDocument();
    expect(screen.getByText(/10% off · Active · used 3 of 100/)).toBeInTheDocument();
    expect(await screen.findByText(/3 paid order\(s\) · discount USD 4.50/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "New promotion" }));
    await user.type(screen.getByLabelText(/Name \(staff only\)/), "Spring sale");
    await user.click(screen.getByRole("button", { name: "Create promotion" }));
    expect(
      await screen.findByText(/Enter a code, or make the promotion automatic/),
    ).toBeInTheDocument();
    await user.type(screen.getByLabelText(/^Code/), "spring15");
    await user.clear(screen.getByLabelText("Percent off"));
    await user.type(screen.getByLabelText("Percent off"), "15");
    await user.click(screen.getByRole("button", { name: "Create promotion" }));
    await waitFor(() => expect(adminApi.promotions.create).toHaveBeenCalledTimes(2));
    expect(adminApi.promotions.create.mock.calls[1][0]).toMatchObject({
      name: "Spring sale",
      code: "SPRING15",
      kind: "percentage",
      percent: "15",
    });
    await user.click(screen.getAllByRole("button", { name: "Duplicate" }).at(-1));
    await waitFor(() => expect(adminApi.promotions.duplicate).toHaveBeenCalledWith("p1"));
  });
});

describe("currency migration", () => {
  it("previews typed USD prices and saves them only after confirmation", async () => {
    const user = userEvent.setup();
    const adminApi = createFakeAdminApi();
    renderApp("/admin/commerce/currency", { adminApi });
    expect((await screen.findAllByText("Calm Mornings Workbook")).length).toBe(2);
    expect(screen.getByText(/1 unpaid checkout\(s\) keep KES/)).toBeInTheDocument();
    // Items with no KES price can be priced in USD too (typed, never converted).
    expect(screen.getByText("Unpriced Planner")).toBeInTheDocument();
    expect(screen.getByText("No KES price")).toBeInTheDocument();
    // Readiness report: counts and the items that need attention.
    const report = screen.getByRole("heading", { name: /USD readiness/ }).closest("section");
    expect(within(report).getByText(/needs attention/)).toBeInTheDocument();
    expect(within(report).getByText(/Paid course: No product linked/)).toBeInTheDocument();
    expect(within(report).getByText(/cannot be bought in USD until/)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Suggest prices from a rate/), "129.50");
    await user.click(screen.getByRole("button", { name: "Show suggestions" }));
    await user.click(await screen.findByRole("button", { name: "Use USD 15.06" }));
    await user.click(screen.getByRole("button", { name: /Preview 1 change/ }));
    expect(await screen.findByRole("heading", { name: "Check before saving" })).toBeInTheDocument();
    expect(adminApi.currencyMigration.apply).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Confirm and save 1 price" }));
    await waitFor(() =>
      expect(adminApi.currencyMigration.apply).toHaveBeenCalledWith(
        expect.objectContaining({
          preview_token: "tok123",
          confirm: true,
          rows: [{ kind: "product", id: "a1a1a1a1a1a1a1a1", amount: "15.06" }],
        }),
      ),
    );
  });
});

describe("USD approval on Paystack", () => {
  it("asks the Super Admin to confirm USD before it can be charged", async () => {
    const user = userEvent.setup();
    const adminApi = createFakeAdminApi();
    renderApp("/admin/payments", { adminApi });
    const box = await screen.findByRole("checkbox", { name: /enabled US dollar payments/ });
    expect(box).not.toBeChecked();
    expect(
      screen.getByText(/Shown in the shop, but customers can't pay in it yet/),
    ).toBeInTheDocument();
    await user.click(box);
    await waitFor(() =>
      expect(adminApi.payments.confirmCurrency).toHaveBeenCalledWith("USD", true),
    );
  });
});
