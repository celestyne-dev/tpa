import { createApiClient } from "./apiClient";

/**
 * Content API for the Flask `/api/v1` endpoints. Each method resolves to the
 * response envelope `{ data, meta }` and rejects with an ApiError.
 */
export function createContentApi(client = createApiClient()) {
  const get = (url, params) => client.get(url, { params }).then((res) => res.data);
  return {
    getSite: () => get("/site"),
    getTopics: (params) => get("/topics", params),
    getTopic: (slug) => get(`/topics/${encodeURIComponent(slug)}`),
    getArticles: (params) => get("/articles", params),
    getArticle: (slug) => get(`/articles/${encodeURIComponent(slug)}`),
    getQuotes: (params) => get("/quotes", params),
    getQuote: (slug) => get(`/quotes/${encodeURIComponent(slug)}`),
    getAuthors: () => get("/authors"),
    getAuthor: (slug, params) => get(`/authors/${encodeURIComponent(slug)}`, params),
    search: (params) => get("/search", params),
    getProducts: (params) => get("/shop/products", params),
    getProduct: (slug) => get(`/shop/products/${encodeURIComponent(slug)}`),
    getCollections: () => get("/shop/collections"),
    getCollection: (slug) => get(`/shop/collections/${encodeURIComponent(slug)}`),
    getCourses: (params) => get("/courses", params),
    getCourse: (slug) => get(`/courses/${encodeURIComponent(slug)}`),
    getLearningPaths: (params) => get("/learning-paths", params),
    getLearningPath: (slug) => get(`/learning-paths/${encodeURIComponent(slug)}`),
    // Quotes & Daily Inspiration Studio (published content only).
    quoteHome: (page) => get(`/quote-library/home/${page}`),
    quoteTerms: (kind) => get(`/quote-library/terms/${kind}`),
    quoteTerm: (kind, slug, params) =>
      get(`/quote-library/terms/${kind}/${encodeURIComponent(slug)}`, params),
    quoteRecord: (slug) => get(`/quote-library/quotes/${encodeURIComponent(slug)}`),
    quoteSearch: (params) => get("/quote-library/search", params),
    quoteSuggest: (q) => get("/quote-library/suggest", { q }),
    quoteDaily: () => get("/quote-library/daily"),
    quoteSlugs: () => get("/quote-library/slugs"),
    getPage: (path) => get("/pages/resolve", { path }),
    getPages: () => get("/pages"),
    getSitemap: () => get("/sitemap"),
    getMediaKit: () => get("/media-kit"),
    getMemberships: () => get("/memberships"),
    getRedirects: () => get("/redirects"),
    resolveRedirect: (path) => get("/redirects/resolve", { path }),
  };
}
