"""Digital product imports (``tpa.product/1``): ebooks, workbooks, journals, planners,
printable resources, toolkits and other downloadable products.

Accepted input: a ZIP with ``product.yaml`` (plus ``description.md``, images and the
protected files), or a single ``product.yaml`` / ``.json`` without files.

Created through ``product_admin.create`` (same validation, revision and audit as the product
editor) as a **draft** that is not on sale. Protected files are validated with the product
file checks (``commerce.files.validate_file``: type sniffing, PDF/EPUB/ZIP safety) during
the preview and stored in private product storage — never in public media. Prices are only
added when the package states them explicitly *and* the importer may manage prices; they
are attached to the new draft and change nothing else. Imports never publish, put on sale,
grant entitlements or touch existing products.
"""

from __future__ import annotations

import io
import posixpath
import secrets
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from ...auth.permissions import Permission as P
from ...auth.rbac import effective_permissions
from ...commerce.currency import CURRENCIES, MAX_AMOUNT_MINOR
from ...commerce.files import FileRejected, safe_display_name, validate_file
from ...commerce.product_types import PRODUCT_TYPES
from ...extensions import db
from ...models import (
    Author,
    Entitlement,
    MediaAsset,
    OrderItem,
    Product,
    ProductCategory,
    ProductFile,
    ProductFileVersion,
    Tag,
    User,
)
from ...storage.private_files import category_for, get_private_storage
from ...utils.errors import ValidationError
from ...utils.validation import SLUG_RE, slugify
from .. import audit_service
from ..admin import media_admin
from ..commerce import product_admin, product_files
from . import markdown as md
from .engine import Item, Parsed, register
from .package import MAX_IMAGE_BYTES, Package, as_list, as_text, load_json, load_yaml

SCHEMA = "tpa.product/1"
IMPORTABLE_TYPES = tuple(key for key, t in PRODUCT_TYPES.items() if t.available and key != "course")
IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif")
TEMP_BASE = 2_000_000_000
MAX_FILES = 20
MAX_GALLERY = 12


def _lookup(model, value: Any):
    value = str(value or "").strip()
    if not value:
        return None
    name = Author.display_name if model is Author else model.name
    return db.session.scalar(select(model).where(model.slug == value)) or db.session.scalar(
        select(model).where(func.lower(name) == value.lower())
    )


def _messages(errors: dict[str, Any]) -> list[str]:
    out = []
    for key, value in errors.items():
        label = "" if key == "_unknown" else f"{key}: "
        for message in value if isinstance(value, list) else [value]:
            out.append(f"{label}{message}")
    return out


def _to_minor(value: Any, currency: str) -> int | None:
    exponent = CURRENCIES[currency].exponent
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    minor = amount.scaleb(exponent)
    if minor != minor.to_integral_value() or minor < 0:
        return None
    return int(minor)


class ProductImporter:
    kind = "product"
    label = "Digital products"
    required_permissions = (P.PRODUCTS_CREATE.value, P.PRODUCTS_MANAGE_FILES.value)
    undo_any_permission = P.PRODUCTS_ARCHIVE.value
    templates = [
        {"name": "product-package.zip", "label": "Product package (ZIP)"},
        {
            "name": "product-bundle-example.json",
            "label": "Bundle (JSON, includes existing products)",
        },
    ]

    def check_slug(self, slug: str) -> str | None:
        taken = db.session.scalar(
            select(Product.id).where((Product.slug == slug) | (Product.published_slug == slug))
        )
        return f'"{slug}" is already used by another product.' if taken else None

    # ---- parse ------------------------------------------------------------------------

    def parse(self, package: Package, actor: User) -> Parsed:
        parsed = Parsed()
        item = Item(index=0, type="product")
        parsed.items.append(item)
        try:
            source, root = self._root(package)
        except ValidationError as exc:
            item.errors.append(exc.message)
            return parsed
        item.source = source
        perms = effective_permissions(actor)
        images: dict[str, int] = {}
        image_meta: dict[int, dict[str, str]] = {}

        def image(ref: Any, alt: str, where: str) -> int | None:
            if isinstance(ref, dict):
                alt = str(ref.get("alt") or alt)
                ref = ref.get("file") or (f"media:{ref['media_id']}" if ref.get("media_id") else "")
            ref = str(ref or "").strip()
            if ref.startswith("media:"):
                raw = ref[6:]
                asset = db.session.get(MediaAsset, int(raw)) if raw.isdigit() else None
                if asset is None or asset.status != "active" or asset.visibility != "public":
                    item.errors.append(f"{where}: {ref} is not an active public image.")
                    return None
                return asset.id
            if package.format != "zip":
                item.errors.append(f"{where}: images need a ZIP package or media:123.")
                return None
            try:
                path = package.resolve(ref, source)
            except ValidationError as exc:
                item.errors.append(f"{where}: {exc.message}")
                return None
            if path not in package.files or not path.lower().endswith(IMAGE_TYPES):
                item.errors.append(f'{where}: "{ref}" is not an image in the package.')
                return None
            if len(package.files[path]) > MAX_IMAGE_BYTES:
                item.errors.append(f'{where}: "{ref}" is larger than 10 MB.')
                return None
            temp = images.setdefault(path, TEMP_BASE + len(images) + 1)
            image_meta.setdefault(temp, {"path": path, "alt": alt})
            if not alt:
                item.warnings.append(f"{where} has no alt text.")
            return temp

        if root.get("schema") not in (None, SCHEMA):
            item.errors.append(f"schema must be {SCHEMA}.")
        if root.get("mode", "create") != "create":
            item.errors.append("Only mode: create is supported; edit existing products in the CMS.")
        for ignored in ("status", "sales_status", "published_at", "available_from"):
            if root.get(ignored) not in (None, "", "draft"):
                item.warnings.append(
                    f"{ignored} was ignored: imported products are drafts and not on sale."
                )
        ptype = str(root.get("product_type") or root.get("type") or "").strip()
        if ptype not in IMPORTABLE_TYPES:
            item.errors.append("product_type must be one of: " + ", ".join(IMPORTABLE_TYPES) + ".")
        title = ""
        try:
            title = as_text(root.get("title") or root.get("name"), 200)
        except ValidationError as exc:
            item.errors.append(f"title: {exc.message}")
        if not title:
            item.errors.append("title is required.")
        slug = str(root.get("slug") or "").strip() or slugify(title)[:200].strip("-")
        if slug and not root.get("slug"):
            item.warnings.append(f'No slug given; using "{slug}".')
        if slug and not SLUG_RE.match(slug):
            item.errors.append("Slug: use lowercase letters, numbers and hyphens.")
        elif slug and (problem := self.check_slug(slug)):
            item.errors.append(f"Slug: {problem}")
        item.title, item.slug = title, slug

        data: dict[str, Any] = {}
        for key, field in (
            ("subtitle", "subtitle"),
            ("short_description", "short_description"),
            ("format_label", "format_label"),
            ("language", "language"),
            ("edition", "edition"),
            ("sample_text", "sample_text"),
            ("cover_theme", "cover_theme"),
            ("tax_category", "tax_category"),
        ):
            if root.get(key) not in (None, ""):
                data[field] = root[key] if isinstance(root[key], str) else str(root[key])
        if root.get("summary") and "short_description" not in data:
            data["short_description"] = str(root["summary"])
        if root.get("page_count") not in (None, ""):
            data["page_count"] = root["page_count"]
        audience = root.get("audience")
        if audience:
            data["audience"] = (
                "\n".join(f"- {a}" for a in audience)
                if isinstance(audience, list)
                else str(audience)
            )
        benefits = as_list(root.get("highlights")) + as_list(root.get("benefits"))
        if benefits:
            data["benefits"] = [str(b) for b in benefits]
        # Commerce Studio 2027 editorial sections.
        if outcomes := as_list(root.get("outcomes")):
            data["outcomes"] = [str(o) for o in outcomes]
        if contents := as_list(root.get("table_of_contents") or root.get("contents")):
            data["contents"] = [str(c) for c in contents]
        if related := as_list(root.get("related_articles")):
            data["related_article_slugs"] = [str(r).strip() for r in related]
        if root.get("included"):
            data["included"] = [
                {"title": str(x)} if not isinstance(x, dict) else x
                for x in as_list(root["included"])
            ]
        if root.get("faq"):
            data["faq"] = as_list(root["faq"])
        description = root.get("description")
        if root.get("description_file"):
            try:
                description = package.text(package.resolve(str(root["description_file"]), source))
            except ValidationError as exc:
                item.errors.append(f"description_file: {exc.message}")
        if description:
            conversion = md.to_blocks(str(description))
            data["description"] = conversion.blocks
            item.errors += [f"Description: {m}" for m in conversion.errors]
            item.warnings += [f"Description: {m}" for m in conversion.warnings]
        author = root.get("author")
        if author:
            found = _lookup(Author, author)
            if found is None or found.status != "active":
                item.warnings.append(f'Author "{author}" was not found; left empty.')
            else:
                data["author_id"] = found.id
        category_ids = []
        for value in as_list(root.get("categories") or root.get("category")):
            found = _lookup(ProductCategory, value)
            if found is None:
                item.warnings.append(f'Category "{value}" was not found; skipped.')
            else:
                category_ids.append(found.id)
        if category_ids:
            data["category_ids"] = category_ids
        tag_ids = []
        for value in as_list(root.get("tags")):
            found = _lookup(Tag, value)
            if found is None:
                item.warnings.append(f'Tag "{value}" does not exist; skipped.')
            else:
                tag_ids.append(found.id)
        if tag_ids:
            data["tag_ids"] = tag_ids
        seo = root.get("seo") if isinstance(root.get("seo"), dict) else {}
        if seo.get("title"):
            data["seo_title"] = str(seo["title"])
        if seo.get("meta_description"):
            data["meta_description"] = str(seo["meta_description"])
        if root.get("cover_image"):
            data["cover_media_id"] = image(root["cover_image"], "", "cover_image")
        gallery = []
        for key in ("mockup_image", "mockup", "preview_images", "gallery"):
            for k, ref in enumerate(as_list(root.get(key))):
                media_id = image(ref, "", f"{key} {k + 1}")
                if media_id:
                    gallery.append(media_id)
        if gallery:
            data["gallery"] = list(dict.fromkeys(gallery))[:MAX_GALLERY]
        if root.get("social_image"):
            data["social_image_id"] = image(root["social_image"], "", "social_image")
        data = {k: v for k, v in data.items() if v is not None}

        # Validate with the product editor's own rules (temporary image ids left out).
        check = {
            k: v
            for k, v in data.items()
            if k not in ("cover_media_id", "social_image_id", "gallery")
            or (isinstance(v, int) and v < TEMP_BASE)
        }
        if ptype in IMPORTABLE_TYPES and title:
            _, errors = product_admin._clean({"title": title, **check}, None)
            item.errors += _messages(errors)

        files = self._files(package, root, source, item)
        samples = self._samples(package, root, source, item, files)
        prices = self._prices(root, item, perms)
        includes = self._includes(root, item, perms, ptype, files)
        item.summary = {
            "product_type": ptype,
            "edition": data.get("edition", ""),
            "files": [{"title": f["title"], "name": posixpath.basename(f["path"])} for f in files],
            "samples": [
                {"title": f["title"], "name": posixpath.basename(f["path"])} for f in samples
            ],
            "images": len(images),
            "prices": [
                {"currency": p["currency"], "amount_minor": p["amount_minor"]} for p in prices
            ],
            "includes": [i["title"] for i in includes],
            "status": "draft",
            "sales_status": "coming_soon",
        }
        item.data = {
            "payload": {"product_type": ptype, "title": title, "slug": slug, **data},
            "files": files,
            "samples": samples,
            "prices": prices,
            "includes": [i["id"] for i in includes],
            "image_meta": image_meta,
        }
        return parsed

    def _root(self, package: Package) -> tuple[str, dict[str, Any]]:
        if package.format == "zip":
            for name in ("product.yaml", "product.yml", "product.json"):
                if name in package.files:
                    text = package.text(name)
                    data = (
                        load_json(text, name) if name.endswith(".json") else load_yaml(text, name)
                    )
                    if not isinstance(data, dict):
                        raise ValidationError(f"{name} must be a mapping.")
                    return name, data
            raise ValidationError("The package needs a product.yaml at its top level.")
        name = next(iter(package.files))
        text = package.text(name)
        data = load_json(text, name) if package.format == "json" else load_yaml(text, name)
        if not isinstance(data, dict):
            raise ValidationError(f"{name} must be a mapping.")
        return name, data

    def _files(self, package, root, source, item) -> list[dict[str, Any]]:
        entries = as_list(root.get("files") or root.get("downloads"))
        if len(entries) > MAX_FILES:
            item.errors.append(f"A product can have at most {MAX_FILES} files.")
        files = []
        limits = product_files._limits()
        for k, entry in enumerate(entries[:MAX_FILES]):
            where = f"File {k + 1}"
            entry = {"file": entry} if isinstance(entry, str) else entry
            if not isinstance(entry, dict) or not entry.get("file"):
                item.errors.append(f"{where}: write files as {{file: files/name.pdf, title: …}}.")
                continue
            if package.format != "zip":
                item.errors.append(f"{where}: protected files need a ZIP package.")
                continue
            if entry.get("protected") is False:
                item.errors.append(
                    f"{where}: product files are always protected; use preview images or "
                    "sample_text for public samples."
                )
                continue
            try:
                path = package.resolve(str(entry["file"]), source)
            except ValidationError as exc:
                item.errors.append(f"{where}: {exc.message}")
                continue
            if path not in package.files:
                item.errors.append(f'{where}: "{entry["file"]}" is not in the package.')
                continue
            data = package.files[path]
            if len(data) > limits["max_bytes"]:
                item.errors.append(f"{where}: larger than {limits['max_bytes'] // 1048576} MB.")
                continue
            problem = _validate_bytes(data, path, limits)
            if problem:
                item.errors.append(f'{where} ("{posixpath.basename(path)}"): {problem}')
                continue
            title = str(entry.get("title") or Path(posixpath.basename(path)).stem)[:200]
            files.append(
                {"path": path, "title": title, "description": str(entry.get("description") or "")}
            )
        return files

    def _samples(self, package, root, source, item, files) -> list[dict[str, Any]]:
        """Free public samples (``samples:`` or ``sample_file:``), kept apart from files."""
        from ..commerce import product_samples

        entries = as_list(root.get("samples") or root.get("sample_file"))
        if len(entries) > product_samples.MAX_SAMPLES:
            item.errors.append(f"A product can have at most {product_samples.MAX_SAMPLES} samples.")
        limits = {
            **product_files._limits(),
            "max_bytes": product_samples.MAX_SAMPLE_MB * 1024 * 1024,
            "formats": product_samples.SAMPLE_FORMATS,
        }
        out = []
        for k, entry in enumerate(entries[: product_samples.MAX_SAMPLES]):
            where = f"Sample {k + 1}"
            entry = {"file": entry} if isinstance(entry, str) else entry
            if not isinstance(entry, dict) or not entry.get("file"):
                item.errors.append(
                    f"{where}: write samples as {{file: samples/name.pdf, title: …}}."
                )
                continue
            if package.format != "zip":
                item.errors.append(f"{where}: sample files need a ZIP package.")
                continue
            try:
                path = package.resolve(str(entry["file"]), source)
            except ValidationError as exc:
                item.errors.append(f"{where}: {exc.message}")
                continue
            if path not in package.files:
                item.errors.append(f'{where}: "{entry["file"]}" is not in the package.')
                continue
            if any(path == f["path"] for f in files):
                item.errors.append(f"{where}: a paid file cannot also be a public sample.")
                continue
            data = package.files[path]
            if len(data) > limits["max_bytes"]:
                item.errors.append(f"{where}: larger than {product_samples.MAX_SAMPLE_MB} MB.")
                continue
            problem = _validate_bytes(data, path, limits)
            if problem:
                item.errors.append(f'{where} ("{posixpath.basename(path)}"): {problem}')
                continue
            title = str(entry.get("title") or Path(posixpath.basename(path)).stem)[:200]
            out.append({"path": path, "title": title})
        if out:
            item.warnings.append(
                f"{len(out)} free sample(s) will be public on the product page once it is "
                "published. Never put paid content in samples."
            )
        return out

    def _prices(self, root, item, perms) -> list[dict[str, Any]]:
        raw = as_list(root.get("prices") or root.get("pricing"))
        if not raw and root.get("price") not in (None, ""):
            # Shorthand (USD-first): ``price: "19.99"`` with an optional ``currency``. Without
            # one, the price is in the shop's primary currency (USD by default). Nothing is
            # converted: a KES amount must say ``currency: KES``.
            from ...commerce.currency_policy import primary_currency

            raw = [
                {"currency": root.get("currency") or primary_currency(), "amount": root["price"]}
            ]
        if not raw:
            return []
        if P.PRODUCTS_MANAGE_PRICES.value not in perms:
            item.warnings.append(
                "Prices were not imported (needs products.manage_prices); set them in the "
                "product's pricing tab."
            )
            return []
        prices = []
        for k, entry in enumerate(raw):
            where = f"Price {k + 1}"
            if not isinstance(entry, dict):
                item.errors.append(f"{where}: write prices as {{currency: USD, amount: 12.00}}.")
                continue
            currency = str(entry.get("currency") or "").upper()
            if currency not in CURRENCIES:
                item.errors.append(f"{where}: unsupported currency {currency or '(missing)'}.")
                continue
            minor = (
                entry.get("amount_minor")
                if isinstance(entry.get("amount_minor"), int)
                else _to_minor(entry.get("amount"), currency)
            )
            if minor is None or not 0 <= minor <= MAX_AMOUNT_MINOR:
                item.errors.append(f"{where}: the amount is not a valid {currency} amount.")
                continue
            prices.append({"currency": currency, "amount_minor": minor, "kind": "regular"})
        if prices:
            item.warnings.append(
                "Draft prices will be added to the new product. It stays a draft and not on "
                "sale until you publish it."
            )
        return prices

    def _includes(self, root, item, perms, ptype, files) -> list[dict[str, Any]]:
        """Commerce Studio 2027: a bundle lists the products it includes by slug
        (``includes: [slug, …]``). They must already exist and not be archived; the bundle's
        own price is set separately (nothing is added up or converted). Buyers receive each
        included item through the bundle's verified payment, once."""
        raw = as_list(root.get("includes") or root.get("bundle_items"))
        if ptype != "bundle":
            if raw:
                item.errors.append("includes: only a bundle can include other products.")
            return []
        if files:
            item.errors.append(
                "A bundle has no files of its own: buyers get the files of its products."
            )
        if P.PRODUCTS_MANAGE_BUNDLES.value not in perms:
            item.errors.append("Importing a bundle needs the products.manage_bundles permission.")
            return []
        slugs = [str(s).strip() for s in raw if str(s).strip()]
        if not 2 <= len(slugs) <= 20:
            item.errors.append("includes: list 2 to 20 product slugs for the bundle.")
            return []
        if len(set(slugs)) != len(slugs):
            item.errors.append("includes: each product can be listed once.")
        out = []
        for slug in dict.fromkeys(slugs):
            product = db.session.scalar(select(Product).where(Product.slug == slug))
            if product is None:
                item.errors.append(f'includes: no product with the slug "{slug}".')
            elif product.status == "archived":
                item.errors.append(f'includes: "{product.title}" is archived.')
            else:
                if product.status != "published":
                    item.warnings.append(
                        f'"{product.title}" is not published yet: publish it before the bundle.'
                    )
                out.append({"id": product.id, "title": product.title})
        return out

    # ---- commit -----------------------------------------------------------------------

    def commit(self, package, parsed, actor, written) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for item in parsed.items:
            payload = dict(item.data["payload"])
            payload["slug"] = item.slug or payload["slug"]
            mapping: dict[int, int] = {}
            for temp, meta in item.data["image_meta"].items():
                asset, created = media_admin.upload(
                    package.files[meta["path"]],
                    posixpath.basename(meta["path"]),
                    {"alt_text": meta["alt"]} if meta.get("alt") else {},
                    actor,
                    written,
                )
                mapping[temp] = asset.id
                if created:
                    records.append({"type": "media", "id": asset.id, "path": meta["path"]})
            for field in ("cover_media_id", "social_image_id"):
                if payload.get(field) in mapping:
                    payload[field] = mapping[payload[field]]
            if payload.get("gallery"):
                payload["gallery"] = [mapping.get(i, i) for i in payload["gallery"]]
            product = product_admin.create(payload, actor)
            for position, entry in enumerate(item.data["files"]):
                _store_file(product, package.files[entry["path"]], entry, actor, written, position)
            for entry in item.data.get("samples", []):
                _store_sample(product, package.files[entry["path"]], entry, actor, written)
            for price in item.data["prices"]:
                product_admin.set_price(product, price, actor)
            if item.data.get("includes"):
                product_admin.set_bundle_items(product, item.data["includes"], actor)
            db.session.flush()
            records.append(
                {
                    "type": "product",
                    "id": product.id,
                    "slug": product.slug,
                    "title": product.title,
                    "stamp": product.lock_version,
                }
            )
        return records

    # ---- undo -------------------------------------------------------------------------

    def undo_problem(self, record: dict[str, Any]) -> str | None:
        if record["type"] == "media":
            return None
        product = db.session.get(Product, record["id"])
        if product is None:
            return None
        if product.status != "draft" or product.first_published_at:
            return "it has been published"
        if product.lock_version != record.get("stamp"):
            return "it has been edited since the import"
        for model in (OrderItem, Entitlement):
            if db.session.scalar(
                select(func.count()).select_from(model).where(model.product_id == product.id)
            ):
                return "it has orders or customer access"
        return None

    def undo(self, record: dict[str, Any], actor: User):
        if record["type"] == "product":
            product = db.session.get(Product, record["id"])
            if product is None:
                return []
            keys = [v.storage_key for f in product.files for v in f.versions]
            from ...models import ProductSample

            for sample in db.session.scalars(
                select(ProductSample).where(ProductSample.product_id == product.id)
            ):
                keys.append(sample.storage_key)
                db.session.delete(sample)
            # Versions don't cascade from their file (on purpose, for live products): this
            # unchanged, never-sold draft's versions are removed explicitly first.
            for file in product.files:
                file.current_version_id = None
            db.session.flush()
            for file in product.files:
                for version in list(file.versions):
                    db.session.delete(version)
            db.session.flush()
            audit_service.record(
                "product.deleted",
                "product",
                product.id,
                actor=actor,
                details={"title": product.title, "reason": "import undone"},
            )
            db.session.delete(product)
            db.session.flush()
            storage = get_private_storage()
            return [lambda key=key: storage.delete(key) for key in keys]
        asset = db.session.get(MediaAsset, record["id"])
        if asset is None or media_admin.usages_for(asset):
            return []
        return media_admin.delete(asset, actor)


def _validate_bytes(data: bytes, path: str, limits: dict[str, Any]) -> str | None:
    """The product file checks, on a temporary private copy (deleted at once)."""
    with tempfile.NamedTemporaryFile(prefix="tpa-import-", suffix=Path(path).suffix) as tmp:
        tmp.write(data)
        tmp.flush()
        try:
            validate_file(Path(tmp.name), posixpath.basename(path), limits)
        except FileRejected as exc:
            return str(exc)
    return None


def _store_file(
    product: Product, data: bytes, entry: dict, actor: User, written, position: int
) -> ProductFile:
    """Store one protected file privately (like product_files.upload, without its commits:
    the import's transaction decides, and a failure removes the file again)."""
    storage = get_private_storage()
    limits = product_files._limits()
    name = posixpath.basename(entry["path"])
    tmp, size, digest = storage.receive(io.BytesIO(data), limits["max_bytes"])
    try:
        report = validate_file(tmp, name, limits)
    except FileRejected as exc:
        storage.discard(tmp)
        raise ValidationError(
            "A product file was not accepted.", details={"file": [str(exc)]}
        ) from None
    except BaseException:
        storage.discard(tmp)
        raise
    file = ProductFile(
        public_id=secrets.token_hex(8),
        product_id=product.id,
        title=entry["title"],
        description=entry.get("description", "")[:600],
        position=position,
    )
    db.session.add(file)
    db.session.flush()
    key = (
        f"{category_for(product.product_type)}/{file.public_id}/v1/"
        f"{secrets.token_hex(16)}{report.format.extensions[0]}"
    )
    version = ProductFileVersion(
        file_id=file.id,
        version=1,
        storage_key=key,
        original_filename=safe_display_name(name),
        file_format=report.format.key,
        mime_type=report.format.mime_type,
        size_bytes=size,
        sha256=digest,
        details=report.details,
        scan_status="pending" if product_files.scanner_configured() else "not_configured",
        notes="Imported",
        uploaded_by_id=actor.id,
    )
    db.session.add(version)
    db.session.flush()
    try:
        storage.commit(tmp, key)
    except BaseException:
        storage.discard(tmp)
        raise
    written.callbacks.append(lambda: storage.delete(key))
    file.current_version_id = version.id
    file.status = "active"
    audit_service.record(
        "product_file.uploaded",
        "product",
        product.id,
        actor=actor,
        details={"file_id": file.id, "version": 1, "format": report.format.key, "imported": True},
    )
    return file


def _store_sample(product: Product, data: bytes, entry: dict, actor: User, written) -> None:
    from ...models import ProductSample
    from ..commerce import product_samples

    storage = get_private_storage()
    limits = {
        **product_files._limits(),
        "max_bytes": product_samples.MAX_SAMPLE_MB * 1024 * 1024,
        "formats": product_samples.SAMPLE_FORMATS,
    }
    name = posixpath.basename(entry["path"])
    tmp, size, digest = storage.receive(io.BytesIO(data), limits["max_bytes"])
    try:
        report = validate_file(tmp, name, limits)
    except FileRejected as exc:
        storage.discard(tmp)
        raise ValidationError("A sample was not accepted.", details={"file": [str(exc)]}) from None
    except BaseException:
        storage.discard(tmp)
        raise
    key = f"samples/{secrets.token_hex(8)}/{secrets.token_hex(16)}{report.format.extensions[0]}"
    sample = ProductSample(
        public_id=secrets.token_hex(8),
        product_id=product.id,
        title=entry["title"],
        storage_key=key,
        original_filename=safe_display_name(name),
        file_format=report.format.key,
        mime_type=report.format.mime_type,
        size_bytes=size,
        sha256=digest,
        scan_status="pending" if product_files.scanner_configured() else "not_configured",
        created_by_id=actor.id,
    )
    db.session.add(sample)
    db.session.flush()
    try:
        storage.commit(tmp, key)
    except BaseException:
        storage.discard(tmp)
        raise
    written.callbacks.append(lambda: storage.delete(key))


register(ProductImporter())
