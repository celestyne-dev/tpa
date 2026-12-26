import { slugify } from "@/utils/format";

/**
 * Headings of a quote collection, with an anchor for each that is unique on the page and
 * is exactly the id the body renders (``ArticleBody`` uses ``block.anchorId`` first).
 *
 * Returns the blocks (headings carry their final ``anchorId``) and the contents tree:
 * level-2 headings, each with the level-3 headings that follow it (for example the
 * questions under "Frequently asked questions").
 */
export function collectionContents(blocks) {
  const used = new Set();
  const unique = (base) => {
    const root = base || "section";
    let id = root;
    for (let n = 2; used.has(id); n += 1) id = `${root}-${n}`;
    used.add(id);
    return id;
  };
  const toc = [];
  const out = (blocks ?? []).map((block) => {
    if (block.type !== "heading" || !block.text) return block;
    const anchorId = unique(block.anchorId ?? block.id ?? slugify(block.text));
    const entry = { id: anchorId, text: block.text, children: [] };
    const parent = toc.at(-1);
    if (block.level === 3 && parent) parent.children.push(entry);
    else toc.push(entry);
    return { ...block, anchorId };
  });
  return { blocks: out, toc };
}

/** Every anchor in the contents, in reading order. */
export function contentsIds(toc) {
  return toc.flatMap((entry) => [entry.id, ...entry.children.map((c) => c.id)]);
}
