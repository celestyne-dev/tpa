import { describe, expect, it } from "vitest";
import { SCRIPT_ELEMENT } from "../../scripts/lib/html.mjs";
import { redactUrl } from "../../scripts/lib/redact-url.mjs";

describe("redactUrl (prerender logs and build metadata)", () => {
  it("keeps the scheme, host, port and path of an ordinary API URL", () => {
    expect(redactUrl("http://127.0.0.1:5000/api/v1")).toBe("http://127.0.0.1:5000/api/v1");
    expect(redactUrl("https://api.example.org/api/v1/")).toBe("https://api.example.org/api/v1");
    expect(redactUrl("https://api.example.org")).toBe("https://api.example.org");
  });

  it("drops credentials, query strings and fragments", () => {
    const out = redactUrl("https://deploy:s3cr3t@api.example.org:8443/api/v1?token=abc#frag");
    expect(out).toBe("https://api.example.org:8443/api/v1");
    expect(out).not.toMatch(/s3cr3t|deploy|token|abc|frag/);
    expect(redactUrl("http://user@host/x")).toBe("http://host/x");
  });

  it("never echoes input that is not a URL", () => {
    expect(redactUrl("not a url password=hunter2")).toBe("[invalid URL]");
    expect(redactUrl("")).toBe("[invalid URL]");
    expect(redactUrl(undefined)).toBe("[invalid URL]");
  });

  it("handles very long input without echoing it", () => {
    const long = `https://u:${"p".repeat(100000)}@h.example/${"a".repeat(1000)}`;
    const out = redactUrl(long);
    expect(out.startsWith("https://h.example/")).toBe(true);
    expect(out).not.toContain("ppp");
  });
});

describe("SCRIPT_ELEMENT (build verification)", () => {
  const scripts = (html) => [...html.matchAll(SCRIPT_ELEMENT)].map((m) => [m[1].trim(), m[2]]);

  it("finds ordinary and module scripts", () => {
    expect(scripts('<script type="module" src="/a.js"></script><script>x()</script>')).toEqual([
      ['type="module" src="/a.js"', ""],
      ["", "x()"],
    ]);
  });

  it("finds end tags with whitespace or attributes and any letter case", () => {
    expect(scripts("<script>a()</script >")).toEqual([["", "a()"]]);
    expect(scripts("<SCRIPT>b()</SCRIPT\n>")).toEqual([["", "b()"]]);
    expect(scripts("<Script>c()</script foo>")).toEqual([["", "c()"]]);
  });

  it("does not treat other tags as scripts", () => {
    expect(scripts("<scripts>x</scripts><noscript>y</noscript>")).toEqual([]);
  });

  it("stays fast on a large unterminated script", () => {
    const started = Date.now();
    expect(scripts(`<script>${"<".repeat(200000)}`)).toEqual([]);
    expect(Date.now() - started).toBeLessThan(2000);
  });
});
