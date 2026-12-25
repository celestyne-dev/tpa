import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeAll, describe, expect, it } from "vitest";
import { createFakeAdminApi } from "@/test/adminFake";
import { preloadAdminApp, renderApp } from "@/test/utils";

beforeAll(preloadAdminApp);

const ok = (data, meta) => Promise.resolve({ data, meta });
const can = { create: true, edit: true, publish: true, archive: true };
const course = (id, title, extra = {}) => ({
  id,
  slug: title.toLowerCase().replace(/ /g, "-"),
  title,
  status: "published",
  format: "course",
  access_type: "free",
  availability: "available",
  warnings: [],
  ...extra,
});
const path = (overrides = {}) => ({
  id: 5,
  public_id: "p5",
  slug: "calm-path",
  title: "Calm Path",
  subtitle: "",
  summary: "Steps.",
  description: [],
  introduction: "",
  completion_guidance: "",
  objectives: ["Pause"],
  skills: [],
  audience: [],
  stages: [],
  level: "all_levels",
  order_mode: "recommended",
  estimated_minutes: null,
  category_id: null,
  author_id: null,
  topic_ids: [],
  cover_media_id: null,
  thumbnail_media_id: null,
  social_image_id: null,
  is_featured: false,
  seo_title: null,
  meta_description: null,
  noindex: false,
  status: "draft",
  lock_version: 3,
  learners: 1,
  items: [
    {
      id: 1,
      course_id: 1,
      course: course(1, "Calm One"),
      position: 0,
      stage_key: null,
      required: true,
      note: "",
      warnings: [],
    },
    {
      id: 2,
      course_id: 2,
      course: course(2, "Calm Two"),
      position: 1,
      stage_key: null,
      required: true,
      note: "",
      warnings: [],
    },
  ],
  readiness: { publishable: true, issues: [], warnings: [] },
  can,
  ...overrides,
});

describe("learning path editor", () => {
  it("reorders with keyboard buttons, adds a programme once and saves the order", async () => {
    const user = userEvent.setup();
    const adminApi = createFakeAdminApi();
    adminApi.learningPaths.get.mockImplementation(() => ok(path()));
    adminApi.learningPaths.courses.mockImplementation(() =>
      ok([
        course(1, "Calm One"),
        course(3, "Calm Three", { status: "draft", warnings: ["not published yet"] }),
      ]),
    );
    adminApi.learningPaths.update.mockImplementation((id, body) =>
      ok(path({ ...body, items: path().items })),
    );
    renderApp("/admin/learning-paths/5", { adminApi });
    const list = await screen.findByRole("list", { name: "Programmes in this path" });
    await user.click(within(list).getByRole("button", { name: "Move Calm Two up" }));
    expect(within(list).getAllByRole("listitem")[0]).toHaveTextContent("Calm Two");
    expect(await screen.findByRole("button", { name: "Add Calm One" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Add Calm Three" }));
    expect(within(list).getAllByRole("button", { name: /^Move .* up$/ })).toHaveLength(3);
    expect(within(list).getByText(/not published yet/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(adminApi.learningPaths.update).toHaveBeenCalled());
    const body = adminApi.learningPaths.update.mock.calls[0][1];
    expect(body.items.map((i) => i.course_id)).toEqual([2, 1, 3]);
    expect(body.lock_version).toBe(3);
  });

  it("asks before removing programmes that learners have progress in", async () => {
    const user = userEvent.setup();
    const adminApi = createFakeAdminApi();
    adminApi.learningPaths.get.mockImplementation(() => ok(path()));
    const conflict = Object.assign(new Error("Learners have progress"), {
      details: {
        code: "progress_in_removed",
        programmes: [{ course_id: 1, title: "Calm One", learners: 4 }],
      },
    });
    adminApi.learningPaths.update
      .mockImplementationOnce(() => Promise.reject(conflict))
      .mockImplementationOnce(() => ok(path({ items: [path().items[1]] })));
    renderApp("/admin/learning-paths/5", { adminApi });
    await user.click(await screen.findByRole("button", { name: "Remove Calm One" }));
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText(/Calm One \(4\)/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Remove from path" }));
    await waitFor(() => expect(adminApi.learningPaths.update).toHaveBeenCalledTimes(2));
    expect(adminApi.learningPaths.update.mock.calls[1][1].confirm_remove).toEqual([1]);
  });

  it("shows readiness issues and only allows publishing when ready", async () => {
    const adminApi = createFakeAdminApi();
    adminApi.learningPaths.get.mockImplementation(() =>
      ok(
        path({
          readiness: { publishable: false, issues: ["Add at least one programme."], warnings: [] },
        }),
      ),
    );
    renderApp("/admin/learning-paths/5", { adminApi });
    expect(await screen.findByText(/Add at least one programme/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Publish" })).toBeDisabled();
  });
});

describe("content templates", () => {
  const system = {
    id: "system:listicle",
    name: "Listicle (5 ideas)",
    description: "Five ideas.",
    content_type: "article",
    folder: "Articles",
    scope: "system",
    visibility: "system",
    status: "active",
    version: 1,
    placeholders: ["title", "topic"],
    can_edit: false,
  };

  it("uses a template with placeholder values and links to the new draft", async () => {
    const user = userEvent.setup();
    const adminApi = createFakeAdminApi();
    adminApi.templates.list.mockImplementation(() =>
      ok({ items: [system], types: ["article"], placeholders: [] }),
    );
    adminApi.templates.use.mockImplementation(() =>
      ok({
        import_id: 3,
        created: [{ type: "article", id: 44, title: "Rest well" }],
        unresolved: ["topic"],
      }),
    );
    renderApp("/admin/studio/templates", { adminApi });
    await user.click(await screen.findByRole("button", { name: "Use template" }));
    await user.type(screen.getByLabelText("Content title"), "Rest well");
    await user.click(screen.getByRole("button", { name: "Create draft" }));
    await waitFor(() =>
      expect(adminApi.templates.use).toHaveBeenCalledWith("system:listicle", {
        values: { title: "Rest well" },
      }),
    );
    expect(await screen.findByRole("link", { name: "Open Rest well" })).toHaveAttribute(
      "href",
      "/admin/articles/44/edit",
    );
    expect(screen.getByText(/Still to fill in before publishing: Topic/)).toBeInTheDocument();
    // System templates can't be edited, only duplicated.
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
  });

  it("saves an existing item as a template from its editor", async () => {
    const user = userEvent.setup();
    const adminApi = createFakeAdminApi();
    adminApi.learningPaths.get.mockImplementation(() => ok(path()));
    renderApp("/admin/learning-paths/5", { adminApi });
    await user.click(await screen.findByRole("button", { name: "Save as template" }));
    await user.click(screen.getByRole("button", { name: "Save template" }));
    await waitFor(() =>
      expect(adminApi.templates.saveFrom).toHaveBeenCalledWith(
        expect.objectContaining({
          source_type: "learning_path",
          source_id: 5,
          name: "Calm Path",
          visibility: "private",
        }),
      ),
    );
    expect(await screen.findByText(/is in your template library/)).toBeInTheDocument();
  });
});
