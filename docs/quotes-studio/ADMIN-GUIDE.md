# Quotes Studio: admin guide

Find it under **Admin › Content › Quotes Studio** (`/admin/quotes-studio`). Your existing roles apply: anyone who can edit articles can edit quotes, editors with approval rights approve them, and taxonomy editing needs *Manage topics*.

## Every quote follows the same path

1. **Write or import** it (it starts as a draft).
2. **Attribution and source**:
   - Our own words: choose *Think Positive Always*. Rights are then *Original TPA content*.
   - Someone else's words: enter the author only if you know it. Use *Commonly attributed* or *Disputed* when that's the honest answer, and add the source and where you checked it.
   - **Never guess an author or a source.** If you can't confirm it, leave it unknown.
3. **Usage rights**: *Public domain (verified)* is only accepted once the attribution is verified. Downloads and social sharing work only with rights that allow them and an approved review.
4. **Categories and themes**: pick categories, emotional themes and, for affirmations, affirmation categories.
5. **Submit for review**. An approver approves it or asks for changes.
6. **Publish** now or at a date and time. Third-party quotes can't be published before their review.

Each quote's page (`/quotes/q/…`) is hidden from search engines by default. Tick *Index this quote's page* only for quotes with real editorial value (a reflection, context or a source note).

## Collections

Collections are still edited in **Quote collections**, the article editor. Use the **Library quotes** block to add quotes from the library. Numbering continues across blocks and images, and the block shows which quotes are unpublished. A collection won't publish while it references unpublished quotes.

The **Quote Studio panel** on a collection's SEO tab does three things:

- Analyses an older collection's numbered lists and proposes library records. This is read-only until you import the proposal.
- Exports the collection.
- Manages its recommended next steps.

## Daily content

**Daily content** shows a month calendar for *Quote of the Day* and another for *Affirmation of the Day*.

- Choose an item for a date, move it to another date, or use **Fill empty days**.
- A day with nothing scheduled uses the fallback: a rotation over eligible published items that skips anything shown in the last 60 days.
- Days run on Africa/Nairobi time; change the timezone and the repeat window under *Settings*.
- Daily content appears on the `/quotes` and `/affirmations` hubs, the customer dashboard, and wherever you add the **Daily inspiration** section (homepage or sidebar). It never sends email.
- In the newsletter editor, **Insert quote** adds a published quote to a draft. Nothing is scheduled or sent for you.

## Image Studio

1. Choose a quote. Only quotes whose rights allow downloads can be used for final graphics.
2. Choose one of the 12 designs, then adjust colours, fonts, size, layout and the attribution line. Drag the text box on the preview; the dashed lines are the safe area.
3. Warnings appear when contrast is low or the text doesn't fit. The text is never cut off: shorten it or pick a larger size.
4. **Save the design** to reuse it, or export or import it as JSON.
5. **Generate graphics**:
   - Sizes: 1080×1350, 1080×1080, 1000×1500, 1080×1920 and 1200×630, plus a custom size from 320 to 3000 px.
   - Formats: PNG, JPEG or WebP.
   - Jobs run under **Image jobs**. Keep the page open, or run `flask quotes run-image-jobs` on the server.
   - Retry failed items, download single files or a ZIP with a manifest, or **save to the Media Library**. Saving is what makes an image public and counts it as a media usage.
   - Job files are deleted after 14 days.

## Recommendations and social drafts

- **Recommended next steps** (in the quote editor, and for collections and categories) link to articles, products, courses, learning paths or collections. Only published items are ever shown.
- **Social drafts** (in the quote editor) write a caption and hashtags. **Queue** sends a draft to Social publishing, where the normal approval applies. Nothing is posted automatically.

## Import & export

See [IMPORT-FORMATS.md](IMPORT-FORMATS.md). Imports always create drafts. Exports never include people's data, and CSV files are safe to open in spreadsheets.

## Editorial quality and analytics

- **Editorial quality** lists:
  - Missing attributions, unverified third-party quotes and rights not yet established.
  - Duplicates and near-duplicates.
  - Missing alt text.
  - Pages that would be thin if indexed.
  - Links that need checking. **Check links** checks up to 25 at a time.
- **Analytics** counts copies, shares (clicks on a share button; we can't confirm a share happened), downloads, saves and daily views per quote.
  - Counts are anonymous daily totals and follow the site's consent and Do Not Track rules.
  - Search terms and feelings people search for are never stored.

## Quotes pages

**Quotes pages** sets which sections the `/quotes` and `/affirmations` hubs show, in what order and with what headings. Empty sections are hidden automatically.

## Wording

Affirmations and encouragement are reflective content. Don't present them as diagnosis, therapy or treatment, and don't promise they cure or fix anything.
