# Product imports (USD-first)

Product packages (`tpa.product/1`, Publishing Studio › Import) are unchanged except for a
shorthand:

```yaml
price: "19.99" # in the primary shop currency (USD) unless currency is set
currency: USD # optional
edition: "2027 Edition"
```

or several prices, each typed (never converted):

```yaml
prices:
  - { currency: USD, amount: 19.99 }
  - { currency: KES, amount: 2500 }
```

New editorial fields (shown on the product page; all optional):

```yaml
outcomes: ["Plan one confident action a week"]
table_of_contents: ["Week 1: Notice", "Week 2: Name"]
related_articles: [an-article-slug] # published articles only; others are not shown
```

**Bundles** import too (`product_type: bundle`), as JSON or YAML, listing existing products
by slug: `includes: [first-product-slug, second-product-slug]` (2 to 20; not archived; a draft
item is warned about and blocks selling until it is published). A bundle has no files of its
own and needs the `products.manage_bundles` permission. Example: `product-bundle-example.json`.
Exports and saved templates include `includes:`.

Prices are added only for staff who may manage prices. Imports always create **drafts that
are not on sale**; files stay private; undo, duplicate detection and import history work as
before. Download the template from the import screen (`product-package.zip`). Exports never
include customer records or payment data.
