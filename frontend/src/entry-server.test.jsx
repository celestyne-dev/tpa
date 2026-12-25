import { describe, expect, it } from "vitest";
import { render } from "@/entry-server";
import { ApiError } from "@/services/apiClient";
import { siteConfig } from "@/config/site";
import { courseContentApi } from "@/test/courseFake";
import { products } from "@/test/fixtures";
import { createFakeApi } from "@/test/utils";

describe("prerender (entry-server)", () => {
  it("renders crawlable article HTML with head tags and state", async () => {
    const result = await render("/articles/reframing-negative-thoughts", createFakeApi());
    expect(result.status).toBe(200);
    expect(result.html).toContain("How to Reframe a Negative Thought</h1>");
    expect(result.html).toContain("Notice the thought first");
    expect(result.head).toContain(
      "<title>How to Reframe a Negative Thought | Think Positive Always</title>",
    );
    expect(result.head).toMatch(/<meta data-seo name="description" content="Realistic optimism/);
    expect(result.head).toMatch(
      /<link data-seo rel="canonical" href="[^"]+\/articles\/reframing-negative-thoughts"/,
    );
    expect(result.head).toContain('"@type":"BlogPosting"');
    expect(result.state.articles.bySlug["reframing-negative-thoughts"].status).toBe("succeeded");
  });

  it("renders topic pages and the homepage with content", async () => {
    const topic = await render("/topics/positive-mindset", createFakeApi());
    expect(topic.html).toContain("Designing an Intentional Morning");
    const home = await render("/", createFakeApi());
    expect(home.html).toContain("Explore What Matters to You");
    expect(home.html).toContain("Know Your Worth");
  });

  it("prerenders the published free resources and their links on /free-resources", async () => {
    const base = products[0];
    const catalogue = [
      {
        ...base,
        id: "f1",
        slug: "free-journal",
        title: "Free Journal",
        is_free: true,
        availability: "free",
      },
      {
        ...base,
        id: "f2",
        slug: "paid-workbook",
        title: "Paid Workbook",
        is_free: false,
        availability: "available",
        purchasable: true,
      },
      {
        ...base,
        id: "f3",
        slug: "soon-guide",
        title: "Soon Guide",
        is_free: true,
        availability: "coming-soon",
      },
    ];
    const api = createFakeApi({ getProducts: async () => ({ data: catalogue, meta: {} }) });
    const result = await render("/free-resources", api);
    expect(result.status).toBe(200);
    // In the static HTML (not a loading placeholder): the free title and its link.
    expect(result.html).toContain("Free Journal");
    expect(result.html).toContain('href="/shop/free-journal"');
    // Never paid or not-yet-available titles.
    expect(result.html).not.toContain("Paid Workbook");
    expect(result.html).not.toContain("Soon Guide");
    expect(result.head).not.toMatch(/is preparing/);
    expect(result.head).toMatch(/content="Free printable guides, workbooks and journals/);
    expect(result.head).toMatch(/<link data-seo rel="canonical" href="[^"]+\/free-resources"/);
  });

  it("titles /free-resources once and makes no promise without free titles", async () => {
    const api = createFakeApi({ getProducts: async () => ({ data: [], meta: {} }) });
    const result = await render("/free-resources", api);
    expect(result.head).toContain(
      "<title>Free Personal Growth Resources | Think Positive Always</title>",
    );
    // Without free titles the description doesn't promise any.
    expect(result.head).toMatch(/content="Free articles on mindset/);
  });

  it("indexes /courses only once a course is published", async () => {
    const emptyMeta = { total: 0, categories: [], topics: [], sorts: ["featured"] };
    siteConfig.allowIndexing = true; // as on production
    try {
      const empty = await render(
        "/courses",
        createFakeApi({ getCourses: async () => ({ data: [], meta: emptyMeta }) }),
      );
      expect(empty.status).toBe(200);
      expect(empty.head).toContain('<meta data-seo name="robots" content="noindex, follow" />');
      expect(empty.html).toContain("No courses yet");

      const listed = await render(
        "/courses",
        createFakeApi({ getCourses: courseContentApi().getCourses }),
      );
      expect(listed.head).toMatch(/name="robots" content="index, follow/);
      expect(listed.head).toMatch(/<link data-seo rel="canonical" href="[^"]+\/courses"/);
    } finally {
      siteConfig.allowIndexing = false;
    }
  });

  it("reports 404 for unknown routes and slugs", async () => {
    expect((await render("/nope", createFakeApi())).status).toBe(404);
    expect((await render("/articles/missing", createFakeApi())).status).toBe(404);
    expect((await render("/topics/missing", createFakeApi())).status).toBe(404);
  });

  it("fails loudly when the API errors (never ships empty pages)", async () => {
    const api = createFakeApi({
      getProducts: async () => {
        throw new ApiError({ status: 500, code: "internal_error", message: "boom" });
      },
    });
    await expect(render("/shop", api)).rejects.toThrow(/API request failed/);
  });
});
