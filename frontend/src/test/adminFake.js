import { vi } from "vitest";
import { ApiError } from "@/services/apiClient";
import { createBuilderFake } from "./builderFake";
import { COMMERCE_PERMS, createCommerceAdminFake } from "./commerceFake";
import { ASSIGNMENT_PERMS, BANK_PERMS, createAssessmentAdminFake } from "./assessmentFake";
import { COURSE_PERMS, createCourseAdminFake } from "./courseFake";
import {
  audienceFake,
  commerceFake,
  learningFake,
  membershipAnalyticsFake,
  overviewFake,
  trafficFake,
} from "./analyticsFake";
import { MEMBERSHIP_PERMS, createMembershipAdminFake } from "./membershipFake";
import { NEWSLETTER_EDITING, NEWSLETTER_PERMS, createNewsletterAdminFake } from "./newsletterFake";
import {
  PARTNERSHIP_PERMS,
  PARTNERSHIP_ROLES,
  createPartnershipAdminFake,
} from "./partnershipFake";
import { createSocialAdminFake } from "./socialFake";

// Mirrors backend/app/auth/permissions.py (available permissions only, plus sensitive ones).
const ARTICLES = ["articles.view", "articles.create", "articles.edit_own", "articles.edit_any"];
const ALL = [
  "dashboard.view",
  "analytics.view",
  ...ARTICLES,
  "articles.submit_review",
  "articles.approve",
  "articles.publish",
  "articles.unpublish",
  "articles.archive",
  "articles.delete",
  "topics.manage",
  "tags.manage",
  "authors.manage",
  "media.view",
  "media.upload",
  "media.edit",
  "media.replace",
  "media.delete",
  "articles.view_revisions",
  "articles.restore_revisions",
  "articles.preview",
  "homepage.view",
  "homepage.edit",
  "homepage.publish",
  "pages.view",
  "pages.edit",
  "pages.create",
  "pages.publish",
  "reusable_sections.manage",
  "branding.manage",
  "announcements.manage",
  "navigation.manage",
  "settings.manage",
  "settings.technical",
  "seo.manage",
  "seo.view",
  "redirects.manage",
  "publishing.view",
  "publishing.manage",
  "users.view",
  "users.manage",
  "roles.manage",
  "roles.assign",
  "audit.view",
  "storage.view",
  ...COURSE_PERMS,
  ...ASSIGNMENT_PERMS,
  ...BANK_PERMS,
  ...MEMBERSHIP_PERMS,
  ...COMMERCE_PERMS,
  ...NEWSLETTER_PERMS,
  ...PARTNERSHIP_PERMS,
  "social.view",
  "social.publish",
  "social.connect",
];

export const ROLE_PERMS = {
  super_admin: ALL,
  partnerships_manager: PARTNERSHIP_ROLES.partnerships_manager,
  editor: [
    "dashboard.view",
    ...ARTICLES,
    "articles.submit_review",
    "articles.approve",
    "articles.publish",
    "articles.unpublish",
    "articles.archive",
    "topics.manage",
    "tags.manage",
    "authors.manage",
    "media.view",
    "media.upload",
    "media.edit",
    "media.replace",
    "articles.view_revisions",
    "articles.restore_revisions",
    "articles.preview",
    "seo.view",
    "publishing.view",
    "pages.view",
    "pages.edit",
    "homepage.view",
    "homepage.edit",
    // Batch 09: editors author and publish courses (like the backend's Editor role).
    "courses.view",
    "courses.create",
    "courses.edit",
    "courses.publish",
    "courses.archive",
    "courses.manage_curriculum",
    "courses.manage_assessments",
    // Batch 09.1: lesson drafts and revisions.
    "courses.view_drafts",
    "courses.edit_drafts",
    "courses.publish_lessons",
    "courses.view_revisions",
    "courses.restore_revisions",
    // Batch 09.2: assignments (no grading exceptions) and question banks.
    ...ASSIGNMENT_PERMS.filter((p) => p !== "assignments.manage_exceptions"),
    ...BANK_PERMS,
  ],
  moderator: [
    "dashboard.view",
    "articles.view",
    "articles.unpublish",
    "articles.archive",
    "media.view",
    "pages.view",
    "homepage.view",
    "articles.view_revisions",
    "articles.preview",
    "publishing.view",
  ],
  analyst: [
    "dashboard.view",
    "memberships.view_reports",
    "analytics.view",
    "articles.view",
    "media.view",
    "articles.preview",
    "seo.view",
    "publishing.view",
    "courses.view",
    "courses.view_reports",
    "assignments.view",
    "assignments.view_reports",
  ],
  content_writer: [
    "dashboard.view",
    "articles.create",
    "articles.edit_own",
    "articles.submit_review",
    "media.view",
    "media.upload",
    "articles.view_revisions",
    "articles.restore_revisions",
    "articles.preview",
  ],
  content_editor: [
    "dashboard.view",
    ...ARTICLES,
    "articles.submit_review",
    "media.view",
    "media.upload",
    "media.edit",
    "articles.view_revisions",
    "articles.restore_revisions",
    "articles.preview",
    // Courses: authoring and lesson drafts, no publishing (like the backend role).
    "courses.view",
    "courses.create",
    "courses.edit",
    "courses.manage_curriculum",
    "courses.manage_assessments",
    "courses.view_drafts",
    "courses.edit_drafts",
    "courses.view_revisions",
  ],
  administrator: ALL.filter(
    (p) =>
      ![
        "roles.manage",
        "roles.assign",
        "settings.technical",
        "payments.configure",
        "refunds.issue",
        "finance.export",
        "social.connect",
      ].includes(p),
  ),
  product_manager: [
    "dashboard.view",
    "memberships.view",
    "memberships.manage",
    ...COMMERCE_PERMS.filter((p) => p.startsWith("products.")),
    "media.view",
    "media.upload",
    "media.edit",
  ],
  orders_manager: [
    "dashboard.view",
    "products.view",
    "orders.view",
    "orders.manage",
    "orders.export",
    "refunds.issue",
    "customers.view",
    "customers.support",
    "entitlements.view",
    "entitlements.manage",
    "downloads.audit",
    "payments.view_events",
  ],
  customer_support: [
    "dashboard.view",
    "memberships.view",
    "memberships.manage_subscriptions",
    "products.view",
    "orders.view",
    "customers.view",
    "customers.support",
    "entitlements.view",
    "downloads.audit",
  ],
  finance_manager: [
    "dashboard.view",
    "products.view",
    "orders.view",
    "orders.export",
    "refunds.issue",
    "payments.view_events",
    "finance.view",
    "finance.export",
    "memberships.view_reports",
    ...PARTNERSHIP_ROLES.finance_manager.filter((p) => p !== "dashboard.view"),
  ],
  website_manager: [
    "dashboard.view",
    "homepage.view",
    "homepage.edit",
    "homepage.publish",
    "pages.view",
    "pages.edit",
    "pages.create",
    "pages.publish",
    "reusable_sections.manage",
    "branding.manage",
    "announcements.manage",
    "navigation.manage",
    "settings.manage",
    "media.view",
    "media.upload",
    "publishing.view",
  ],
  marketing_manager: [
    "social.view",
    "social.publish",
    "dashboard.view",
    "analytics.view",
    "homepage.view",
    "announcements.manage",
    ...NEWSLETTER_EDITING,
    "subscribers.view",
    "lead_magnets.manage",
  ],
  newsletter_manager: [
    "dashboard.view",
    ...NEWSLETTER_PERMS.filter((p) => p !== "email_settings.manage"),
  ],
  // A specialised role without dashboard access, used to test landing routes.
  pages_only: ["pages.view"],
  // Batch 09.2 test roles: an assessor who grades but can't release grades, and a
  // question-bank reader who must never receive answer keys.
  course_assessor: [
    "dashboard.view",
    "assignments.view",
    "assignments.view_submissions",
    "assignments.grade",
  ],
  bank_viewer: ["dashboard.view", "question_banks.view"],
};

/** Simplified mirror of article_admin.capabilities() for the fake API. */
export function articleCan(article, permissions = ALL, userId = 1) {
  const has = (p) => permissions.includes(p);
  const owner = article.created_by?.id === userId;
  const { status } = article;
  return {
    edit: has("articles.edit_any") || (has("articles.edit_own") && owner && status === "draft"),
    submit:
      has("articles.submit_review") &&
      (owner || has("articles.edit_any")) &&
      status === "draft" &&
      article.review_status !== "submitted",
    approve: has("articles.approve") && article.review_status === "submitted",
    publish: has("articles.publish") && ["draft", "scheduled"].includes(status),
    unpublish: has("articles.unpublish") && ["published", "scheduled"].includes(status),
    archive: has("articles.archive") && status !== "archived",
    restore: has("articles.archive") && status === "archived",
    delete: has("articles.delete") && !article.slug_locked && status === "draft",
    publish_changes:
      has("articles.publish") && status === "published" && article.has_pending_changes,
    discard_changes:
      Boolean(article.has_pending_changes) &&
      (has("articles.edit_any") || (has("articles.edit_own") && owner && status === "draft")),
    view_revisions: has("articles.view_revisions"),
    restore_revision:
      has("articles.restore_revisions") &&
      (has("articles.edit_any") || (has("articles.edit_own") && owner && status === "draft")),
    preview: has("articles.preview"),
    edit_slug: !article.first_published_at || has("seo.manage"),
    edit_indexing: has("seo.manage"),
    save_live: has("articles.publish"),
  };
}

export function adminUser(role = "super_admin") {
  return {
    id: 1,
    email: `${role}@example.org`,
    display_name: `Test ${role}`,
    status: "active",
    roles: [role],
    permissions: ROLE_PERMS[role],
  };
}

const unauthorized = () =>
  Promise.reject(
    new ApiError({
      status: 401,
      code: "authentication_required",
      message: "Authentication is required.",
    }),
  );

export function makeMedia(overrides = {}) {
  return {
    id: 3,
    filename: "calm-lake",
    title: "Calm lake",
    alt_text: "A calm lake at dawn",
    caption: "",
    credit: "",
    source_url: null,
    url: "/media/abc/v1/calm-lake-1280.jpg",
    thumbnail_url: "/media/abc/v1/calm-lake-320.webp",
    mime_type: "image/jpeg",
    width: 1600,
    height: 1000,
    size_bytes: 250000,
    status: "active",
    managed: true,
    usage_count: 1,
    missing_alt: false,
    focal_point: { x: 0.5, y: 0.5 },
    created_at: "2026-10-20T10:00:00.000Z",
    updated_at: "2026-10-20T10:00:00.000Z",
    ...overrides,
  };
}

export function mediaDetail(item) {
  return {
    ...item,
    version: item.version ?? 1,
    original: {
      filename: `${item.filename}.jpg`,
      mime_type: "image/jpeg",
      size_bytes: 400000,
      retained: true,
    },
    variants: [
      {
        preset: "responsive",
        format: "webp",
        width: 320,
        height: 200,
        size_bytes: 12000,
        url: item.thumbnail_url,
      },
      {
        preset: "responsive",
        format: "jpeg",
        width: 1280,
        height: 800,
        size_bytes: 140000,
        url: item.url,
      },
    ],
    variants_size_bytes: 152000,
    image: { src: item.url, alt: item.alt_text, width: item.width, height: item.height },
    usage: item.usage_count
      ? [{ type: "article", id: 7, label: "Finding Calm", field: "featured image", public: false }]
      : [],
  };
}

export function makeArticle(overrides = {}) {
  return {
    id: 7,
    title: "Finding Calm",
    slug: "finding-calm",
    status: "draft",
    featured: false,
    is_public: false,
    published_at: null,
    updated_at: "2026-10-20T10:00:00.000Z",
    author: { id: 1, display_name: "TPA Editorial" },
    primary_topic: { id: 1, name: "Positive Mindset" },
    source: "original",
    subtitle: null,
    excerpt: "Small habits.",
    body: [{ type: "paragraph", text: "Hello world." }],
    author_id: 1,
    primary_topic_id: 1,
    secondary_topic_ids: [],
    tag_ids: [],
    featured_image_id: 3,
    social_image_id: null,
    seo_title: null,
    meta_description: null,
    canonical_url: null,
    noindex: false,
    original_url: null,
    original_slug: null,
    slug_locked: false,
    review_status: "none",
    lock_version: 1,
    has_pending_changes: false,
    pending_fields: [],
    social_title: null,
    social_description: null,
    submitted_at: null,
    approved_at: null,
    created_by: { id: 1, display_name: "Site Owner" },
    ...overrides,
  };
}

export const CATALOGUE = [
  {
    name: "Articles",
    permissions: [
      { key: "articles.view", label: "View all articles", available: true, sensitive: false },
      { key: "articles.create", label: "Create articles", available: true, sensitive: false },
      { key: "articles.edit_own", label: "Edit own drafts", available: true, sensitive: false },
      { key: "articles.edit_any", label: "Edit any article", available: true, sensitive: false },
      { key: "articles.publish", label: "Publish articles", available: true, sensitive: false },
    ],
  },
  {
    name: "Digital products",
    permissions: [
      { key: "products.view", label: "View products", available: false, sensitive: false },
    ],
  },
  {
    name: "Users, roles & audit",
    permissions: [
      { key: "users.view", label: "View users", available: true, sensitive: false },
      { key: "roles.manage", label: "Manage roles", available: true, sensitive: true },
    ],
  },
];

const role = (id, name, label, kind, permissions, extra = {}) => ({
  id,
  name,
  label,
  description: `${label} role.`,
  kind,
  is_active: true,
  is_protected: kind === "system",
  grants_all: false,
  permissions,
  planned_permissions: [],
  user_count: 1,
  updated_at: "2026-10-20T10:00:00.000Z",
  ...extra,
});

export function makeRoles() {
  return [
    role(1, "super_admin", "Super Admin", "system", ALL, { grants_all: true }),
    role(2, "editor", "Editor", "system", ROLE_PERMS.editor),
    role(3, "moderator", "Moderator", "system", ROLE_PERMS.moderator),
    role(4, "analyst", "Analyst", "system", ROLE_PERMS.analyst),
    role(5, "content_writer", "Content Writer", "template", ROLE_PERMS.content_writer, {
      user_count: 0,
    }),
    role(6, "product_manager", "Product Manager", "template", ["dashboard.view"], {
      user_count: 0,
      planned_permissions: ["products.view"],
    }),
    role(7, "old_reviewers", "Old Reviewers", "custom", ["articles.view"], {
      is_active: false,
      user_count: 0,
    }),
  ];
}

/** In-memory admin API double. `role` null means "not signed in". */
const VALID_TOKEN = "valid-link-token-0123456789abcdef";
export { VALID_TOKEN };

export function createFakeAdminApi({ role = "super_admin", article = makeArticle() } = {}) {
  let user = role ? adminUser(role) : null;
  let current = article;
  let roles = makeRoles();
  let media = [
    makeMedia(),
    makeMedia({ id: 4, filename: "old-sign", title: "Old sign", status: "archived" }),
  ];
  let redirects = [
    {
      id: 1,
      source_path: "/2019/05/old-post",
      destination: "/articles/finding-calm",
      status_code: 301,
      is_active: true,
      origin: "import",
      note: "",
      updated_at: "2026-10-20T10:00:00.000Z",
    },
  ];
  const jobs = [
    {
      id: 2,
      status: "failed",
      reasons: ["article_published"],
      attempts: 3,
      max_attempts: 3,
      created_at: "2026-10-21T10:00:00.000Z",
      duration_seconds: 12.5,
      error: "The build command failed (exit code 1).",
      log_tail: "vite build failed",
      release: null,
      details: { failure: { category: "permission", retry: false } },
    },
    {
      id: 1,
      status: "succeeded",
      reasons: ["manual_request"],
      attempts: 1,
      max_attempts: 3,
      created_at: "2026-10-20T10:00:00.000Z",
      finished_at: "2026-10-20T10:01:00.000Z",
      duration_seconds: 48.2,
      release: "20261020-100000-job1",
      error: null,
      log_tail: "built",
    },
  ];
  let revisions = [
    {
      id: 12,
      number: 2,
      kind: "manual",
      summary: "Changed title",
      editor: { id: 1, display_name: "Site Owner" },
      updated_at: "2026-10-21T10:00:00.000Z",
    },
    {
      id: 11,
      number: 1,
      kind: "manual",
      summary: "Created",
      editor: { id: 1, display_name: "Site Owner" },
      updated_at: "2026-10-20T10:00:00.000Z",
    },
  ];
  const ok = (data, meta) => Promise.resolve({ data, meta });
  // Articles carry server-computed capabilities for the signed-in user.
  const withCan = (a) => ({ ...a, can: articleCan(a, user?.permissions ?? [], user?.id) });
  const settings = {
    groups: [
      {
        name: "Branding",
        settings: [
          {
            key: "site.name",
            label: "Site name",
            type: "string",
            max_length: 80,
            help: "",
            value: "Think Positive Always",
            is_default: true,
          },
          {
            key: "branding.logo_media_id",
            label: "Logo image",
            type: "media",
            max_length: 200,
            help: "Optional.",
            value: null,
            is_default: true,
          },
          {
            key: "branding.palette",
            label: "Colour palette",
            type: "choice",
            max_length: 40,
            help: "",
            value: "classic",
            is_default: true,
            choices: [
              { value: "classic", label: "Classic: ivory, sage and gold" },
              { value: "evergreen", label: "Evergreen: deeper greens" },
              { value: "golden_hour", label: "Golden hour: warmer gold accents" },
            ],
          },
        ],
      },
      {
        name: "Announcements",
        settings: [
          {
            key: "announcements.label",
            label: "Announcement label",
            type: "string",
            max_length: 24,
            help: "Optional short label shown before every announcement.",
            value: "",
            is_default: true,
          },
        ],
      },
      {
        name: "Footer",
        settings: [
          {
            key: "footer.text",
            label: "Footer introduction",
            type: "text",
            max_length: 400,
            help: "",
            value: "Encouragement.",
            is_default: true,
          },
          {
            key: "footer.copyright",
            label: "Copyright line",
            type: "string",
            max_length: 160,
            help: "{year} and {site_name} are filled in automatically.",
            value: "© {year} {site_name}. All rights reserved.",
            is_default: true,
          },
        ],
      },
      {
        name: "Header",
        settings: [
          {
            key: "header.cta_label",
            label: "Header button label",
            type: "string",
            max_length: 30,
            help: "",
            value: "Newsletter",
            is_default: true,
          },
        ],
      },
      {
        name: "Contact",
        settings: [
          {
            key: "contact.email",
            label: "Contact email",
            type: "email",
            max_length: 254,
            help: "",
            value: "",
            is_default: true,
          },
        ],
      },
    ],
  };

  return {
    onSessionExpired: vi.fn(),
    auth: {
      me: vi.fn(() => (user ? ok({ user }) : unauthorized())),
      login: vi.fn(({ email, password }) => {
        if (password === "Correct-Horse-Battery-9" && email === "mfa@example.org") {
          return ok({ mfa_required: true, mfa_token: "challenge-token" });
        }
        if (password === "Correct-Horse-Battery-9") {
          user = { ...adminUser("editor"), email };
          return ok({ user });
        }
        return Promise.reject(
          new ApiError({
            status: 401,
            code: "authentication_failed",
            message: "Invalid email or password.",
          }),
        );
      }),
      logout: vi.fn(() => {
        user = null;
        return ok({ logged_out: true });
      }),
      changePassword: vi.fn(() => ok({ user })),
      // Two-step sign-in: "mfa@example.org" is enrolled (code 123456 signs in).
      verifyMfa: vi.fn(({ code }) => {
        if (code === "123456") {
          user = { ...adminUser("editor"), email: "mfa@example.org", mfa_enabled: true };
          return ok({ user });
        }
        return Promise.reject(
          new ApiError({
            status: 401,
            code: "authentication_failed",
            message: "That code isn't valid. Check your authenticator app.",
          }),
        );
      }),
      mfaStatus: vi.fn(() =>
        ok({ enabled: false, enabled_at: null, recovery_codes_left: 0, required: false }),
      ),
      mfaSetup: vi.fn(() =>
        ok({
          setup_key: "ABCD EFGH IJKL MNOP QRST UVWX YZ23 4567",
          otpauth_uri: "otpauth://totp/TPA:editor%40example.org?secret=ABCD",
          account: "editor@example.org",
          issuer: "TPA",
        }),
      ),
      mfaEnable: vi.fn(() =>
        ok({
          enabled: true,
          enabled_at: "2026-11-03T10:00:00.000Z",
          recovery_codes_left: 10,
          required: false,
          recovery_codes: Array.from({ length: 10 }, (_v, i) => `abcde-fgh${i}k`),
        }),
      ),
      mfaDisable: vi.fn(() =>
        ok({ enabled: false, enabled_at: null, recovery_codes_left: 0, required: false }),
      ),
      mfaRecoveryCodes: vi.fn(() => ok({ enabled: true, recovery_codes: ["new01-codes"] })),
      verifyInvitation: vi.fn((token) =>
        token === VALID_TOKEN
          ? ok({
              email: "invitee@example.org",
              display_name: "Invitee",
              roles: ["editor"],
              expires_at: "2026-10-25T10:00:00.000Z",
            })
          : Promise.reject(
              new ApiError({ status: 400, code: "link_invalid", message: "This link is invalid." }),
            ),
      ),
      acceptInvitation: vi.fn(({ display_name }) => {
        user = { ...adminUser("editor"), email: "invitee@example.org", display_name };
        return ok({ user });
      }),
      verifyPasswordReset: vi.fn((token) =>
        token === VALID_TOKEN
          ? ok({ email: "writer@example.org", expires_at: "2026-10-22T10:00:00.000Z" })
          : Promise.reject(
              new ApiError({ status: 400, code: "link_invalid", message: "This link is invalid." }),
            ),
      ),
      completePasswordReset: vi.fn(() => ok({ reset: true })),
    },
    traffic: trafficFake(),
    commerceAnalytics: commerceFake(),
    learningAnalytics: learningFake(),
    membershipAnalytics: membershipAnalyticsFake(),
    audienceAnalytics: audienceFake(),
    analyticsOverview: overviewFake(user?.permissions ?? []),
    analyticsExportUrl: (report, params = {}) =>
      `/api/v1/admin/analytics/export?${new URLSearchParams({ report, ...params }).toString()}`,
    commerceAnalyticsExportUrl: (params = {}) =>
      `/api/v1/admin/analytics/commerce/export?${new URLSearchParams(params).toString()}`,
    analytics: vi.fn(() =>
      ok({
        articles_by_status: { draft: 1, scheduled: 0, published: 5, archived: 0 },
        published_by_topic: [{ topic: "Positive Mindset", count: 3 }],
        published_by_month: [{ month: "2026-09", count: 5 }],
        note: "Traffic analytics arrive later.",
      }),
    ),
    dashboard: vi.fn(() =>
      ok({
        articles: ARTICLES.some((p) => user?.permissions.includes(p))
          ? { total: 6, draft: 1, scheduled: 0, published: 5, archived: 0 }
          : null,
        topics_total: 8,
        authors_total: 1,
        tags_total: 18,
        recent_articles: ARTICLES.some((p) => user?.permissions.includes(p))
          ? [makeArticle()]
          : null,
        recent_audit: user?.permissions.includes("audit.view")
          ? [
              {
                id: 1,
                action: "auth.login",
                resource_type: "user",
                resource_id: "1",
                details: {},
                actor: { id: 1, display_name: "Owner" },
                created_at: "2026-10-20T10:00:00.000Z",
              },
            ]
          : null,
        publishing: {
          last_build_at: null,
          build_manifest_found: false,
          latest_public_change_at: null,
          rebuild_required: false,
          scheduled_due_count: 0,
          rebuild_command: "./scripts/build-production.sh",
        },
      }),
    ),
    articles: {
      list: vi.fn((params = {}) => {
        const rows = [
          current,
          makeArticle({
            id: 8,
            title: "Quiet Confidence",
            slug: "quiet-confidence",
            status: "published",
          }),
        ];
        const filtered = params.status ? rows.filter((r) => r.status === params.status) : rows;
        return ok(filtered, {
          pagination: {
            page: 1,
            page_size: 20,
            total: filtered.length,
            total_pages: 1,
            has_next: false,
            has_prev: false,
          },
          counts: { draft: 1, scheduled: 0, published: 1, archived: 0 },
        });
      }),
      get: vi.fn(() => ok(withCan(current))),
      create: vi.fn((body) => {
        current = makeArticle({ ...body, id: 9, created_by: { id: user.id } });
        return ok(withCan(current));
      }),
      update: vi.fn((id, body) => {
        // eslint-disable-next-line no-unused-vars
        const { mode, lock_version, change_summary, ...content } = body;
        current = {
          ...current,
          ...content,
          lock_version: (current.lock_version ?? 1) + 1,
          updated_at: new Date().toISOString(),
        };
        return Promise.resolve({ data: withCan(current), meta: { save_result: "saved" } });
      }),
      submit: vi.fn(() => {
        current = { ...current, review_status: "submitted", updated_at: new Date().toISOString() };
        return ok(withCan(current));
      }),
      approve: vi.fn(() => {
        current = { ...current, review_status: "approved", updated_at: new Date().toISOString() };
        return ok(withCan(current));
      }),
      remove: vi.fn(() => ok({ deleted: true })),
      publishChanges: vi.fn(() => {
        current = { ...current, has_pending_changes: false, pending_fields: [] };
        return ok(withCan(current));
      }),
      discardChanges: vi.fn(() => {
        current = { ...current, has_pending_changes: false, pending_fields: [] };
        return ok(withCan(current));
      }),
      revisions: vi.fn(() => ok(revisions)),
      revision: vi.fn((id, rid) => ok({ ...revisions.find((r) => r.id === rid), snapshot: {} })),
      compareRevisions: vi.fn(() =>
        ok({
          from: revisions[1],
          to: revisions[0],
          fields: [{ field: "title", label: "title", from: "Old title", to: "Finding Calm" }],
          blocks: [
            { index: 0, change: "changed", from: "paragraph: Hi", to: "paragraph: Hello world." },
          ],
        }),
      ),
      restoreRevision: vi.fn((id, rid) => {
        current = { ...current, title: "Old title", lock_version: (current.lock_version ?? 1) + 1 };
        revisions = [
          {
            id: 13,
            number: 3,
            kind: "restore",
            summary: `Restored revision #${rid === 11 ? 1 : 2}`,
            editor: null,
            updated_at: "2026-10-22T10:00:00.000Z",
          },
          ...revisions,
        ];
        return Promise.resolve({ data: withCan(current), meta: { save_result: "saved" } });
      }),
      seoChecks: vi.fn(() =>
        ok({
          checks: [
            {
              code: "missing_meta_description",
              severity: "warning",
              message: "No meta description.",
              field: "meta_description",
            },
          ],
          counts: { error: 0, warning: 1, info: 0 },
          preview: {
            title: current.title,
            url: "https://example.org/articles/finding-calm",
            description: "",
            indexable: true,
          },
        }),
      ),
      slugCheck: vi.fn((slug) => ok({ slug, valid: true, available: slug !== "taken" })),
      publish: vi.fn(() => {
        current = {
          ...current,
          status: "published",
          is_public: true,
          published_at: "2026-10-21T09:00:00.000Z",
          slug_locked: true,
          updated_at: new Date().toISOString(),
        };
        return ok(withCan(current));
      }),
      unpublish: vi.fn(() => {
        current = { ...current, status: "draft", updated_at: new Date().toISOString() };
        return ok(withCan(current));
      }),
      archive: vi.fn(() => ok(withCan(current))),
      restore: vi.fn(() => ok(withCan(current))),
      preview: vi.fn(() => ok({})),
    },
    topics: {
      list: vi.fn(() =>
        ok([
          {
            id: 1,
            name: "Positive Mindset",
            slug: "positive-mindset",
            status: "active",
            article_count: 2,
          },
        ]),
      ),
      create: vi.fn(),
      update: vi.fn(),
      remove: vi.fn(),
      reassign: vi.fn(),
    },
    authors: {
      list: vi.fn(() =>
        ok([
          {
            id: 1,
            display_name: "TPA Editorial",
            slug: "tpa-editorial",
            status: "active",
            article_count: 6,
          },
        ]),
      ),
      create: vi.fn(),
      update: vi.fn(),
      remove: vi.fn(),
      reassign: vi.fn(),
    },
    tags: {
      list: vi.fn(() => ok([{ id: 1, name: "mindset", slug: "mindset", article_count: 1 }])),
      create: vi.fn(() => ok({ id: 2 })),
      update: vi.fn(),
      remove: vi.fn(),
      reassign: vi.fn(),
    },
    quotesStudio: createFakeQuotesStudio(),
    learningPaths: {
      list: vi.fn(() =>
        ok([], {
          page: 1,
          page_size: 25,
          total: 0,
          can: { create: true, edit: true, publish: true, archive: true },
        }),
      ),
      create: vi.fn((body) => ok({ id: 1, items: [], ...body })),
      get: vi.fn(() => ok(null)),
      update: vi.fn((id, body) => ok({ id, ...body })),
      remove: vi.fn(() => ok({ deleted: true })),
      action: vi.fn((id) => ok({ id })),
      preview: vi.fn(() => ok({})),
      courses: vi.fn(() => ok([])),
      usage: vi.fn(() => ok([])),
      exportUrl: (id) => `/api/v1/admin/learning-paths/${id}/export`,
    },
    templates: {
      list: vi.fn(() => ok({ items: [], types: ["article"], placeholders: ["title"] })),
      get: vi.fn(() => ok(null)),
      create: vi.fn((body) => ok({ id: 1, ...body })),
      update: vi.fn((ref, body) => ok({ id: ref, ...body })),
      action: vi.fn((ref) => ok({ id: ref })),
      use: vi.fn(() => ok({ import_id: 1, created: [], unresolved: [] })),
      saveFrom: vi.fn(() => ok({ id: 9, name: "Saved" })),
      importText: vi.fn(() => ok({ id: 2 })),
      exportUrl: (ref) => `/api/v1/admin/templates/${ref}/export`,
    },
    imports: {
      kinds: vi.fn(() => ok([{ kind: "article", label: "Articles", templates: [] }])),
      list: vi.fn(() => ok({ items: [], total: 0, page: 1, page_size: 25 })),
      get: vi.fn(() => ok(null)),
      previewText: vi.fn(() => ok(null)),
      previewFile: vi.fn(() => ok(null)),
      commit: vi.fn(() => ok(null)),
      cancel: vi.fn(() => ok(null)),
      undo: vi.fn(() => ok(null)),
      templateUrl: (name) => `/api/v1/admin/imports/templates/${name}`,
      articleExportUrl: (id, format = "markdown") =>
        `/api/v1/admin/articles/${id}/export?format=${format}`,
      duplicateArticle: vi.fn(() => ok({ ...current, id: current.id + 1000 })),
      courseExportUrl: (id) => `/api/v1/admin/courses/${id}/export`,
      productExportUrl: (id) => `/api/v1/admin/products/${id}/export`,
      bulkCheck: vi.fn(() => ok({ items: [], ready: 0, not_ready: 0 })),
      bulkPublish: vi.fn(() => ok({ items: [], published: 0, failed: 0 })),
      bulkMedia: vi.fn(() => ok({ items: [], updated: 0 })),
      mediaDuplicates: vi.fn(() => ok({ groups: [], unused_active: 0 })),
      calendar: vi.fn(() => ok({ from: "", to: "", items: [] })),
    },
    media: {
      list: vi.fn((params = {}) => {
        const rows = media.filter(
          (m) =>
            (params.status === "archived" ? m.status === "archived" : m.status !== "archived") &&
            (!params.q || m.filename.includes(params.q) || m.title.includes(params.q)) &&
            (params.usage !== "missing_alt" || m.missing_alt),
        );
        return ok(rows, {
          pagination: {
            page: 1,
            page_size: 30,
            total: rows.length,
            total_pages: 1,
            has_next: false,
            has_prev: false,
          },
        });
      }),
      get: vi.fn((id) => ok(mediaDetail(media.find((m) => m.id === Number(id)) ?? media[0]))),
      stats: vi.fn(() =>
        ok({
          assets: 1,
          originals_bytes: 400000,
          variants_bytes: 250000,
          superseded_bytes: 0,
          max_upload_mb: 20,
          avif_enabled: true,
          accepted_types: ["image/jpeg", "image/png"],
          presets: [],
        }),
      ),
      upload: vi.fn((file, fields, onProgress) => {
        onProgress?.(60);
        const created = makeMedia({
          id: 50 + media.length,
          filename: file.name.replace(/\..*$/, ""),
        });
        media = [created, ...media];
        return ok({ ...mediaDetail(created), duplicate: false });
      }),
      update: vi.fn((id, body) => {
        media = media.map((m) =>
          m.id === Number(id) ? { ...m, ...body, missing_alt: !body.alt_text && m.missing_alt } : m,
        );
        return ok(mediaDetail(media.find((m) => m.id === Number(id))));
      }),
      replace: vi.fn((id) =>
        ok({ ...mediaDetail(media.find((m) => m.id === Number(id))), version: 2 }),
      ),
      archive: vi.fn((id) => {
        media = media.map((m) => (m.id === Number(id) ? { ...m, status: "archived" } : m));
        return ok(mediaDetail(media.find((m) => m.id === Number(id))));
      }),
      restore: vi.fn((id) => ok(mediaDetail(media.find((m) => m.id === Number(id))))),
      remove: vi.fn(() => ok({ deleted: true })),
      publishChanges: vi.fn(() => {
        current = { ...current, has_pending_changes: false, pending_fields: [] };
        return ok(withCan(current));
      }),
      discardChanges: vi.fn(() => {
        current = { ...current, has_pending_changes: false, pending_fields: [] };
        return ok(withCan(current));
      }),
      revisions: vi.fn(() => ok(revisions)),
      revision: vi.fn((id, rid) => ok({ ...revisions.find((r) => r.id === rid), snapshot: {} })),
      compareRevisions: vi.fn(() =>
        ok({
          from: revisions[1],
          to: revisions[0],
          fields: [{ field: "title", label: "title", from: "Old title", to: "Finding Calm" }],
          blocks: [
            { index: 0, change: "changed", from: "paragraph: Hi", to: "paragraph: Hello world." },
          ],
        }),
      ),
      restoreRevision: vi.fn((id, rid) => {
        current = { ...current, title: "Old title", lock_version: (current.lock_version ?? 1) + 1 };
        revisions = [
          {
            id: 13,
            number: 3,
            kind: "restore",
            summary: `Restored revision #${rid === 11 ? 1 : 2}`,
            editor: null,
            updated_at: "2026-10-22T10:00:00.000Z",
          },
          ...revisions,
        ];
        return Promise.resolve({ data: withCan(current), meta: { save_result: "saved" } });
      }),
      seoChecks: vi.fn(() =>
        ok({
          checks: [
            {
              code: "missing_meta_description",
              severity: "warning",
              message: "No meta description.",
              field: "meta_description",
            },
          ],
          counts: { error: 0, warning: 1, info: 0 },
          preview: {
            title: current.title,
            url: "https://example.org/articles/finding-calm",
            description: "",
            indexable: true,
          },
        }),
      ),
      slugCheck: vi.fn((slug) => ok({ slug, valid: true, available: slug !== "taken" })),
    },
    publishing: {
      status: vi.fn(() => ok({ jobs: {} })),
      jobs: vi.fn(() =>
        ok(jobs, {
          pagination: { page: 1, page_size: 20, total: jobs.length, total_pages: 1 },
          summary: {
            state: jobs[0]?.status === "failed" ? "failed" : "published",
            running: null,
            pending: null,
            last_success: jobs.find((j) => j.status === "succeeded") ?? null,
            last_failure: jobs.find((j) => j.status === "failed") ?? null,
          },
        }),
      ),
      request: vi.fn(() => ok({ id: 99, status: "pending" })),
      retry: vi.fn(() => ok({ id: 100, status: "pending" })),
      cancel: vi.fn(() => ok({ id: 3, status: "cancelled" })),
    },
    seo: {
      overview: vi.fn(() =>
        ok({
          published_articles: 6,
          totals: {
            missing_seo_title: 6,
            missing_meta_description: 2,
            featured_alt_missing: 0,
            missing_featured_image: 0,
            noindex: 1,
            broken_internal_link: 1,
            external_canonical: 0,
          },
          articles_with_issues: [
            {
              id: 8,
              title: "Quiet Confidence",
              slug: "quiet-confidence",
              issues: [
                {
                  code: "broken_internal_link",
                  severity: "warning",
                  message: "The link /articles/gone does not point to a published page.",
                },
              ],
            },
          ],
          articles_with_issues_total: 1,
          redirects: { total: 2, active: 1 },
          sitemap: { urls: 25, articles: 5, images: 9, indexing_enabled_in_build: false },
          build: { last_build_at: null, indexing_enabled: false, rebuild_required: true },
        }),
      ),
    },
    redirects: {
      list: vi.fn(() =>
        ok(redirects, {
          pagination: { page: 1, page_size: 50, total: redirects.length, total_pages: 1 },
        }),
      ),
      create: vi.fn((body) => {
        if (body.source_path === body.destination)
          return Promise.reject(
            new ApiError({
              status: 400,
              code: "validation_error",
              message: "One or more parameters are invalid.",
              details: { destination: ["A path cannot redirect to itself."] },
            }),
          );
        const created = { id: 10 + redirects.length, origin: "manual", ...body };
        redirects = [created, ...redirects];
        return ok(created);
      }),
      update: vi.fn((id, body) => ok({ id, ...body })),
      remove: vi.fn(() => ok({ deleted: true })),
      publishChanges: vi.fn(() => {
        current = { ...current, has_pending_changes: false, pending_fields: [] };
        return ok(withCan(current));
      }),
      discardChanges: vi.fn(() => {
        current = { ...current, has_pending_changes: false, pending_fields: [] };
        return ok(withCan(current));
      }),
      revisions: vi.fn(() => ok(revisions)),
      revision: vi.fn((id, rid) => ok({ ...revisions.find((r) => r.id === rid), snapshot: {} })),
      compareRevisions: vi.fn(() =>
        ok({
          from: revisions[1],
          to: revisions[0],
          fields: [{ field: "title", label: "title", from: "Old title", to: "Finding Calm" }],
          blocks: [
            { index: 0, change: "changed", from: "paragraph: Hi", to: "paragraph: Hello world." },
          ],
        }),
      ),
      restoreRevision: vi.fn((id, rid) => {
        current = { ...current, title: "Old title", lock_version: (current.lock_version ?? 1) + 1 };
        revisions = [
          {
            id: 13,
            number: 3,
            kind: "restore",
            summary: `Restored revision #${rid === 11 ? 1 : 2}`,
            editor: null,
            updated_at: "2026-10-22T10:00:00.000Z",
          },
          ...revisions,
        ];
        return Promise.resolve({ data: withCan(current), meta: { save_result: "saved" } });
      }),
      seoChecks: vi.fn(() =>
        ok({
          checks: [
            {
              code: "missing_meta_description",
              severity: "warning",
              message: "No meta description.",
              field: "meta_description",
            },
          ],
          counts: { error: 0, warning: 1, info: 0 },
          preview: {
            title: current.title,
            url: "https://example.org/articles/finding-calm",
            description: "",
            indexable: true,
          },
        }),
      ),
      slugCheck: vi.fn((slug) => ok({ slug, valid: true, available: slug !== "taken" })),
      import: vi.fn((csv, dryRun) =>
        ok({
          created: dryRun ? 0 : 1,
          valid: 1,
          errors: [{ row: 2, source_path: "/admin", error: "This path cannot be redirected." }],
        }),
      ),
      exportUrl: () => "/api/v1/admin/redirects/export",
    },
    pages: {
      list: vi.fn(() => ok([])),
      get: vi.fn(),
      update: vi.fn(),
      sectionTypes: vi.fn(() => ok([])),
      updateSection: vi.fn(),
      reorder: vi.fn(),
    },
    navigation: {
      list: vi.fn(() =>
        ok([
          {
            key: "primary",
            name: "Header navigation",
            help: "",
            is_default: false,
            allows_groups: true,
            warnings: ["/old-page does not point to a published page yet."],
            items: [
              {
                label: "Home",
                link_type: "internal",
                url: "/",
                open_in_new_tab: false,
                is_visible: true,
                visibility: "all",
                children: [],
              },
              {
                label: "Old",
                link_type: "internal",
                url: "/old-page",
                open_in_new_tab: false,
                is_visible: true,
                visibility: "all",
                children: [],
              },
            ],
          },
          {
            key: "mobile",
            name: "Mobile navigation",
            help: "Leave empty to use the header navigation on mobile.",
            is_default: true,
            allows_groups: true,
            warnings: [],
            items: [],
          },
          {
            key: "legal",
            name: "Footer legal links",
            help: "",
            is_default: true,
            allows_groups: false,
            warnings: [],
            items: [],
          },
        ]),
      ),
      save: vi.fn((key, items) =>
        ok({
          key,
          name: key,
          help: "",
          is_default: false,
          allows_groups: key !== "legal",
          warnings: [],
          items,
        }),
      ),
    },
    settings: {
      get: vi.fn((groups) =>
        ok({
          groups: settings.groups.filter((g) => !groups || groups.includes(g.name)),
        }),
      ),
      save: vi.fn((values, groups) => {
        settings.groups.forEach((g) =>
          g.settings.forEach((s) => s.key in values && (s.value = values[s.key])),
        );
        return ok({ groups: settings.groups.filter((g) => !groups || groups.includes(g.name)) });
      }),
    },
    users: {
      list: vi.fn((params = {}) => {
        const rows = [
          {
            ...adminUser("super_admin"),
            id: 1,
            display_name: "Site Owner",
            email: "owner@example.org",
            last_login_at: null,
          },
          {
            ...adminUser("editor"),
            id: 2,
            display_name: "Ngozi Writer",
            email: "ngozi@example.org",
            last_login_at: null,
          },
          {
            ...adminUser("analyst"),
            id: 3,
            display_name: "Old Analyst",
            email: "old@example.org",
            status: "disabled",
            last_login_at: null,
          },
        ];
        return ok(
          rows.filter(
            (u) =>
              (!params.q ||
                u.email.includes(params.q) ||
                u.display_name.toLowerCase().includes(params.q.toLowerCase())) &&
              (!params.status || u.status === params.status) &&
              (!params.role || u.roles.includes(params.role)),
          ),
        );
      }),
      get: vi.fn((id) =>
        ok({
          ...adminUser("editor"),
          id,
          display_name: "Ngozi Writer",
          email: "ngozi@example.org",
          created_at: "2026-10-01T10:00:00.000Z",
          email_verified_at: null,
          is_last_super_admin: false,
          account_links: [],
          recent_activity: [
            { id: 9, action: "auth.login", created_at: "2026-10-20T10:00:00.000Z" },
          ],
        }),
      ),
      create: vi.fn((body) => ok({ id: 4, ...body })),
      update: vi.fn((id, body) => ok({ id, ...body })),
      resetPassword: vi.fn(() => ok({ reset: true })),
      sendPasswordReset: vi.fn(() =>
        ok({ id: 5, purpose: "password_reset", delivery: "development_console" }),
      ),
      roles: vi.fn(() => ok(roles)),
      permissions: vi.fn(() => ok(CATALOGUE)),
    },
    roles: {
      list: vi.fn(() => ok(roles)),
      get: vi.fn((id) => {
        const found = roles.find((r) => r.id === Number(id));
        return found
          ? ok({ ...found, users: [], pending_invitations: 0 })
          : Promise.reject(new ApiError({ status: 404, code: "not_found", message: "Not found." }));
      }),
      create: vi.fn((body) => {
        const created = role(20, "guest_reviewer", body.label, "custom", body.permissions, {
          user_count: 0,
        });
        roles = [...roles, created];
        return ok({ ...created, users: [], pending_invitations: 0 });
      }),
      update: vi.fn((id, body) => {
        roles = roles.map((r) => (r.id === Number(id) ? { ...r, ...body } : r));
        const updated = roles.find((r) => r.id === Number(id));
        return ok({ ...updated, users: [], pending_invitations: 0 });
      }),
      remove: vi.fn(() => ok({ deleted: true })),
      publishChanges: vi.fn(() => {
        current = { ...current, has_pending_changes: false, pending_fields: [] };
        return ok(withCan(current));
      }),
      discardChanges: vi.fn(() => {
        current = { ...current, has_pending_changes: false, pending_fields: [] };
        return ok(withCan(current));
      }),
      revisions: vi.fn(() => ok(revisions)),
      revision: vi.fn((id, rid) => ok({ ...revisions.find((r) => r.id === rid), snapshot: {} })),
      compareRevisions: vi.fn(() =>
        ok({
          from: revisions[1],
          to: revisions[0],
          fields: [{ field: "title", label: "title", from: "Old title", to: "Finding Calm" }],
          blocks: [
            { index: 0, change: "changed", from: "paragraph: Hi", to: "paragraph: Hello world." },
          ],
        }),
      ),
      restoreRevision: vi.fn((id, rid) => {
        current = { ...current, title: "Old title", lock_version: (current.lock_version ?? 1) + 1 };
        revisions = [
          {
            id: 13,
            number: 3,
            kind: "restore",
            summary: `Restored revision #${rid === 11 ? 1 : 2}`,
            editor: null,
            updated_at: "2026-10-22T10:00:00.000Z",
          },
          ...revisions,
        ];
        return Promise.resolve({ data: withCan(current), meta: { save_result: "saved" } });
      }),
      seoChecks: vi.fn(() =>
        ok({
          checks: [
            {
              code: "missing_meta_description",
              severity: "warning",
              message: "No meta description.",
              field: "meta_description",
            },
          ],
          counts: { error: 0, warning: 1, info: 0 },
          preview: {
            title: current.title,
            url: "https://example.org/articles/finding-calm",
            description: "",
            indexable: true,
          },
        }),
      ),
      slugCheck: vi.fn((slug) => ok({ slug, valid: true, available: slug !== "taken" })),
      permissions: vi.fn(() => ok(CATALOGUE)),
    },
    invitations: {
      list: vi.fn(() =>
        ok([
          {
            id: 11,
            email: "pending@example.org",
            display_name: null,
            roles: ["moderator"],
            status: "pending",
            expires_at: "2026-10-25T10:00:00.000Z",
            created_by: { id: 1, display_name: "Site Owner" },
          },
        ]),
      ),
      create: vi.fn((body) =>
        ok({
          id: 12,
          email: body.email,
          roles: body.roles,
          status: "pending",
          delivery: "development_console",
        }),
      ),
      revoke: vi.fn(() => ok({ id: 11, status: "revoked" })),
      resend: vi.fn(() => ok({ id: 11, status: "pending", delivery: "development_console" })),
    },
    audit: { list: vi.fn(() => ok([], { pagination: null })) },
    ...createBuilderFake(() => user),
    ...createCommerceAdminFake(() => user),
    ...createCourseAdminFake(() => user),
    ...createAssessmentAdminFake(() => user),
    ...createMembershipAdminFake(),
    ...createNewsletterAdminFake(() => user),
    ...createPartnershipAdminFake(),
    ...createSocialAdminFake(),
  };
}

/**
 * The explicit "Save changes" call to `articles.update`. Autosave also calls it
 * (with `mode: "autosave"`) whenever typing pauses, which on a slow machine can
 * happen mid-test, so tests about manual saves must not assume call order.
 */
export const manualSave = (update) =>
  update.mock.calls.find(([, body]) => body.mode !== "autosave");

/** Quotes Studio admin API with a tiny in-memory library. */
export function createFakeQuotesStudio() {
  const ok = (data, meta) => Promise.resolve({ data, meta });
  const quotes = [
    {
      id: 1,
      public_id: "q1",
      slug: "small-steps",
      text: "Small steps still move you forward.",
      title: "",
      content_type: "tpa_original",
      type_label: "Original TPA quote",
      author_name: "Think Positive Always",
      author_designation: "tpa",
      attribution_line: "Think Positive Always",
      status: "draft",
      approval_status: "pending",
      verification_status: "not_applicable",
      rights_status: "tpa_original",
      is_featured: false,
      daily_eligible: false,
      terms: [],
      usage: { downloads: false, social: false, attribution_required: false },
      updated_at: "2026-12-25T10:00:00Z",
    },
  ];
  const detail = (q) => ({
    ...q,
    attribution: "",
    source_title: "",
    source_url: null,
    source_date: "",
    language: "en",
    editorial_notes: "",
    verification_notes: "",
    allow_social: false,
    allow_downloads: false,
    reflection: "",
    journal_prompt: "",
    image_id: null,
    image_alt: "",
    audio_url: null,
    audio_transcript: "",
    social_caption: "",
    hashtags: [],
    term_ids: [],
    tag_ids: [],
    links: [],
    lock_version: 1,
    publish_problems:
      q.approval_status === "approved" ? [] : ["Editorial approval is needed before publishing."],
    collections: [],
    images: [],
    daily: [],
    permalink: `/quotes/q/${q.slug}`,
    pending_changes: q.pending_changes ?? null,
    pending_by: q.pending_by ?? null,
    pending_at: q.pending_at ?? null,
    can: {
      view: true,
      create: true,
      edit: true,
      approve: true,
      publish: true,
      unpublish: true,
      archive: true,
      delete: true,
      revisions: true,
      restore: true,
      seo: true,
      submit: true,
      edit_this: true,
    },
  });
  const pagination = (n) => ({ pagination: { page: 1, page_size: 50, total: n, total_pages: 1 } });
  const presetDesign = {
    background: {
      color: "#F6F1E7",
      gradient_to: null,
      image_id: null,
      image_fit: "cover",
      overlay_color: "#000000",
      overlay_opacity: 0,
      texture: "paper",
      texture_strength: 0.35,
    },
    border: { color: "#2E2E2B", width: 3, inset: 40, double: false },
    illustration: {
      kind: "sprig",
      color: "#7C9070",
      accent: "#C9B48A",
      opacity: 0.9,
      position: "bottom-right",
      scale: 1,
      image_id: null,
    },
    quote: {
      font: "fraunces",
      weight: 420,
      italic: false,
      size: 72,
      min_size: 30,
      line_height: 1.28,
      letter_spacing: 0,
      align: "center",
      valign: "center",
      color: "#2E2E2B",
      x: 0.12,
      y: 0.16,
      w: 0.76,
      h: 0.58,
      marks: true,
      uppercase: false,
      highlight_words: [],
      highlight_color: "#5F7A55",
    },
    attribution: {
      show: true,
      font: "inter",
      weight: 500,
      size: 26,
      color: "#5C5A55",
      uppercase: true,
      letter_spacing: 3,
      prefix: "— ",
      position: "below",
      gap: 1.1,
    },
    heading: {
      text: "",
      font: "inter",
      weight: 600,
      size: 26,
      color: "#5F7A55",
      uppercase: true,
      letter_spacing: 6,
      show_date: false,
    },
    branding: {
      show: true,
      text: "Think Positive Always",
      logo_image_id: null,
      position: "bottom-center",
      size: 22,
      color: "#5F7A55",
      opacity: 1,
      watermark: false,
      uppercase: true,
      letter_spacing: 4,
    },
    layout: {
      safe_area: 0.06,
      panel: false,
      panel_color: "#FFFFFF",
      panel_opacity: 0.85,
      panel_radius: 24,
    },
  };
  return {
    overview: vi.fn(() =>
      ok({
        counts: {
          total: 1,
          published: 0,
          drafts: 1,
          scheduled: 0,
          archived: 0,
          affirmations_published: 0,
          awaiting_attribution_review: 0,
          awaiting_approval: 1,
          duplicate_groups: 0,
          daily_eligible: 0,
        },
        upcoming_daily: [],
        imports: [],
        image_jobs: [],
      }),
    ),
    quality: vi.fn(() =>
      ok({
        checks: {
          unverified: {
            label: "Unverified third-party quotations",
            count: 0,
            items: [],
            severity: "blocking",
          },
        },
      }),
    ),
    checkLinks: vi.fn(() => ok([])),
    authors: vi.fn(() => ok([])),
    analytics: vi.fn(() =>
      ok({
        totals: { copy: 0 },
        by_day: [],
        top_quotes: [],
        collection_views: [],
        landing_views: 0,
        categories: [],
        affirmation_interactions: 0,
        saved_quotes_total: 0,
        imports: [],
        image_generation: { jobs: 0, images: 0, failed: 0 },
        notes: ["Share counts are clicks on share buttons, not confirmed shares."],
      }),
    ),
    list: vi.fn(() => ok(quotes, pagination(quotes.length))),
    create: vi.fn((body) => {
      const q = {
        ...quotes[0],
        ...body,
        id: quotes.length + 1,
        slug: `new-${quotes.length + 1}`,
        status: "draft",
      };
      quotes.push(q);
      return ok(detail(q));
    }),
    check: vi.fn(() => ok({ exact: [], near: [] })),
    bulk: vi.fn(({ ids }) =>
      ok({ ok: ids.length, failed: 0, results: ids.map((id) => ({ id, ok: true })) }),
    ),
    get: vi.fn((id) => ok(detail(quotes.find((q) => q.id === Number(id)) ?? quotes[0]))),
    update: vi.fn((id, body) => {
      const q = quotes.find((x) => x.id === Number(id));
      Object.assign(q, body);
      return ok(detail(q));
    }),
    remove: vi.fn(() => ok({ deleted: true })),
    action: vi.fn((id, action) => {
      const q = quotes.find((x) => x.id === Number(id));
      if (action === "approve") q.approval_status = "approved";
      if (action === "publish") q.status = "published";
      return ok(detail(q));
    }),
    revisions: vi.fn(() => ok([])),
    restoreRevision: vi.fn(),
    linkTargets: vi.fn(() => ok([])),
    collectionLinks: vi.fn(() => ok([])),
    saveCollectionLinks: vi.fn((id, links) => ok(links)),
    analyseCollection: vi.fn(),
    extraction: vi.fn(() => ok({ schema: "tpa.quote-library/1", items: [] })),
    collectionExportUrl: (id, fmt) => `/api/v1/admin/quotes-studio/collections/${id}/export.${fmt}`,
    exportUrl: (what) => `/api/v1/admin/quotes-studio/export/${what}`,
    terms: vi.fn(() =>
      ok([
        {
          id: 1,
          kind: "category",
          kind_label: "Quote category",
          slug: "confidence",
          name: "Confidence",
          status: "active",
          path: "/quotes/topics/confidence",
          published_quotes: 0,
          all_quotes: 0,
          collections: 0,
          indexable: false,
          position: 0,
        },
        {
          id: 2,
          kind: "emotion",
          kind_label: "Emotional theme",
          slug: "feeling-lost",
          name: "Feeling lost",
          status: "active",
          path: "/quotes/emotions/feeling-lost",
          published_quotes: 0,
          all_quotes: 0,
          collections: 0,
          indexable: false,
          position: 0,
        },
      ]),
    ),
    createTerm: vi.fn((body) => ok({ id: 9, ...body })),
    updateTerm: vi.fn((id, body) => ok({ id, ...body })),
    removeTerm: vi.fn(),
    termAction: vi.fn(() => ok({})),
    reorderTerms: vi.fn(() => ok([])),
    termLinks: vi.fn(() => ok([])),
    saveTermLinks: vi.fn(() => ok([])),
    daily: vi.fn(({ kind, from, to }) => {
      const days = [];
      for (
        let d = new Date(`${from}T00:00:00Z`);
        d <= new Date(`${to}T00:00:00Z`);
        d.setUTCDate(d.getUTCDate() + 1)
      ) {
        days.push({
          day: d.toISOString().slice(0, 10),
          is_today: false,
          is_past: false,
          source: "none",
          quote: null,
        });
      }
      return ok({
        kind,
        from,
        to,
        today: from,
        settings: { timezone: "Africa/Nairobi", fallback: "rotate", repeat_days: 60 },
        eligible: 0,
        days,
      });
    }),
    schedule: vi.fn(() => ok({ id: 1 })),
    unschedule: vi.fn(() => ok({ deleted: true })),
    moveDaily: vi.fn(),
    fillDaily: vi.fn(() => ok({ filled: 0, skipped: 0, pool: 0 })),
    dailySettings: vi.fn(() =>
      ok({ timezone: "Africa/Nairobi", fallback: "rotate", repeat_days: 60, today: "2027-01-01" }),
    ),
    saveDailySettings: vi.fn((body) => ok(body)),
    home: vi.fn((page) =>
      ok({
        hero: { eyebrow: "", title: "", text: "" },
        sections: [
          {
            key: "latest",
            enabled: true,
            title: "Latest quotes",
            mode: "auto",
            ids: [],
            count: 9,
            layout: "grid",
            page,
          },
        ],
      }),
    ),
    saveHome: vi.fn((page, body) => ok(body)),
    imageOptions: vi.fn(() =>
      ok({
        presets: [
          {
            key: "classic",
            label: "Classic TPA editorial",
            description: "Cream paper",
            design: presetDesign,
          },
        ],
        sizes: [{ key: "portrait", width: 1080, height: 1350, label: "Portrait post 1080 × 1350" }],
        formats: ["png", "jpeg", "webp"],
        fonts: [
          { key: "fraunces", label: "Fraunces (serif)" },
          { key: "inter", label: "Inter (sans-serif)" },
        ],
        textures: ["none", "paper"],
        illustrations: ["none", "sprig"],
        positions: ["bottom-right", "bottom-center"],
        limits: { quotes: 200, sizes: 5, items: 600, custom_min: 320, custom_max: 3000 },
        storage_used: 0,
      }),
    ),
    imagePreview: vi.fn(() =>
      ok({
        image: "data:image/png;base64,iVBORw0KGgo=",
        warnings: [],
        fits: true,
        width: 1080,
        height: 1350,
        quote_size: 72,
      }),
    ),
    imageTemplates: vi.fn(() =>
      ok([
        {
          id: "preset:classic",
          name: "Classic TPA editorial",
          description: "Cream paper",
          base_preset: "classic",
          design: presetDesign,
          status: "active",
          system: true,
        },
      ]),
    ),
    createImageTemplate: vi.fn((body) => ok({ id: 5, ...body, system: false, version: 1 })),
    importImageTemplate: vi.fn(),
    updateImageTemplate: vi.fn(),
    imageTemplateAction: vi.fn(),
    imageTemplateExportUrl: (ref) => `/api/v1/admin/quotes-studio/images/templates/${ref}/export`,
    jobs: vi.fn(() =>
      ok({
        jobs: [],
        worker: { alive: true, state: "running", last_seen: null, queued_items: 0 },
      }),
    ),
    createJob: vi.fn(() => ok({ id: 3, status: "queued", total: 1, done: 0, failed: 0 })),
    job: vi.fn(),
    jobAction: vi.fn(),
    deleteJob: vi.fn(),
    jobZipUrl: (id) => `/api/v1/admin/quotes-studio/image-jobs/${id}/download.zip`,
    socialDrafts: vi.fn(() => ok([])),
    createSocialDraft: vi.fn(),
    updateSocialDraft: vi.fn(),
    socialDraftAction: vi.fn(),
  };
}
