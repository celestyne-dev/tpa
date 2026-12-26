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

  it("image jobs run in the background: the page polls and never drives processing", async () => {
    const user = userEvent.setup();
    const adminApi = createFakeAdminApi();
    const item = (id, status, extra = {}) => ({
      id,
      quote_id: 1,
      quote_text: `Quote ${id}`,
      size: "portrait",
      status,
      attempts: 1,
      error: "",
      warnings: [],
      url: status === "done" ? `/f/${id}.png` : null,
      withheld: false,
      ...extra,
    });
    adminApi.quotesStudio.jobs.mockImplementation(() =>
      Promise.resolve({
        data: {
          jobs: [
            { id: 7, template: "Classic", status: "paused", done: 1, total: 4, progress: 50 },
          ],
          worker: { alive: false, state: "stopped", last_seen: null, queued_items: 2 },
        },
      }),
    );
    adminApi.quotesStudio.job.mockImplementation(() =>
      Promise.resolve({
        data: {
          id: 7,
          template: "Classic",
          status: "paused",
          error: "The Image Studio storage quota is full (1024 MB).",
          total: 4,
          done: 1,
          failed: 1,
          pending: 2,
          cancelled: 0,
          progress: 50,
          bytes_written: 2048,
          items: [
            item(1, "done"),
            item(2, "failed", { error: "The text doesn't fit at this size." }),
            item(3, "pending"),
            item(4, "done", { withheld: true, url: null }),
          ],
        },
      }),
    );
    adminApi.quotesStudio.jobAction.mockResolvedValue({ data: {} });
    renderApp("/admin/quotes-studio/jobs?job=7", { adminApi });
    expect(await screen.findByText(/background image worker isn.t running/i)).toBeVisible();
    expect(await screen.findByRole("alert")).toHaveTextContent(/storage quota is full/);
    expect(screen.getByRole("progressbar", { name: /2 of 4 images/ })).toHaveAttribute(
      "aria-valuenow",
      "50",
    );
    expect(screen.getByText(/Withheld: the quote's rights/)).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Failed or skipped" }));
    expect(screen.getByText("The text doesn't fit at this size.")).toBeVisible();
    expect(screen.queryByText("Quote 1")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Resume" }));
    await waitFor(() => expect(adminApi.quotesStudio.jobAction).toHaveBeenCalledWith(7, "resume"));
    await user.click(screen.getByRole("button", { name: /Retry failed \(1\)/ }));
    await waitFor(() => expect(adminApi.quotesStudio.jobAction).toHaveBeenCalledWith(7, "retry"));
    expect(adminApi.quotesStudio.jobAction).not.toHaveBeenCalledWith(7, "run");
  });

  it("shows proposed changes to a live quote and lets an approver apply them", async () => {
    const user = userEvent.setup();
    const adminApi = createFakeAdminApi();
    const base = (await adminApi.quotesStudio.get(1)).data;
    adminApi.quotesStudio.get.mockResolvedValue({
      data: {
        ...base,
        status: "published",
        approval_status: "approved",
        pending_changes: { text: "Small steps always move you forward." },
        pending_by: "Wanjiru Writer",
        pending_at: "2026-12-26T08:00:00Z",
      },
    });
    adminApi.quotesStudio.action.mockResolvedValue({ data: { ...base, status: "published" } });
    renderApp("/admin/quotes-studio/quotes/1", { adminApi });
    const panel = await screen.findByRole("region", {
      name: "Proposed changes waiting for approval",
    });
    expect(within(panel).getByText(/By Wanjiru Writer/)).toBeVisible();
    expect(within(panel).getByText("Small steps still move you forward.")).toBeVisible();
    expect(within(panel).getByText("Small steps always move you forward.")).toBeVisible();
    // The form continues the proposal.
    expect(screen.getByLabelText(/^Text/)).toHaveValue("Small steps always move you forward.");
    await user.click(within(panel).getByRole("button", { name: "Approve and apply" }));
    await waitFor(() =>
      expect(adminApi.quotesStudio.action).toHaveBeenCalledWith(1, "apply-changes", undefined),
    );
  });
});
