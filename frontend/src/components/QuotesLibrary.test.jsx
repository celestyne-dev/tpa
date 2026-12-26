import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { Provider } from "react-redux";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { QuoteCard, quoteText } from "@/components/quotes/QuoteCard";
import { GUEST_KEY, savedStore } from "@/components/quotes/savedQuotes";
import { createAppStore } from "@/store";
import { createFakeShopApi } from "@/test/commerceFake";
import { createFakeApi, renderApp } from "@/test/utils";

const card = (over = {}) => ({
  id: "q1",
  slug: "small-steps",
  text: "Small steps still move you forward.",
  content_type: "tpa_original",
  type_label: "Original TPA quote",
  attribution: "Think Positive Always",
  is_tpa: true,
  source: null,
  path: "/quotes/q/small-steps",
  image: null,
  download_url: null,
  can_share_image: false,
  categories: [{ slug: "hope", name: "Hope", kind: "category", path: "/quotes/topics/hope" }],
  ...over,
});

function homeApi(sections) {
  return createFakeApi({
    quoteHome: vi.fn(async (page) => ({
      data: {
        page,
        hero: {
          eyebrow: "Words",
          title: page === "quotes" ? "Quotes for a better mindset" : "Affirmations",
          text: "Intro",
        },
        sections,
        has_quotes: true,
        daily: { date: "2027-01-01" },
      },
    })),
  });
}

describe("quote cards", () => {
  beforeEach(() => {
    window.localStorage.clear();
    savedStore.reset();
  });

  it("show the full text and attribution and copy the exact quote", async () => {
    const user = userEvent.setup();
    const writeText = vi.fn(async () => {});
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const store = createAppStore({ api: createFakeApi(), shopApi: createFakeShopApi() });
    const long = Array(60).fill("gentle words").join(" ");
    render(
      <Provider store={store}>
        <MemoryRouter>
          <QuoteCard quote={card({ text: long })} />
        </MemoryRouter>
      </Provider>,
    );
    // The whole text is in the card (no truncation).
    expect(screen.getByRole("link", { name: `“${long}”` })).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Copy quote" }));
    expect(writeText).toHaveBeenCalledWith(quoteText(card({ text: long })));
    expect(await screen.findByRole("status")).toHaveTextContent("Quote copied");
    // No download button unless the rights allow it.
    expect(screen.queryByRole("link", { name: "Download image" })).toBeNull();
  });

  it("saves to this browser without signing in", async () => {
    const user = userEvent.setup();
    const store = createAppStore({ api: createFakeApi(), shopApi: createFakeShopApi() });
    render(
      <Provider store={store}>
        <MemoryRouter>
          <QuoteCard quote={card()} />
        </MemoryRouter>
      </Provider>,
    );
    await user.click(screen.getByRole("button", { name: "Save quote" }));
    expect(screen.getByRole("button", { name: "Remove from saved quotes" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(JSON.parse(window.localStorage.getItem(GUEST_KEY))).toEqual(["q1"]);
  });

  it("offer WhatsApp and copy-link sharing; Pinterest only for shareable images", async () => {
    const user = userEvent.setup();
    const store = createAppStore({ api: createFakeApi(), shopApi: createFakeShopApi() });
    render(
      <Provider store={store}>
        <MemoryRouter>
          <QuoteCard
            quote={card({
              download_url: "/media/x.png",
              image: { src: "/media/x.png", alt: "", width: 1080, height: 1350 },
              can_share_image: true,
            })}
          />
        </MemoryRouter>
      </Provider>,
    );
    await user.click(screen.getByRole("button", { name: "Share quote" }));
    expect(screen.getByRole("link", { name: /WhatsApp/ }).getAttribute("href")).toContain("wa.me");
    expect(screen.getByRole("link", { name: /Pinterest/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Copy link/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Download image" })).toHaveAttribute(
      "href",
      "/media/x.png",
    );
  });
});

describe("quotes hub", () => {
  it("renders configured sections and hides empty ones", async () => {
    const api = homeApi([
      { key: "hero" },
      {
        key: "daily",
        title: "Quote of the Day",
        item: card({ id: "d1", text: "Today counts." }),
        date: "2027-01-01",
      },
      {
        key: "topics",
        title: "Browse by topic",
        terms: [{ slug: "hope", name: "Hope", path: "/quotes/topics/hope", quote_count: 3 }],
      },
      { key: "latest", title: "Latest quotes", layout: "grid", items: [card()] },
    ]);
    renderApp("/quotes", { api });
    expect(
      await screen.findByRole("heading", { level: 1, name: "Quotes for a better mindset" }),
    ).toBeVisible();
    expect(await screen.findByRole("region", { name: "Quote of the Day" })).toHaveTextContent(
      "Today counts.",
    );
    const topics = screen.getByRole("navigation", { name: "Browse by topic" });
    expect(within(topics).getByRole("link", { name: /Hope/ })).toHaveAttribute(
      "href",
      "/quotes/topics/hope",
    );
    expect(screen.getByRole("heading", { name: "Latest quotes" })).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Popular quotes" })).toBeNull();
  });

  it("searches quotes with pagination kept in the URL", async () => {
    const api = createFakeApi({
      quoteSearch: vi.fn(async (params) => ({
        data: [card({ id: `p${params.page}`, text: `Gratitude note page ${params.page}` })],
        meta: {
          pagination: { page: params.page, page_size: 24, total: 48, total_pages: 2 },
          sort: "relevance",
          collections: [],
          terms: [],
        },
      })),
    });
    renderApp("/quotes?q=gratitude&p=2", { api });
    expect(await screen.findByText(/Gratitude note page 2/)).toBeVisible();
    expect(api.quoteSearch).toHaveBeenCalledWith(
      expect.objectContaining({ q: "gratitude", page: 2 }),
    );
    expect(screen.getByRole("navigation", { name: "Quote result pages" })).toBeInTheDocument();
  });
});

describe("quote library pages", () => {
  it("a category page shows its introduction and quotes, noindex when not approved", async () => {
    const api = createFakeApi({
      quoteTerm: vi.fn(async () => ({
        data: {
          term: {
            kind: "category",
            slug: "hope",
            name: "Hope",
            description: "Hopeful words.",
            path: "/quotes/topics/hope",
            quote_count: 1,
            introduction: "Hope is practice.",
            seo: { no_index: true },
            topics: [],
          },
          quotes: [card()],
          pagination: { page: 1, page_size: 24, total: 1, total_pages: 1 },
          collections: [],
          resources: [],
          related_terms: [],
        },
      })),
    });
    renderApp("/quotes/topics/hope", { api });
    expect(await screen.findByRole("heading", { level: 1, name: "Hope quotes" })).toBeVisible();
    expect(screen.getByText("Hope is practice.")).toBeVisible();
    await waitFor(() =>
      expect(document.querySelector('meta[name="robots"]')?.getAttribute("content")).toMatch(
        /noindex/,
      ),
    );
  });

  it("a shared quote page shows the exact text and stays out of search by default", async () => {
    const api = createFakeApi({
      quoteRecord: vi.fn(async () => ({
        data: {
          quote: {
            ...card(),
            reflection: "Count steps.",
            journal_prompt: null,
            audio: null,
            categories: [],
          },
          collections: [],
          related: [],
          resources: [],
          seo: { no_index: true },
        },
      })),
    });
    renderApp("/quotes/q/small-steps", { api });
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "“Small steps still move you forward.”",
      }),
    ).toBeVisible();
    expect(screen.getByText("Count steps.")).toBeVisible();
    // No graphic: one centred reading column, not a two-column grid with an empty side.
    const article = screen.getByRole("heading", { level: 1 }).closest("article");
    expect(article).toHaveClass("max-w-[46rem]");
    expect(article).not.toHaveClass("grid");
    await waitFor(() =>
      expect(document.querySelector('meta[name="robots"]')?.getAttribute("content")).toMatch(
        /noindex/,
      ),
    );
  });

  it("affirmations page includes the wellbeing note", async () => {
    renderApp("/affirmations", {
      api: homeApi([
        { key: "hero" },
        {
          key: "latest",
          title: "Latest affirmations",
          items: [card({ content_type: "affirmation", text: "I am allowed to rest." })],
        },
      ]),
    });
    expect(await screen.findByText("I am allowed to rest.", { exact: false })).toBeVisible();
    expect(screen.getByText(/don't diagnose, treat or replace professional support/)).toBeVisible();
  });
});
