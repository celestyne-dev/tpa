import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { createFakeAdminApi } from "@/test/adminFake";
import { renderApp } from "@/test/utils";

describe("Quotes Studio", () => {
  it("is in the admin menu and shows real counts", async () => {
    renderApp("/admin/quotes-studio", { adminApi: createFakeAdminApi() });
    const nav = await screen.findByRole("navigation", { name: /admin/i });
    expect(within(nav).getByRole("link", { name: "Quotes Studio" })).toHaveAttribute(
      "href",
      "/admin/quotes-studio",
    );
    expect(await screen.findByText("Quote records")).toBeVisible();
    const sub = screen.getByRole("navigation", { name: "Quotes Studio" });
    for (const tab of [
      "All quotes",
      "Quote collections",
      "Affirmations",
      "Categories & themes",
      "Daily content",
      "Image Studio",
      "Editorial quality",
      "Analytics",
    ])
      expect(within(sub).getByRole("link", { name: tab })).toBeInTheDocument();
  });

  it("lists quotes and runs a bulk action", async () => {
    const user = userEvent.setup();
    const adminApi = createFakeAdminApi();
    renderApp("/admin/quotes-studio/quotes", { adminApi });
    expect(await screen.findByText(/Small steps still move you forward/)).toBeVisible();
    await user.click(screen.getByRole("checkbox", { name: /Select “Small steps/ }));
    await user.selectOptions(screen.getByLabelText(/With 1 selected/), "approve");
    await user.click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() =>
      expect(adminApi.quotesStudio.bulk).toHaveBeenCalledWith({ action: "approve", ids: [1] }),
    );
  });

  it("edits a quote, approves and publishes it", async () => {
    const user = userEvent.setup();
    const adminApi = createFakeAdminApi();
    renderApp("/admin/quotes-studio/quotes/1", { adminApi });
    const text = await screen.findByLabelText(/^Text/);
    expect(text).toHaveValue("Small steps still move you forward.");
    expect(screen.getByRole("button", { name: "Publish now" })).toBeDisabled();
    window.prompt = () => "";
    await user.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Publish now" })).toBeEnabled());
    await user.click(screen.getByRole("button", { name: "Publish now" }));
    await waitFor(() =>
      expect(adminApi.quotesStudio.action).toHaveBeenCalledWith(1, "publish", undefined),
    );
  });

  it("shows the daily calendar with the timezone explained", async () => {
    renderApp("/admin/quotes-studio/daily", { adminApi: createFakeAdminApi() });
    expect(await screen.findByText(/timezone Africa\/Nairobi/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Fill empty days" })).toBeVisible();
  });

  it("Image Studio previews a design and saves a template", async () => {
    const user = userEvent.setup();
    const adminApi = createFakeAdminApi();
    renderApp("/admin/quotes-studio/images", { adminApi });
    expect(await screen.findByRole("img", { name: "Preview of the quote graphic" })).toBeVisible();
    expect(adminApi.quotesStudio.imagePreview).toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Save as new template" }));
    await waitFor(() => expect(adminApi.quotesStudio.createImageTemplate).toHaveBeenCalled());
  });
});
