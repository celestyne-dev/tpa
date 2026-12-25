export const TYPE_OPTIONS = [
  { value: "tpa_original", label: "Original TPA quote" },
  { value: "attributed", label: "Attributed quotation" },
  { value: "affirmation", label: "Affirmation" },
  { value: "daily_reminder", label: "Daily reminder" },
  { value: "reflection", label: "Personal reflection" },
  { value: "journal_prompt", label: "Journal prompt" },
  { value: "encouragement", label: "Words of encouragement" },
  { value: "message", label: "Short inspirational message" },
];
export const DESIGNATION_OPTIONS = [
  { value: "tpa", label: "Think Positive Always (our own words)" },
  { value: "original", label: "Original author (verified)" },
  { value: "attributed", label: "Commonly attributed to" },
  { value: "disputed", label: "Disputed attribution (“Often attributed to”)" },
  { value: "unknown", label: "Author unknown" },
];
export const VERIFICATION_OPTIONS = [
  { value: "unverified", label: "Not verified yet" },
  { value: "verified", label: "Verified (attribution and source checked)" },
  { value: "disputed", label: "Disputed (shown as “Often attributed to”)" },
  { value: "not_applicable", label: "Not applicable (our own words)" },
];
export const RIGHTS_OPTIONS = [
  { value: "not_established", label: "Rights not yet established" },
  { value: "tpa_original", label: "Original TPA content" },
  { value: "licensed", label: "Licensed" },
  { value: "permission_granted", label: "Permission granted" },
  { value: "public_domain_verified", label: "Public domain (verified)" },
  { value: "attribution_required", label: "Short quotation, attribution required" },
  { value: "restricted", label: "Restricted usage (no downloads or social)" },
];
export const STATUS_OPTIONS = [
  { value: "", label: "All but archived" },
  { value: "draft", label: "Drafts" },
  { value: "in_review", label: "In review" },
  { value: "scheduled", label: "Scheduled" },
  { value: "published", label: "Published" },
  { value: "archived", label: "Archived" },
  { value: "all", label: "Everything" },
];
export const label = (options, value) => options.find((o) => o.value === value)?.label ?? value;
export const TERM_KINDS = [
  { value: "category", label: "Categories" },
  { value: "emotion", label: "Emotional themes" },
  { value: "affirmation", label: "Affirmation categories" },
];
