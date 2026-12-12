import { describe, expect, it } from "vitest";
import { applyHead, brandedTitle, buildHead, renderHeadToString } from "./head";

describe("head builder", () => {
  it("defaults to noindex unless indexing is explicitly enabled", () => {
    const head = buildHead({ title: "About", path: "/about" });
    expect(head.meta.find((m) => m.name === "robots").content).toBe("noindex, nofollow");
    expect(head.title).toBe("About | Think Positive Always");
    expect(head.links[0].href).toMatch(/\/about$/);
  });

  it("never repeats the brand in a title", () => {
    // A CMS SEO title that already names the site keeps its own wording.
    const cms = "The Positive Reset | Free Daily Encouragement from Think Positive Always";
    expect(buildHead({ title: cms, path: "/newsletter" }).title).toBe(cms);
    expect(buildHead({ title: "Think Positive Always", path: "/" }).title).toBe(
      "Think Positive Always",
    );
    expect(brandedTitle("About us | think positive  always", "Think Positive Always")).toBe(
      "About us | think positive  always",
    );
    // Ordinary titles still get the brand once.
    expect(buildHead({ title: "About us", path: "/about" }).title).toBe(
      "About us | Think Positive Always",
    );
    expect(brandedTitle("Positive habits", "Think Positive Always")).toBe(
      "Positive habits | Think Positive Always",
    );
    // A custom site name (CMS setting) is respected, and an exact full title is untouched.
    expect(buildHead({ title: "Shop", siteName: "TPA" }).title).toBe("Shop | TPA");
    const exact = "Exact SEO Title | Think Positive Always";
    expect(buildHead({ title: "x", fullTitle: exact }).title).toBe(exact);
  });

  it("keeps special characters in titles and leaves the canonical off error pages", () => {
    expect(brandedTitle("Q&A: \"Calm\" <Mornings>", "Think Positive Always")).toBe(
      'Q&A: "Calm" <Mornings> | Think Positive Always',
    );
    const html = renderHeadToString(buildHead({ title: 'Q&A "x"', path: "/q" }));
    expect(html).toContain("<title>Q&amp;A &quot;x&quot; | Think Positive Always</title>");
    const notFound = buildHead({
      title: "Page not found",
      path: "/404",
      noIndex: true,
      noCanonical: true,
    });
    expect(notFound.links.some((l) => l.rel === "canonical")).toBe(false);
    expect(notFound.meta.some((m) => m.property === "og:url")).toBe(false);
    expect(buildHead({ title: "About", path: "/about" }).links[0].rel).toBe("canonical");
  });

  it("supports canonical overrides and article metadata", () => {
    const head = buildHead({
      title: "A",
      path: "/articles/a",
      canonicalUrl: "https://legacy.example/a",
      type: "article",
      article: { publishedTime: "2026-01-01", tags: ["x"], authors: ["TPA"] },
    });
    expect(head.links[0].href).toBe("https://legacy.example/a");
    expect(head.meta).toContainEqual({ property: "article:tag", content: "x" });
  });

  it("escapes values when serialising", () => {
    const html = renderHeadToString(
      buildHead({ title: 'Quotes "&" <tags>', jsonLd: { a: "</script>" } }),
    );
    expect(html).toContain(
      "<title>Quotes &quot;&amp;&quot; &lt;tags&gt; | Think Positive Always</title>",
    );
    expect(html).not.toContain("</script><");
  });

  it("replaces previous tags when applied on the client", () => {
    applyHead(buildHead({ title: "One" }));
    applyHead(buildHead({ title: "Two" }));
    expect(document.title).toBe("Two | Think Positive Always");
    expect(document.head.querySelectorAll('meta[name="description"]')).toHaveLength(1);
  });
});
