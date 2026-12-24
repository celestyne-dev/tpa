import { describe, expect, it } from "vitest";
import { SCRIPT_ELEMENT } from "../../scripts/lib/html.mjs";
import { redactText, redactUrl } from "../../scripts/lib/redact-url.mjs";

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

describe("redactText (prerender error messages)", () => {
  const url = "http://ci:s3cr3t@127.0.0.1:5999/api/v1?token=abc";

  it("removes the configured URL as Node's fetch repeats it in errors", () => {
    const message = `Request cannot be constructed from a URL that includes credentials: ${url}/health`;
    const out = redactText(message, url);
    expect(out).toBe(
      "Request cannot be constructed from a URL that includes credentials: http://127.0.0.1:5999/api/v1/health",
    );
    expect(out).not.toMatch(/s3cr3t|token=abc/);
  });

  it("strips credentials from any other URL in the text", () => {
    expect(redactText("failed for https://a:b@other.example/x", undefined)).toBe(
      "failed for https://other.example/x",
    );
  });

  it("leaves ordinary messages alone and copes with empty input", () => {
    expect(redactText("fetch failed", url)).toBe("fetch failed");
    expect(redactText(undefined, url)).toBe("");
  });

  it("stays fast on long hostile input", () => {
    const started = Date.now();
    redactText(`http://${"a".repeat(200000)}`, url);
    redactText("x://" + "a:".repeat(100000), url);
    expect(Date.now() - started).toBeLessThan(2000);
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
