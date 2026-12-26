import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { collectionContents } from "@/components/quotes/collectionContents";
import { menuPlacement } from "@/components/quotes/quoteMenu";
import { routes } from "@/config/navigation";
import { createFakeShopApi } from "@/test/commerceFake";
import * as fx from "@/test/fixtures";
import { createFakeApi, renderApp } from "@/test/utils";

// Fictional content written for these tests.
const landscape = { src: "/media/hills.jpg", alt: "Hills at dawn", width: 1600, height: 1000 };
const portrait = { src: "/media/graphic.png", alt: "Quote graphic", width: 1080, height: 1350 };
const CONSENT = "Yes, email me The Positive Reset every day. I can unsubscribe at any time.";

const record = (id, text, extra = {}) => ({
  id,
  slug: `quote-${id}`,
  public_id: `q${id}`,
  path: `/quotes/q/quote-${id}`,
  text,
  attribution: "Think Positive Always",
  source: null,
  can_share_image: false,
  download_url: null,
  image: null,
  ...extra,
});

const collection = {
  id: "77",
  content_type: "quotes",
  slug: "quotes-for-letting-go-gently",
  title: "Quotes for Letting Go Gently, Even When Holding On Feels Like the Only Safe Option",
  excerpt: "Words for loosening your grip on what has already passed.",
  topic: { slug: "letting-go", name: "Letting go" },
  topic_slug: "letting-go",
  secondary_topic_slugs: [],
  author: { slug: "tpa", name: "Think Positive Always" },
  published_at: "2026-12-01T08:00:00Z",
  updated_at: "2026-12-01T08:00:00Z",
  content_modified_at: "2026-12-20T08:00:00Z",
  reading_time_minutes: 6,
  image: landscape,
  tags: ["letting go"],
  body: [
    { type: "paragraph", text: "An introduction to this collection." },
    { type: "heading", level: 2, text: "Quotes about releasing the past" },
    {
      type: "list",
      ordered: true,
      items: [
        "You can set down what you carried for years — Think Positive Always",
        "A very long legacy quote that keeps going so we can be sure nothing about its wording is ever shortened, clipped or hidden behind a fixed-height box on a small phone screen — Think Positive Always",
      ],
    },
    { type: "heading", level: 2, text: "Quotes about new beginnings" },
    {
      type: "quote_list",
      start: 3,
      items: [
        record(1, "Open hands can receive.", {
          can_share_image: true,
          image: portrait,
          download_url: "/media/graphic.png",
        }),
        record(2, "Begin where your feet are.", { highlight: true }),
      ],
    },
    { type: "heading", level: 2, text: "Quotes about releasing the past" },
    { type: "heading", level: 2, text: "Frequently asked questions" },
    { type: "heading", level: 3, text: "Is letting go the same as giving up?" },
    { type: "paragraph", text: "No. It is choosing where your energy goes." },
    { type: "heading", level: 3, text: "How long does it take?" },
    { type: "paragraph", text: "As long as it needs." },
  ],
};

function apiFor(shown, extra = {}) {
  return createFakeApi({
    getSite: vi.fn(async () => ({
      data: {
        ...fx.site,
        newsletter: {
          ...fx.site.newsletter,
          is_open: true,
          consent_text: CONSENT,
          consent_version: "2026-11",
        },
      },
    })),
    getQuote: vi.fn(async () => ({
      data: {
        collection: shown,
        related_articles: fx.articles.slice(0, 2),
        related_collections: [
          { ...shown, body: undefined }, // the collection itself: never recommended
          { ...fx.articles[2], content_type: "quotes", slug: "quotes-for-calm" },
        ],
        resources: [],
        ...extra,
      },
    })),
    quoteDaily: vi.fn(async () => ({
      data: {
        date: "2027-01-01",
        quote: record(9, "Today is allowed to be gentle."),
        affirmation: null,
      },
    })),
  });
}

const shop = () => ({
  ...createFakeShopApi(),
  newsletterStatus: vi.fn(async () => ({
    data: {
      name: "The Positive Reset",
      tagline: "A Better Mindset. A Brighter Life.",
      signup_open: true,
      consent_text: CONSENT,
      consent_version: "2026-11",
    },
  })),
});

async function open(shown = collection, extra) {
  const view = renderApp(routes.quote(shown.slug), { api: apiFor(shown, extra), shopApi: shop() });
  await screen.findByRole("heading", { level: 1, name: shown.title });
  return view;
}

describe("collection contents", () => {
  it("gives every heading a unique anchor and groups level-3 questions under their heading", () => {
    const { blocks, toc } = collectionContents(collection.body);
    expect(toc.map((t) => t.id)).toEqual([
      "quotes-about-releasing-the-past",
      "quotes-about-new-beginnings",
      "quotes-about-releasing-the-past-2",
      "frequently-asked-questions",
    ]);
    expect(toc[3].children.map((c) => c.text)).toEqual([
      "Is letting go the same as giving up?",
      "How long does it take?",
    ]);
    const anchors = blocks.filter((b) => b.type === "heading").map((b) => b.anchorId);
    expect(new Set(anchors).size).toBe(anchors.length);
  });
});

describe("quote collection detail page", () => {
  it("uses the article layout: breadcrumbs, category, title, byline, sidebar", async () => {
    const { container } = await open();
    expect(screen.getByRole("navigation", { name: /breadcrumb/i })).toBeVisible();
    expect(screen.getByRole("link", { name: "Letting go quotes" })).toHaveAttribute(
      "href",
      "/quotes?topic=letting-go",
    );
    const byline = container.querySelector("header .border-y");
    expect(byline).toHaveTextContent("By Think Positive Always");
    expect(screen.getByText(/6 min read/)).toBeVisible();
    const grid = container.querySelector(".quote-collection");
    expect(grid.className).toMatch(/lg:grid-cols-\[minmax\(0,1fr\)_19rem\]/);
    expect(screen.getByRole("complementary", { name: "More to read" })).toBeInTheDocument();
  });

  it("every contents link points at a rendered heading, once on each device size", async () => {
    const { container } = await open();
    const desktop = container.querySelector('[data-sidebar-section="contents"]');
    const phone = container.querySelector("nav.lg\\:hidden");
    // One contents menu per screen size: the sidebar's on wide screens, the menu below.
    expect(desktop.className).toMatch(/\bhidden\b.*lg:block/);
    expect(phone.className).toMatch(/lg:hidden/);
    for (const nav of [desktop, phone]) {
      const links = within(nav).getAllByRole("link", { hidden: true });
      expect(links).toHaveLength(6); // 4 sections + 2 questions
      for (const link of links) {
        const id = link.getAttribute("href").slice(1);
        expect(container.querySelectorAll(`[id="${id}"]`)).toHaveLength(1);
        expect(container.querySelector(`[id="${id}"]`).tagName).toMatch(/^H[23]$/);
      }
    }
    // FAQ questions are grouped under their heading.
    const faq = within(desktop).getByRole("link", { name: "Frequently asked questions" });
    expect(
      within(faq.closest("li")).getByRole("link", { name: "How long does it take?" }),
    ).toBeInTheDocument();
  });

  it("the phone contents menu opens, and closes after choosing a section", async () => {
    const user = userEvent.setup();
    const { container } = await open();
    const phone = container.querySelector("nav.lg\\:hidden");
    const details = phone.querySelector("details");
    expect(details.open).toBe(false);
    await user.click(within(phone).getByText("In this collection"));
    expect(details.open).toBe(true);
    await user.click(within(phone).getByRole("link", { name: "Quotes about new beginnings" }));
    await waitFor(() => expect(details.open).toBe(false));
  });

  it("legacy quotes: numbered, full wording, attribution, copy only (no save or download)", async () => {
    const { container } = await open();
    const lines = container.querySelectorAll('[data-quote="line"]');
    expect(lines).toHaveLength(2);
    expect(lines[0].querySelector("[aria-hidden]")).toHaveTextContent("1");
    expect(lines[1].querySelector("[aria-hidden]")).toHaveTextContent("2");
    expect(lines[1]).toHaveTextContent(/fixed-height box on a small phone screen/);
    expect(lines[1].className).not.toMatch(/line-clamp|truncate|\bh-\d|max-h/);
    for (const line of lines) {
      expect(within(line).getByRole("button", { name: /Copy/ })).toBeVisible();
      expect(within(line).queryByRole("button", { name: /Save/ })).toBeNull();
      expect(within(line).queryByRole("link", { name: /Download/ })).toBeNull();
    }
  });

  it("structured quotes keep every action, within their rights", async () => {
    const user = userEvent.setup();
    const { container } = await open();
    const [first, second] = container.querySelectorAll('[data-quote="record"]');
    expect(first.querySelector("[aria-hidden]")).toHaveTextContent("3"); // continues
    expect(first).toHaveTextContent("— Think Positive Always");
    expect(within(first).getByRole("button", { name: "Copy quote" })).toBeVisible();
    expect(within(first).getByRole("button", { name: "Save quote" })).toBeVisible();
    expect(within(first).getByRole("link", { name: "Download image" })).toHaveAttribute(
      "href",
      "/media/graphic.png",
    );
    expect(within(first).getByRole("link", { name: /^Quote page/ })).toHaveAttribute(
      "href",
      "/quotes/q/quote-1",
    );
    await user.click(within(first).getByRole("button", { name: "Share quote" }));
    expect(within(first).getByRole("link", { name: /WhatsApp/ })).toBeVisible();
    expect(within(first).getByRole("link", { name: /Pinterest/ })).toBeVisible();
    // No image rights: no Pinterest and no download.
    await user.click(within(second).getByRole("button", { name: "Share quote" }));
    expect(within(second).queryByRole("link", { name: /Pinterest/ })).toBeNull();
    expect(within(second).queryByRole("link", { name: "Download image" })).toBeNull();
    expect(second.className).toMatch(/border-gold-300/); // highlighted
  });

  it("shows one newsletter form per screen size", async () => {
    const { container } = await open();
    await waitFor(() =>
      expect(container.querySelector('[data-sidebar-section="newsletter_cta"]')).not.toBeNull(),
    );
    const sidebarForm = container.querySelector('[data-sidebar-section="newsletter_cta"]');
    const end = container.querySelector('[data-newsletter="article-end"]');
    expect(sidebarForm.className).toMatch(/hidden lg:block/); // wide screens only
    // The end panel carries the form below lg and a button to the sidebar form on lg.
    expect(
      within(end).getByRole("textbox", { name: /email/i }).closest("div.lg\\:hidden"),
    ).not.toBeNull();
    expect(
      within(end)
        .getByRole("button", { name: /Sign up for/ })
        .closest("[data-wide-only]"),
    ).not.toBeNull();
    expect(within(sidebarForm).getByText(CONSENT, { exact: false })).toBeInTheDocument();
  });

  it("sidebar: topics and Quote of the Day; related content never repeats itself", async () => {
    const { container } = await open();
    const sidebar = screen.getByRole("complementary", { name: "More to read" });
    expect(within(sidebar).getByRole("heading", { name: "Relevant topics" })).toBeVisible();
    expect(await within(sidebar).findByText("“Today is allowed to be gentle.”")).toBeVisible();
    const more = screen.getByRole("region", { name: "More quote collections" });
    expect(within(more).queryByRole("link", { name: collection.title })).toBeNull();
    expect(within(more).getAllByRole("link").length).toBeGreaterThan(0);
    expect(screen.getByRole("heading", { name: "Related articles" })).toBeVisible();
    expect(container.querySelector('[data-sidebar-section="resources"]')).toBeNull(); // empty
  });

  it("hides related sections when there is nothing related", async () => {
    await open(collection, { related_articles: [], related_collections: [] });
    expect(screen.queryByRole("heading", { name: "More quote collections" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Related articles" })).toBeNull();
  });

  it("landscape photos use the 16:10 frame; portrait graphics are shown whole", async () => {
    const { container, unmount } = await open();
    const frame = container.querySelector("article .aspect-\\[16\\/10\\]");
    expect(frame).not.toBeNull();
    unmount();
    const second = await open({ ...collection, slug: "portrait-collection", image: portrait });
    const box = second.container.querySelector('[data-orientation="portrait"]');
    expect(box.style.aspectRatio).toBe("1080 / 1350");
    expect(box.querySelector("img").className).toMatch(/object-contain/);
    expect(box.querySelector("img").className).not.toMatch(/object-cover/);
  });
});

describe("share menu placement", () => {
  const at = (left, top = 500, width = 40) => ({
    getBoundingClientRect: () => ({ left, top, width, height: 40 }),
  });
  it("stays on screen near either edge and below the header", () => {
    expect(menuPlacement(at(400), { width: 1024 })).toEqual({ x: "center", y: "above" });
    expect(menuPlacement(at(10), { width: 320 })).toEqual({ x: "start", y: "above" });
    expect(menuPlacement(at(280), { width: 320 })).toEqual({ x: "end", y: "above" });
    expect(menuPlacement(at(400, 150), { width: 1024 })).toEqual({ x: "center", y: "below" });
  });
});

describe("site header", () => {
  it("keeps search, log in and the menu button reachable by name at every size", async () => {
    renderApp("/quotes");
    await screen.findAllByRole("banner");
    const header = document.querySelector("header.sticky");
    expect(within(header).getByRole("link", { name: "Search articles" })).toBeInTheDocument();
    // The text is visually hidden only below 360px; the accessible name never changes.
    const login = within(header).getByRole("link", { name: "Log in" });
    expect(login.querySelector("span")).toHaveClass("max-[359px]:sr-only");
    expect(within(header).getByRole("button", { name: "Open menu" })).toBeInTheDocument();
    // The full menu only appears from 1280px; the row is sized to fit the content width.
    expect(within(header).getByRole("navigation", { name: "Main" })).toHaveClass(
      "hidden",
      "xl:block",
    );
  });
});
