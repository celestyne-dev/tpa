import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { createFakeAdminApi } from "@/test/adminFake";
import { preloadAdminApp, renderApp } from "@/test/utils";

beforeAll(preloadAdminApp);

const ok = (data) => Promise.resolve({ data });

function previewJob(overrides = {}) {
  return {
    id: 7,
    kind: "article",
    status: "previewed",
    source_name: "pasted.md",
    expired: false,
    records: [],
    preview: {
      errors: [],
      warnings: [],
      duplicate_of: null,
      counts: { items: 1, ready: 1, with_errors: 0, warnings: 0 },
      items: [
        {
          index: 0,
          type: "article",
          title: "An Imported Article",
          slug: "imported-article",
          source: "pasted.md",
          errors: [],
          warnings: ['Tag "x" does not exist; skipped (needs tags.manage).'],
          summary: {
            content_type: "article",
            blocks: 3,
            images: 0,
            excerpt: "A short summary.",
            outline: [{ type: "paragraph", text: "Hello" }],
            status: "draft",
          },
        },
      ],
    },
    ...overrides,
  };
}

function withImports(api, imports) {
  api.imports = {
    kinds: vi.fn(() =>
      ok([
        {
          kind: "article",
          label: "Articles",
          templates: [{ name: "article-example.md", label: "Article (Markdown)" }],
        },
        { kind: "programme", label: "Learning programmes", templates: [] },
        { kind: "product", label: "Digital products", templates: [] },
      ]),
    ),
    list: vi.fn(() => ok({ items: [], total: 0, page: 1, page_size: 25 })),
    get: vi.fn(() => ok(previewJob())),
    previewText: vi.fn(() => ok(previewJob())),
    previewFile: vi.fn(() => ok(previewJob({ source_name: "bundle.zip" }))),
    commit: vi.fn(() =>
      ok(
        previewJob({
          status: "committed",
          records: [
            { type: "article", id: 42, slug: "imported-article", title: "An Imported Article" },
          ],
          undo_problems: [],
        }),
      ),
    ),
    cancel: vi.fn(() => ok(previewJob({ status: "cancelled" }))),
    undo: vi.fn(() => ok(previewJob({ status: "undone" }))),
    templateUrl: (name) => `/api/v1/admin/imports/templates/${name}`,
    articleExportUrl: (id) => `/api/v1/admin/articles/${id}/export`,
    duplicateArticle: vi.fn(() => ok({ id: 99 })),
    ...imports,
  };
  return api;
}

describe("Publishing Studio", () => {
  it("is in the sidebar and shows every shortcut a super admin can use", async () => {
    const adminApi = withImports(createFakeAdminApi());
    renderApp("/admin/studio", { adminApi });
    const nav = await screen.findByRole("navigation", { name: /admin/i });
    expect(within(nav).getByRole("link", { name: "Publishing Studio" })).toBeInTheDocument();
    for (const label of [
      "Create article",
      "Import article",
      "Bulk import articles",
      "Import learning programme",
      "Import digital product",
      "Create course",
      "Create masterclass",
      "Create challenge",
      "Upload media",
      "Drafts",
      "Scheduled content",
      "Import history",
      "Publishing history",
    ])
      expect(await screen.findByRole("link", { name: new RegExp(label) })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Create masterclass/ })).toHaveAttribute(
      "href",
      "/admin/courses/new?format=masterclass",
    );
    expect(screen.getByRole("link", { name: /Import quotes/ })).toHaveAttribute(
      "href",
      "/admin/studio/import?kind=quotes&mode=file",
    );
    expect(screen.getByRole("link", { name: /Import affirmations/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Import newsletter/ })).toHaveAttribute(
      "href",
      "/admin/studio/import?kind=newsletter",
    );
    expect(screen.getByRole("link", { name: /Import page/ })).toHaveAttribute(
      "href",
      "/admin/studio/import?kind=page",
    );
  });

  it("only offers what a content writer may do", async () => {
    const adminApi = withImports(createFakeAdminApi({ role: "content_writer" }));
    renderApp("/admin/studio", { adminApi });
    expect(await screen.findByRole("link", { name: /Import article/ })).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: /Import learning programme/ }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Import digital product/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Create masterclass/ })).not.toBeInTheDocument();
  });
});

describe("import flow", () => {
  it("previews pasted Markdown, lets the editor change the slug, then saves drafts", async () => {
    const user = userEvent.setup();
    const adminApi = withImports(createFakeAdminApi());
    renderApp("/admin/studio/import?kind=article", { adminApi });
    const textarea = await screen.findByLabelText("Markdown or JSON");
    await user.type(textarea, "# Hello{enter}{enter}World");
    expect(screen.getByRole("link", { name: /Article \(Markdown\)/ })).toHaveAttribute(
      "href",
      "/api/v1/admin/imports/templates/article-example.md",
    );
    await user.click(screen.getByRole("button", { name: "Preview import" }));
    await waitFor(() =>
      expect(adminApi.imports.previewText).toHaveBeenCalledWith(
        "article",
        "# Hello\n\nWorld",
        "pasted.md",
      ),
    );
    expect(await screen.findByText("An Imported Article")).toBeInTheDocument();
    expect(screen.getByText(/does not exist; skipped/)).toBeInTheDocument();
    const slug = screen.getByLabelText("Slug (web address)");
    await user.clear(slug);
    await user.type(slug, "my-new-slug");
    await user.click(screen.getByRole("button", { name: "Save 1 as draft" }));
    await waitFor(() =>
      expect(adminApi.imports.commit).toHaveBeenCalledWith(7, {
        items: [{ index: 0, slug: "my-new-slug" }],
        allow_duplicate: false,
      }),
    );
    expect(await screen.findByText("Saved as drafts")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "An Imported Article" })).toHaveAttribute(
      "href",
      "/admin/articles/42/edit",
    );
  });

  it("will not save while an item has problems, and cancelling saves nothing", async () => {
    const user = userEvent.setup();
    const broken = previewJob();
    broken.preview.items[0].errors = ["Line 3: raw HTML is not allowed. Use Markdown instead."];
    broken.preview.counts = { items: 1, ready: 0, with_errors: 1, warnings: 0 };
    const adminApi = withImports(createFakeAdminApi(), { previewText: vi.fn(() => ok(broken)) });
    renderApp("/admin/studio/import?kind=article", { adminApi });
    await user.type(await screen.findByLabelText("Markdown or JSON"), "x");
    await user.click(screen.getByRole("button", { name: "Preview import" }));
    expect(await screen.findByText(/raw HTML is not allowed/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save 1 as draft" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Cancel import" }));
    await waitFor(() => expect(adminApi.imports.cancel).toHaveBeenCalledWith(7));
    expect(adminApi.imports.commit).not.toHaveBeenCalled();
  });

  it("asks before importing the same package twice", async () => {
    const user = userEvent.setup();
    const duplicate = previewJob();
    duplicate.preview.duplicate_of = 3;
    const adminApi = withImports(createFakeAdminApi(), { previewText: vi.fn(() => ok(duplicate)) });
    renderApp("/admin/studio/import?kind=article", { adminApi });
    await user.type(await screen.findByLabelText("Markdown or JSON"), "x");
    await user.click(screen.getByRole("button", { name: "Preview import" }));
    const save = await screen.findByRole("button", { name: "Save 1 as draft" });
    expect(save).toBeDisabled();
    await user.click(screen.getByLabelText(/Import again anyway/));
    expect(save).toBeEnabled();
  });

  it("uploads a package file with progress", async () => {
    const user = userEvent.setup();
    const adminApi = withImports(createFakeAdminApi());
    renderApp("/admin/studio/import?kind=article&mode=file", { adminApi });
    const input = await screen.findByLabelText("Package file");
    await user.upload(input, new File(["PK"], "bundle.zip", { type: "application/zip" }));
    await user.click(screen.getByRole("button", { name: "Preview import" }));
    await waitFor(() =>
      expect(adminApi.imports.previewFile).toHaveBeenCalledWith(
        "article",
        expect.any(File),
        expect.any(Function),
      ),
    );
    expect(await screen.findByText(/bundle\.zip/)).toBeInTheDocument();
  });

  it("undoes a committed import after confirmation", async () => {
    const user = userEvent.setup();
    const committed = previewJob({
      status: "committed",
      records: [{ type: "article", id: 42, slug: "a", title: "A" }],
      undo_problems: [],
    });
    const adminApi = withImports(createFakeAdminApi(), { get: vi.fn(() => ok(committed)) });
    renderApp("/admin/studio/import?kind=article&id=7", { adminApi });
    await user.click(await screen.findByRole("button", { name: /Undo this import/ }));
    await user.click(await screen.findByRole("button", { name: "Undo import" }));
    await waitFor(() => expect(adminApi.imports.undo).toHaveBeenCalledWith(7));
  });

  it("explains when undo is not possible", async () => {
    const committed = previewJob({
      status: "committed",
      records: [{ type: "article", id: 42, slug: "a", title: "A" }],
      undo_problems: [
        { type: "article", id: 42, slug: "a", problem: "it has been edited since the import" },
      ],
    });
    const adminApi = withImports(createFakeAdminApi(), { get: vi.fn(() => ok(committed)) });
    renderApp("/admin/studio/import?kind=article&id=7", { adminApi });
    expect(await screen.findByText(/it has been edited since the import/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Undo this import/ })).not.toBeInTheDocument();
  });
});

describe("article export and duplication", () => {
  it("offers a re-importable Markdown export and creates a draft copy", async () => {
    const user = userEvent.setup();
    const { adminApi } = renderApp("/admin/articles/7/edit");
    const exportLink = await screen.findByRole("link", { name: /Export/ });
    expect(exportLink).toHaveAttribute("href", "/api/v1/admin/articles/7/export?format=markdown");
    await user.click(screen.getByRole("button", { name: "Duplicate" }));
    await waitFor(() => expect(adminApi.imports.duplicateArticle).toHaveBeenCalledWith("7"));
  });
});

describe("bulk publishing", () => {
  it("checks the selection, asks for confirmation and reports each item", async () => {
    const user = userEvent.setup();
    const adminApi = withImports(createFakeAdminApi(), {
      bulkCheck: vi.fn(() =>
        ok({
          ready: 1,
          not_ready: 1,
          items: [
            {
              type: "article",
              id: 1,
              title: "Ready one",
              status: "draft",
              ready: true,
              problems: [],
            },
            {
              type: "article",
              id: 2,
              title: "Not ready",
              status: "draft",
              ready: false,
              problems: ["excerpt: Required before publishing."],
            },
          ],
        }),
      ),
      bulkPublish: vi.fn(() =>
        ok({
          published: 1,
          failed: 0,
          items: [{ type: "article", id: 1, title: "Ready one", ok: true, status: "published" }],
        }),
      ),
    });
    adminApi.articles.list = vi.fn((params) =>
      ok(
        params?.content_type === "quotes"
          ? []
          : [
              { id: 1, title: "Ready one", status: "draft" },
              { id: 2, title: "Not ready", status: "draft" },
            ],
      ),
    );
    renderApp("/admin/studio/bulk-publish", { adminApi });
    await user.click(await screen.findByLabelText(/Ready one · Article/));
    await user.click(screen.getByLabelText(/Not ready · Article/));
    await user.click(screen.getByRole("button", { name: "Check 2 selected" }));
    expect(await screen.findByText(/excerpt: Required before publishing/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Publish 1" }));
    expect(adminApi.imports.bulkPublish).not.toHaveBeenCalled();
    await user.click(await screen.findByRole("button", { name: "Publish" }));
    await waitFor(() =>
      expect(adminApi.imports.bulkPublish).toHaveBeenCalledWith([{ type: "article", id: 1 }], null),
    );
    expect(await screen.findByText(/1 done · 0 not published/)).toBeInTheDocument();
  });
});

describe("Studio media tools and calendar", () => {
  it("applies bulk image details to the selected images only", async () => {
    const user = userEvent.setup();
    const adminApi = createFakeAdminApi();
    adminApi.media.list.mockImplementation(() =>
      ok([
        { id: 1, title: "Sunrise", filename: "sunrise.webp" },
        { id: 2, title: "Ocean", filename: "ocean.webp" },
      ]),
    );
    adminApi.imports.mediaDuplicates.mockImplementation(() =>
      ok({
        groups: [
          {
            reason: "identical file",
            items: [
              { id: 1, title: "Sunrise", status: "active", usage_count: 1 },
              { id: 9, title: "Sunrise copy", status: "archived", usage_count: 0 },
            ],
          },
        ],
        unused_active: 3,
      }),
    );
    adminApi.imports.bulkMedia.mockImplementation(() =>
      ok({ items: [{ id: 2, ok: true, title: "Ocean" }], updated: 1 }),
    );
    renderApp("/admin/studio/media-tools", { adminApi });
    expect(await screen.findByText("Sunrise copy · archived · used 0×")).toBeInTheDocument();
    expect(screen.getByText(/3 active image\(s\) are not used anywhere/)).toBeInTheDocument();
    await user.click(await screen.findByLabelText("Select Ocean"));
    await user.type(screen.getByLabelText("Credit"), "Photo: TPA");
    await user.click(screen.getByRole("button", { name: "Apply to 1 image(s)" }));
    await waitFor(() =>
      expect(adminApi.imports.bulkMedia).toHaveBeenCalledWith([2], { credit: "Photo: TPA" }),
    );
    expect(await screen.findByText("Updated: Ocean")).toBeInTheDocument();
  });

  it("lists scheduled content by day on the calendar", async () => {
    const adminApi = createFakeAdminApi();
    adminApi.imports.calendar.mockImplementation(() =>
      ok({
        items: [
          {
            type: "article",
            id: 4,
            title: "Gratitude in winter",
            status: "scheduled",
            at: "2027-01-05T07:00:00+00:00",
            link: "/admin/articles/4/edit",
          },
        ],
      }),
    );
    renderApp("/admin/studio/calendar", { adminApi });
    const link = await screen.findByRole("link", { name: "Gratitude in winter" });
    expect(link).toHaveAttribute("href", "/admin/articles/4/edit");
  });
});
