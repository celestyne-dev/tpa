import { render, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import { preloadAdminScreens } from "@/admin/screens";
import { App } from "@/app/App";
import { loadAdminApp } from "@/routes/loadAdminApp";
import { loadCommerce } from "@/routes/loadCommerce";
import { ApiError } from "@/services/apiClient";
import { createAppStore } from "@/store";
import { createFakeAdminApi } from "./adminFake";
import { createFakeShopApi, shopContentApi } from "./commerceFake";
import { courseContentApi } from "./courseFake";
import { membershipContentApi } from "./membershipFake";
import * as fx from "./fixtures";

export const notFound = (message = "Not found") =>
  Promise.reject(new ApiError({ status: 404, code: "not_found", message }));

/**
 * Load the code-split admin chunk before a file's tests run (`beforeAll(preloadAdminApp)`).
 * Otherwise the first admin render in each file triggers Vite's on-demand transform of
 * the whole admin module graph, which on a cold cache or slower machine can take longer
 * than a `findBy*` query waits, making the first test in the file fail.
 */
export async function preloadAdminApp() {
  await loadAdminApp();
  await preloadAdminScreens();
}

/** Same for the lazily loaded customer chunk (cart, checkout, account). */
export async function preloadCommerce() {
  await loadCommerce();
}

/**
 * Per-test limit for the few tests that drive the full article editor or the homepage
 * builder's live preview through many interactions. Unloaded they take about 0.8–1.5 s
 * (first render of the editor ~0.7 s, then ~0.1 s per interaction re-rendering the whole
 * editor in jsdom); under CPU contention (parallel workers on a slower VM/WSL) that grew
 * past Vitest's 5 s default. Only those tests use it; the global default is unchanged.
 */
export const SLOW_EDITOR_TEST_MS = 15_000;

/** In-memory implementation of the content API used by the store's thunks. */
export function createFakeApi(overrides = {}) {
  const paginate = (items, params = {}) => {
    const page = params.page ?? 1;
    const size = params.page_size ?? 12;
    const total_pages = Math.max(1, Math.ceil(items.length / size));
    return {
      data: items.slice((page - 1) * size, page * size),
      meta: {
        pagination: {
          page,
          page_size: size,
          total: items.length,
          total_pages,
          has_next: page < total_pages,
          has_prev: page > 1,
        },
      },
    };
  };
  return {
    getSite: vi.fn(async () => ({ data: fx.site })),
    getTopics: vi.fn(async () => ({ data: fx.topics })),
    getTopic: vi.fn(async (slug) => {
      const topic = fx.topics.find((t) => t.slug === slug);
      return topic ? { data: topic } : notFound();
    }),
    getArticles: vi.fn(async (params = {}) => {
      let items = fx.articles;
      if (params.topic) items = items.filter((a) => a.topic_slug === params.topic);
      if (params.featured !== undefined)
        items = items.filter((a) => a.featured === params.featured);
      return paginate(items, params);
    }),
    getArticle: vi.fn(async (slug) =>
      slug === fx.articleDetail.slug
        ? { data: { article: fx.articleDetail, related: fx.articles.slice(1) } }
        : notFound(),
    ),
    // Quote collections: none unless a test provides them.
    getQuotes: vi.fn(async (params = {}) => ({
      ...paginate([], params),
      meta: { ...paginate([], params).meta, topics: [] },
    })),
    getQuote: vi.fn(async () => notFound("Quote collection not found.")),
    ...shopContentApi(),
    ...courseContentApi(),
    ...membershipContentApi(),
    getPage: vi.fn(async (path) => {
      if (path === "/") return { data: fx.homePage };
      return fx.cmsPages[path] ? { data: fx.cmsPages[path] } : notFound("Page not found.");
    }),
    getMediaKit: vi.fn(async () => notFound("The media kit has not been published yet.")),
    getAuthors: vi.fn(async () => ({ data: [] })),
    getLearningPaths: vi.fn(async () => ({ data: [], meta: { total: 0 } })),
    getLearningPath: vi.fn(async () => notFound("Learning path not found.")),
    // Quote library: an empty library by default (pages hide empty sections).
    quoteHome: vi.fn(async (page) => ({
      data: {
        page,
        hero: { eyebrow: "", title: "", text: "" },
        sections: [{ key: "hero" }, { key: "search" }, { key: "newsletter", title: "Newsletter" }],
        has_quotes: false,
        daily: { date: "2027-01-01", quote: null, affirmation: null },
      },
    })),
    quoteTerms: vi.fn(async () => ({ data: [] })),
    quoteTerm: vi.fn(async () => notFound("Category not found.")),
    quoteRecord: vi.fn(async () => notFound("Quote not found.")),
    quoteSearch: vi.fn(async () => ({
      data: [],
      meta: { pagination: { page: 1, page_size: 24, total: 0, total_pages: 1 }, sort: "latest" },
    })),
    quoteSuggest: vi.fn(async () => ({ data: [] })),
    quoteDaily: vi.fn(async () => ({
      data: { date: "2027-01-01", quote: null, affirmation: null },
    })),
    quoteSlugs: vi.fn(async () => ({ data: [] })),
    getAuthor: vi.fn(async () => notFound("Author not found.")),
    search: vi.fn(async ({ q, page = 1 } = {}) => {
      const terms = String(q ?? "")
        .toLowerCase()
        .split(/\W+/)
        .filter((t) => t.length > 1);
      const found = terms.length
        ? fx.articles.filter((a) =>
            terms.every((t) => `${a.title} ${a.excerpt}`.toLowerCase().includes(t)),
          )
        : [];
      const { data, meta } = paginate(found, { page, page_size: 10 });
      return { data: { query: q, terms, results: data }, meta };
    }),
    getPages: vi.fn(async () => ({
      data: Object.values(fx.cmsPages).map((p) => ({ path: p.path, title: p.title })),
    })),
    ...overrides,
  };
}

export function renderApp(
  path = "/",
  {
    api = createFakeApi(),
    adminApi = createFakeAdminApi(),
    shopApi = createFakeShopApi(),
    preloadedState,
  } = {},
) {
  const store = createAppStore({ api, adminApi, shopApi, preloadedState });
  const utils = render(
    <MemoryRouter initialEntries={[path]}>
      <App store={store} adminApi={adminApi} shopApi={shopApi} />
    </MemoryRouter>,
  );
  return { ...utils, store, api, adminApi, shopApi };
}

/** Ticks every unticked checkbox in a form (consent and the 18+ confirmation). */
export async function tickAll(user, container) {
  for (const box of within(container).getAllByRole("checkbox")) {
    if (!box.checked) await user.click(box);
  }
}

/** Ticks the "I confirm that I am 18 or older." box. */
export async function confirmAge(user, container) {
  await user.click(within(container).getByRole("checkbox", { name: /18 or older/ }));
}
