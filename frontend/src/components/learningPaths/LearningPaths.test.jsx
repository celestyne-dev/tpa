import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { siteConfig } from "@/config/site";
import { render } from "@/entry-server";
import { createFakeApi, renderApp } from "@/test/utils";

const card = (overrides = {}) => ({
  slug: "calm-path",
  title: "Calm Path",
  subtitle: "",
  summary: "Three steps to calm.",
  cover: null,
  thumbnail: null,
  level: "beginner",
  programme_count: 2,
  total_minutes: 90,
  featured: false,
  formats: ["course", "masterclass"],
  published_at: "2026-12-20T10:00:00+00:00",
  ...overrides,
});
const course = (slug, title, extra = {}) => ({
  slug,
  title,
  summary: `${title} summary`,
  format: "course",
  is_free: true,
  availability: "available",
  access_type: "free",
  ...extra,
});
const detail = {
  ...card(),
  description: [],
  introduction: "Start with the first programme.",
  completion_guidance: "Finish the required programmes.",
  objectives: ["Pause before reacting"],
  skills: ["Reframing"],
  audience: ["Busy parents"],
  order_mode: "sequential",
  stages: [{ key: "foundations", title: "Foundations", description: "" }],
  curriculum: [
    {
      position: 1,
      required: true,
      note: "Start here.",
      stage: { key: "foundations", title: "Foundations" },
      course: course("calm-one", "Calm One"),
    },
    {
      position: 2,
      required: false,
      note: "",
      stage: null,
      course: course("deep-calm", "Deep Calm", {
        format: "masterclass",
        is_free: false,
        access_type: "premium",
      }),
    },
  ],
  unavailable_count: 1,
  required_count: 1,
  author: null,
  category: null,
  topics: [],
  seo: { title: "Calm Path", description: "Three steps to calm.", image: null, noindex: false },
  related: [],
};
const api = () =>
  createFakeApi({
    getLearningPaths: async () => ({ data: [card()], meta: { total: 1 } }),
    getLearningPath: async () => ({ data: detail }),
  });

afterEach(() => {
  siteConfig.allowIndexing = false;
});

describe("public learning paths", () => {
  it("prerenders the directory and a path with canonical URL and structured data", async () => {
    siteConfig.allowIndexing = true;
    const list = await render("/learning-paths", api());
    expect(list.status).toBe(200);
    expect(list.html).toContain("Calm Path");
    expect(list.head).toMatch(/rel="canonical" href="[^"]+\/learning-paths"/);
    const page = await render("/learning-paths/calm-path", api());
    expect(page.status).toBe(200);
    expect(page.html).toContain("Calm One");
    expect(page.html).toContain("Optional");
    expect(page.html).toContain("Premium");
    expect(page.html).toContain("Foundations");
    expect(page.html).toMatch(/more programme.*is.*coming later/);
    expect(page.head).toMatch(/rel="canonical" href="[^"]+\/learning-paths\/calm-path"/);
    expect(page.head).toContain('"@type":"ItemList"');
  });

  it("is noindex while empty and 404s for unknown paths", async () => {
    siteConfig.allowIndexing = true;
    const empty = await render("/learning-paths", createFakeApi());
    expect(empty.head).toContain('content="noindex, follow"');
    const missing = await render("/learning-paths/nope", createFakeApi());
    expect(missing.status).toBe(404);
  });

  it("asks visitors to sign in to start, without enrolling", async () => {
    renderApp("/learning-paths/calm-path", { api: api() });
    expect(await screen.findByRole("link", { name: /Sign in to start this path/ })).toHaveAttribute(
      "href",
      "/login?next=%2Flearning-paths%2Fcalm-path",
    );
  });
});
