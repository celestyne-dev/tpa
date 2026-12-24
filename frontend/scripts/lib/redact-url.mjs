/**
 * A URL that is safe to print in build logs or keep in build metadata: no user name,
 * password, query string or fragment. PRERENDER_API_URL is an operator setting and could
 * carry credentials (http://user:secret@host/...) or a token in its query string.
 * Anything that doesn't parse as a URL is not printed at all.
 */
export function redactUrl(value) {
  let url;
  try {
    url = new URL(String(value));
  } catch {
    return "[invalid URL]";
  }
  const path = url.pathname === "/" ? "" : url.pathname.replace(/\/+$/, "");
  return `${url.protocol}//${url.host}${path}`;
}
