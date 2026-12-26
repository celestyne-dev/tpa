import { createElement } from "react";
import { matchRoutes } from "react-router";
import { legacyAuthRoutes, policyPages, routes } from "@/config/navigation";
import {
  ARTICLE_LIST_QUERY,
  FEATURED_QUERY,
  LATEST_QUERY,
  articleListQuery,
  pageParam,
  quoteListQuery,
  topicArticlesQuery,
} from "@/data/queries";
import { AboutPage } from "@/pages/AboutPage";
import { AdvertisePage } from "@/pages/AdvertisePage";
import { AffiliateDisclosurePage } from "@/pages/AffiliateDisclosurePage";
import { ArticleDetailPage } from "@/pages/ArticleDetailPage";
import { ArticlesPage } from "@/pages/ArticlesPage";
import { AuthorPage } from "@/pages/AuthorPage";
import { AuthorsPage } from "@/pages/AuthorsPage";
import { ContactPage } from "@/pages/ContactPage";
import { CourseDetailPage } from "@/pages/CourseDetailPage";
import { CoursesPage } from "@/pages/CoursesPage";
import { LearningPathDetailPage } from "@/pages/LearningPathDetailPage";
import { LearningPathsPage } from "@/pages/LearningPathsPage";
import { MembershipPage } from "@/pages/MembershipPage";
import { FreeResourcesPage } from "@/pages/FreeResourcesPage";
import { HomePage } from "@/pages/HomePage";
import { NewsletterPage } from "@/pages/NewsletterPage";
import { CmsRoute } from "@/pages/CmsPage";
import { PartnerPage } from "@/pages/PartnerPage";
import { policyPage } from "@/pages/policyPages";
import { PrivacyPolicyPage } from "@/pages/PrivacyPolicyPage";
import { CollectionPage } from "@/pages/CollectionPage";
import { ProductPage } from "@/pages/ProductPage";
import { QuoteCollectionPage } from "@/pages/QuoteCollectionPage";
import { QuotesPage } from "@/pages/QuotesPage";
import { AffirmationsPage } from "@/pages/AffirmationsPage";
import { QuotePermalinkPage } from "@/pages/QuotePermalinkPage";
import { QuoteTermPage } from "@/pages/QuoteTermPage";
import { ResourceLibraryPage } from "@/pages/ResourceLibraryPage";
import { SearchPage } from "@/pages/SearchPage";
import { ShopPage } from "@/pages/ShopPage";
import { TermsPage } from "@/pages/TermsPage";
import { TopicPage } from "@/pages/TopicPage";
import { TopicsPage } from "@/pages/TopicsPage";
import { withCmsOverride } from "@/routes/cmsOverride";
import { LegacyAuthRedirect } from "@/routes/LegacyAuthRedirect";
import * as commerce from "@/routes/commerceRoutes";
import { fetchArticle, fetchArticles } from "@/store/slices/articlesSlice";
import { fetchAuthor, fetchAuthors } from "@/store/slices/authorsSlice";
import { fetchCourse, fetchCourses } from "@/store/slices/coursesSlice";
import { fetchLearningPath, fetchLearningPaths } from "@/store/slices/learningPathsSlice";
import { fetchMediaKit } from "@/store/slices/mediaKitSlice";
import { fetchMemberships } from "@/store/slices/membershipsSlice";
import { fetchPage } from "@/store/slices/pagesSlice";
import { fetchQuoteCollection, fetchQuoteCollections } from "@/store/slices/quotesSlice";
import { fetchQuoteData, quoteKeys } from "@/store/slices/quoteLibrarySlice";
import { fetchCollection, fetchProduct, fetchProducts } from "@/store/slices/productsSlice";
import { fetchSite } from "@/store/slices/siteSlice";
import { fetchTopic, fetchTopics } from "@/store/slices/topicsSlice";
import { normalisePath } from "@/utils/pagePath";

const QuoteTopicPage = () => createElement(QuoteTermPage, { kind: "category" });
const QuoteEmotionPage = () => createElement(QuoteTermPage, { kind: "emotion" });
const AffirmationCategoryPage = () => createElement(QuoteTermPage, { kind: "affirmation" });

/**
 * Public route table. `load` returns the thunks whose data a page needs; the
 * prerenderer awaits them before rendering so the static HTML contains the
 * full content. In the browser the same data is fetched by page hooks.
 */
export const routeTable = [
  {
    path: routes.home,
    Component: HomePage,
    load: () => [fetchPage({ path: "/" })],
  },
  {
    path: routes.articles,
    Component: ArticlesPage,
    load: () => [fetchTopics(), fetchArticles(FEATURED_QUERY), fetchArticles(ARTICLE_LIST_QUERY)],
  },
  {
    // Archive pages 2..N: real, prerendered URLs (page 1 is /articles).
    path: "/articles/page/:page",
    Component: ArticlesPage,
    load: ({ page }) => [
      fetchTopics(),
      fetchArticles(FEATURED_QUERY),
      fetchArticles(articleListQuery(pageParam(page) ?? 1)),
    ],
  },
  {
    path: "/articles/:slug",
    Component: ArticleDetailPage,
    load: ({ slug }) => [fetchArticle({ slug })],
  },
  // Quote collections (Admin › Quotes). A CMS page published at /quotes replaces the
  // built-in landing page; a path under /quotes that isn't a collection falls back to a
  // CMS page there (or a 404).
  {
    path: routes.quotes,
    Component: withCmsOverride(QuotesPage, routes.quotes),
    load: () => [
      fetchPage({ path: routes.quotes }),
      fetchQuoteData({ key: quoteKeys.home("quotes") }),
      fetchQuoteCollections(quoteListQuery(1)),
    ],
  },
  {
    path: "/quotes/page/:page",
    Component: QuotesPage,
    load: ({ page }) => [
      fetchQuoteData({ key: quoteKeys.home("quotes") }),
      fetchQuoteCollections(quoteListQuery(pageParam(page) ?? 1)),
    ],
  },
  // The structured quote library (collision-safe paths: /quotes/<slug> stays for
  // collections). Category and permalink pages are prerendered; indexing is decided by
  // the API (approved, non-empty categories only; quote pages noindex by default).
  {
    path: "/quotes/topics/:slug",
    Component: QuoteTopicPage,
    load: ({ slug }) => [fetchQuoteData({ key: quoteKeys.term("category", slug, 1) })],
  },
  {
    path: "/quotes/emotions/:slug",
    Component: QuoteEmotionPage,
    load: ({ slug }) => [fetchQuoteData({ key: quoteKeys.term("emotion", slug, 1) })],
  },
  {
    path: "/quotes/q/:slug",
    Component: QuotePermalinkPage,
    load: ({ slug }) => [fetchQuoteData({ key: quoteKeys.quote(slug) })],
  },
  {
    path: routes.affirmations,
    Component: withCmsOverride(AffirmationsPage, routes.affirmations),
    load: () => [
      fetchPage({ path: routes.affirmations }),
      fetchQuoteData({ key: quoteKeys.home("affirmations") }),
    ],
  },
  {
    path: "/affirmations/:slug",
    Component: AffirmationCategoryPage,
    load: ({ slug }) => [fetchQuoteData({ key: quoteKeys.term("affirmation", slug, 1) })],
  },
  {
    path: "/quotes/:slug",
    Component: QuoteCollectionPage,
    load: ({ slug }, pathname) => [
      fetchQuoteCollection({ slug }),
      fetchPage({ path: normalisePath(pathname) }),
    ],
  },
  // All topics, grouped as in the header menu (/topics#mindset, …).
  { path: routes.topics, Component: TopicsPage, load: () => [fetchTopics()] },
  {
    path: "/topics/:slug",
    Component: TopicPage,
    load: ({ slug }) => [
      fetchTopic({ slug }),
      fetchTopics(),
      fetchArticles(topicArticlesQuery(slug)),
    ],
  },
  {
    path: "/topics/:slug/page/:page",
    Component: TopicPage,
    load: ({ slug, page }) => [
      fetchTopic({ slug }),
      fetchTopics(),
      fetchArticles(topicArticlesQuery(slug, pageParam(page) ?? 1)),
    ],
  },
  { path: routes.authors, Component: AuthorsPage, load: () => [fetchAuthors()] },
  {
    path: "/authors/:slug",
    Component: AuthorPage,
    load: ({ slug }) => [fetchAuthor({ slug, page: 1 })],
  },
  {
    path: "/authors/:slug/page/:page",
    Component: AuthorPage,
    load: ({ slug, page }) => [fetchAuthor({ slug, page: pageParam(page) ?? 1 })],
  },
  // Site search: a noindex shell; results load in the browser.
  { path: routes.search, Component: SearchPage },
  { path: routes.shop, Component: ShopPage, load: () => [fetchProducts()] },
  { path: routes.resources, Component: ResourceLibraryPage, load: () => [fetchProducts()] },
  { path: routes.courses, Component: CoursesPage, load: () => [fetchCourses()] },
  { path: routes.membership, Component: MembershipPage, load: () => [fetchMemberships()] },
  {
    path: "/courses/:slug",
    Component: CourseDetailPage,
    load: ({ slug }) => [fetchCourse({ slug })],
  },
  { path: routes.learningPaths, Component: LearningPathsPage, load: () => [fetchLearningPaths()] },
  {
    path: "/learning-paths/:slug",
    Component: LearningPathDetailPage,
    load: ({ slug }) => [fetchLearningPath({ slug })],
  },
  {
    path: "/shop/collections/:slug",
    Component: CollectionPage,
    load: ({ slug }) => [fetchCollection({ slug })],
  },
  {
    path: "/shop/:productSlug",
    Component: ProductPage,
    load: ({ productSlug }) => [fetchProduct({ slug: productSlug })],
  },
  // Private customer pages: rendered as shells (no customer data is ever prerendered).
  ...[
    [routes.cart, commerce.CartRoute],
    [routes.checkout, commerce.CheckoutRoute],
    [routes.checkoutComplete, commerce.CheckoutCompleteRoute],
    [routes.purchases, commerce.PurchasesRoute],
    [routes.account, commerce.AccountRoute],
    [routes.accountLibrary, commerce.AccountLibraryRoute],
    [routes.savedQuotes, commerce.SavedQuotesRoute],
    [routes.accountOrders, commerce.AccountOrdersRoute],
    [routes.accountSettings, commerce.AccountSettingsRoute],
    [routes.accountMembership, commerce.AccountMembershipRoute],
    [routes.signIn, commerce.SignInRoute],
    [routes.register, commerce.RegisterRoute],
    [routes.verifyEmail, commerce.VerifyEmailRoute],
    [routes.forgotPassword, commerce.ForgotPasswordRoute],
    [routes.resetPassword, commerce.ResetPasswordRoute],
    ...Object.keys(legacyAuthRoutes).map((path) => [path, LegacyAuthRedirect]),
    [routes.newsletterConfirm, commerce.NewsletterConfirmRoute],
    [routes.newsletterPreferences, commerce.NewsletterPreferencesRoute],
    [routes.newsletterUnsubscribe, commerce.NewsletterUnsubscribeRoute],
    [routes.resourceAccess, commerce.ResourceAccessRoute],
    // Learners: client-only shells (/learn/*, /certificates/*); never prerendered with data.
    [routes.accountLearning, commerce.AccountLearningRoute],
    [routes.notebook, commerce.NotebookRoute],
    [routes.assessmentHistory, commerce.AssessmentHistoryRoute],
    [routes.learnSearch, commerce.LearningSearchRoute],
    ["/learn/:courseSlug", commerce.LearnCourseRoute],
    ["/learn/:courseSlug/assessments/:assessmentId", commerce.LearnAssessmentRoute],
    ["/learn/:courseSlug/assignments/:assignmentId", commerce.LearnAssignmentRoute],
    ["/learn/:courseSlug/:lessonSlug", commerce.LearnLessonRoute],
    ["/certificates/:code", commerce.CertificateRoute],
  ].map(([path, Component]) => ({ path, Component, private: true })),
  {
    path: routes.freeResources,
    Component: withCmsOverride(FreeResourcesPage, routes.freeResources),
    // Products too, so the published free titles and their links are in the prerendered
    // HTML (the public API lists published products only; the page shows free ones).
    load: () => [
      fetchArticles(LATEST_QUERY),
      fetchProducts(),
      fetchPage({ path: routes.freeResources }),
    ],
  },
  ...[
    [routes.newsletter, NewsletterPage],
    [routes.partner, PartnerPage],
    [routes.contact, ContactPage],
    [routes.privacy, PrivacyPolicyPage],
    [routes.terms, TermsPage],
    [routes.affiliate, AffiliateDisclosurePage],
    ...policyPages.map((p) => [p.path, policyPage(p.key)]),
  ].map(([path, Page]) => ({
    path,
    Component: withCmsOverride(Page, path),
    load: () =>
      path === routes.partner ? [fetchPage({ path }), fetchMediaKit()] : [fetchPage({ path })],
  })),
  {
    path: routes.advertise,
    Component: withCmsOverride(AdvertisePage, routes.advertise),
    load: () => [fetchMediaKit(), fetchPage({ path: routes.advertise })],
  },
  {
    path: routes.about,
    Component: withCmsOverride(AboutPage, routes.about),
    load: () => [fetchTopics(), fetchMediaKit(), fetchPage({ path: routes.about })],
  },
  {
    path: "*",
    Component: CmsRoute,
    load: (_params, pathname) => {
      const path = normalisePath(pathname);
      return path && path !== "/" ? [fetchPage({ path })] : [];
    },
  },
];

/** Thunks to dispatch before rendering `pathname` (site settings are always needed). */
export function getRouteLoaders(pathname) {
  const matches = matchRoutes(routeTable, pathname) ?? [];
  const match = matches[matches.length - 1];
  const extra = match?.route.load ? match.route.load(match.params, pathname) : [];
  return [fetchSite(), ...extra];
}
