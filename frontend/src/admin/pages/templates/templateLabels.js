export const TEMPLATE_TYPE_LABELS = {
  article: "Article",
  quotes: "Quote collection",
  affirmations: "Affirmations",
  course: "Course",
  masterclass: "Masterclass",
  workshop: "Workshop",
  series: "Learning series",
  challenge: "Challenge",
  guided_programme: "Guided programme",
  learning_path: "Learning path",
  product: "Digital product",
  newsletter: "Newsletter",
  page: "Page",
};

export const PLACEHOLDER_LABELS = {
  title: "Content title",
  author: "Author",
  topic: "Topic",
  audience: "Audience",
  publication_date: "Publication date",
  introduction: "Introduction",
  learning_objectives: "Learning objective",
  call_to_action: "Call to action",
  edition: "Edition",
  quote: "Quote",
  source: "Source",
};

/** Where a draft created from a template is edited. */
export const CREATED_LINKS = {
  article: (r) => `/admin/articles/${r.id}/edit`,
  course: (r) => `/admin/courses/${r.id}/content`,
  product: (r) => `/admin/products/${r.id}`,
  newsletter: (r) => `/admin/newsletters/${r.id}`,
  page: (r) => `/admin/pages/${r.id}`,
  learning_path: (r) => `/admin/learning-paths/${r.id}`,
};

/** A minimal structure to start an empty template of each kind. */
export const STARTERS = {
  article: {
    "article.md":
      '---\nschema: tpa.article/1\ncontent_type: article\ntitle: "{{ title }}"\nexcerpt: "One sentence about {{ topic }}."\n---\n\n{{ introduction }}\n\n## First section\n\nWrite here.\n',
  },
  newsletter: {
    "edition.md":
      '---\nschema: tpa.newsletter/1\ntitle: "{{ title }}"\nsubject: "{{ title }}"\n---\n\n{{ introduction }}\n',
  },
  page: {
    "page.md":
      '---\nschema: tpa.page/1\ntitle: "{{ title }}"\n---\n\n## {{ title }}\n\n{{ introduction }}\n',
  },
  learning_path: {
    "path.md":
      '---\nschema: tpa.learning-path/1\ntitle: "{{ title }}"\nsummary: "One sentence about this path."\nprogrammes: []\n---\n\n{{ introduction }}\n',
  },
  product: {
    "product.yaml":
      'schema: tpa.product/1\nproduct_type: workbook\ntitle: "{{ title }}"\nsummary: "What the buyer receives."\n',
  },
};
