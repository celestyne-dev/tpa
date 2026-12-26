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

Prices are added only for staff who may manage prices. Imports always create **drafts that
are not on sale**; files stay private; undo, duplicate detection and import history work as
before. Download the template from the import screen (`product-package.zip`). Exports never
include customer records or payment data.
