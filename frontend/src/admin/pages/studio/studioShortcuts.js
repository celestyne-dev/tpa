import {
  BookOpenText,
  CalendarClock,
  CalendarDays,
  FileStack,
  FileText,
  FileUp,
  FilePlus2,
  GraduationCap,
  Heart,
  Images,
  History,
  ImageUp,
  LayoutTemplate,
  LibraryBig,
  Mail,
  MailPlus,
  Package,
  PackageOpen,
  PenSquare,
  Quote,
  Rocket,
  Route,
  Send,
  Sparkles,
  Trophy,
  Upload,
} from "lucide-react";
/**
 * Publishing Studio: one place to start any piece of content. Every shortcut goes to an
 * existing editor or to the shared import flow, and is shown only to people who can use it
 * (features that are not built yet are not shown at all).
 */
export const STUDIO_GROUPS = [
  {
    title: "Write",
    items: [
      {
        label: "Create article",
        description: "Open the article editor with a blank draft.",
        to: "/admin/articles/new",
        icon: PenSquare,
        permission: "articles.create",
      },
      {
        label: "Create newsletter",
        description: "Start a newsletter edition. Sending stays a separate step.",
        to: "/admin/newsletters",
        icon: Mail,
        permission: "newsletters.create",
      },
    ],
  },
  {
    title: "Import content",
    items: [
      {
        label: "Import article",
        description: "Paste or upload Markdown or JSON, preview it, then save it as a draft.",
        to: "/admin/studio/import?kind=article",
        icon: FileUp,
        permission: "articles.create",
      },
      {
        label: "Bulk import articles",
        description: "Upload a ZIP of articles and their images. Every article is a draft.",
        to: "/admin/studio/import?kind=article&mode=file",
        icon: FileStack,
        permission: "articles.create",
      },
      {
        label: "Import learning programme",
        description: "A whole course, masterclass or challenge: modules, lessons and quizzes.",
        to: "/admin/studio/import?kind=programme",
        icon: Upload,
        anyOf: [],
        all: ["courses.create", "courses.manage_curriculum", "courses.manage_assessments"],
      },
      {
        label: "Import quotes",
        description: "A CSV or JSON of quotes becomes a draft quote collection for review.",
        to: "/admin/studio/import?kind=quotes&mode=file",
        icon: Quote,
        permission: "articles.create",
      },
      {
        label: "Import affirmations",
        description: "Affirmations with optional reflections and practices, as a draft collection.",
        to: "/admin/studio/import?kind=quotes&mode=file",
        icon: Heart,
        permission: "articles.create",
      },
      {
        label: "Import newsletter",
        description:
          "A Markdown edition becomes a draft newsletter. It is never sent by an import.",
        to: "/admin/studio/import?kind=newsletter",
        icon: MailPlus,
        permission: "newsletters.create",
      },
      {
        label: "Import page",
        description: "A landing, resource or FAQ page from Markdown, as a new draft page.",
        to: "/admin/studio/import?kind=page",
        icon: LayoutTemplate,
        all: ["pages.create", "pages.edit"],
      },
      {
        label: "Import digital product",
        description: "An ebook, workbook or planner with its cover, mockup and private files.",
        to: "/admin/studio/import?kind=product&mode=file",
        icon: PackageOpen,
        all: ["products.create", "products.manage_files"],
      },
    ],
  },
  {
    title: "Learning",
    items: [
      {
        label: "Create course",
        description: "A new draft course to build module by module.",
        to: "/admin/courses/new?format=course",
        icon: GraduationCap,
        permission: "courses.create",
      },
      {
        label: "Create masterclass",
        description: "A focused, in-depth programme on one subject.",
        to: "/admin/courses/new?format=masterclass",
        icon: Sparkles,
        permission: "courses.create",
      },
      {
        label: "Create challenge",
        description: "A day-by-day challenge with short lessons and check-ins.",
        to: "/admin/courses/new?format=challenge",
        icon: Trophy,
        permission: "courses.create",
      },
      {
        label: "Create learning path",
        description: "Combine existing programmes into an ordered journey.",
        to: "/admin/learning-paths",
        icon: Route,
        permission: "courses.create",
      },
      {
        label: "Import quote library",
        description: "tpa.quote-library/1 records, collections and images; drafts for review.",
        to: "/admin/studio/import?kind=quote_library&mode=file",
        icon: FileUp,
        permission: "articles.create",
      },
      {
        label: "Import learning path",
        description: "Upload a tpa.learning-path/1 package that references existing programmes.",
        to: "/admin/studio/import?kind=learning_path",
        icon: FileUp,
        permission: "courses.create",
      },
      {
        label: "Manage learning paths",
        description: "Edit, schedule, preview and archive paths.",
        to: "/admin/learning-paths",
        icon: Route,
        permission: "courses.view",
      },
    ],
  },
  {
    title: "Templates",
    items: [
      {
        label: "Browse saved templates",
        description: "Starter, private and team templates for every content type.",
        to: "/admin/studio/templates",
        icon: LibraryBig,
        anyOf: [
          "articles.create",
          "courses.create",
          "products.create",
          "newsletters.create",
          "pages.create",
        ],
      },
      {
        label: "Create template",
        description: "Define a reusable structure from scratch.",
        to: "/admin/studio/templates?new=1",
        icon: LayoutTemplate,
        anyOf: [
          "articles.create",
          "courses.create",
          "products.create",
          "newsletters.create",
          "pages.create",
        ],
      },
      {
        label: "Use a template",
        description: "Fill in a few placeholders and get a new draft.",
        to: "/admin/studio/templates?scope=system",
        icon: FilePlus2,
        anyOf: [
          "articles.create",
          "courses.create",
          "products.create",
          "newsletters.create",
          "pages.create",
        ],
      },
    ],
  },
  {
    title: "Products & media",
    items: [
      {
        label: "Create ebook or digital product",
        description: "Open the product catalogue to add a new draft product.",
        to: "/admin/products",
        icon: Package,
        permission: "products.create",
      },
      {
        label: "Upload media",
        description: "Add images to the media library (optimised automatically).",
        to: "/admin/media",
        icon: ImageUp,
        permission: "media.upload",
      },
    ],
  },
  {
    title: "Manage",
    items: [
      {
        label: "Bulk publishing",
        description: "Check several drafts at once, then publish or schedule them together.",
        to: "/admin/studio/bulk-publish",
        icon: Send,
        anyOf: ["articles.publish", "courses.publish"],
      },
      {
        label: "Publishing calendar",
        description: "See everything scheduled or recently published, day by day.",
        to: "/admin/studio/calendar",
        icon: CalendarDays,
        anyOf: ["articles.view", "courses.view", "pages.view", "newsletters.view"],
      },
      {
        label: "Media tools",
        description:
          "Edit alt text, captions and credits in bulk; review unused and duplicate images.",
        to: "/admin/studio/media-tools",
        icon: Images,
        permission: "media.edit",
      },
      {
        label: "Drafts",
        description: "Articles that are not published yet.",
        to: "/admin/articles?status=draft",
        icon: FileText,
        anyOf: ["articles.view", "articles.edit_own", "articles.edit_any"],
      },
      {
        label: "Scheduled content",
        description: "Articles waiting for their publication time.",
        to: "/admin/articles?status=scheduled",
        icon: CalendarClock,
        anyOf: ["articles.view", "articles.edit_own", "articles.edit_any"],
      },
      {
        label: "Import history",
        description: "Every import: preview, saved drafts, cancellations and undo.",
        to: "/admin/studio/imports",
        icon: History,
        anyOf: [
          "articles.create",
          "courses.create",
          "products.create",
          "newsletters.create",
          "pages.create",
        ],
      },
      {
        label: "Publishing history",
        description: "Site builds and releases, with their status and logs.",
        to: "/admin/publishing",
        icon: Rocket,
        permission: "publishing.view",
      },
      {
        label: "Import templates",
        description: "Download ready-to-fill templates for articles, programmes and products.",
        to: "/admin/studio/import?templates=1",
        icon: BookOpenText,
        anyOf: ["articles.create", "courses.create", "products.create"],
      },
    ],
  },
];

export function visibleItems(items, can) {
  return items.filter((item) => {
    if (item.all?.length) return item.all.every((p) => can(p));
    if (item.anyOf?.length) return item.anyOf.some((p) => can(p));
    return item.permission ? can(item.permission) : false;
  });
}
