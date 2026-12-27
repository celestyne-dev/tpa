"""Run the real Alembic migrations against a fresh SQLite file."""

from pathlib import Path

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from flask_migrate import downgrade, upgrade
from sqlalchemy import event, inspect, text
from sqlalchemy.orm import configure_mappers, defer, raiseload

from app import create_app
from app.auth.permissions import TEMPLATE_ROLES
from app.auth.rbac import effective_permissions, sync_rbac
from app.extensions import db

MIGRATIONS = str(Path(__file__).resolve().parents[1] / "migrations")


def _real_drift(diff):
    """Ignore one SQLite reflection gap: a foreign key added with ALTER TABLE ... ADD
    COLUMN ... REFERENCES is enforced (checked via PRAGMA below), but SQLAlchemy
    cannot reflect its name or ON DELETE option, so Alembic reports it as changed."""

    def known(op):
        kind = op[0]
        fk = op[1] if kind in ("add_fk", "remove_fk") else None
        return fk is not None and [c.name for c in fk.columns] in (
            ["approved_by_id"],
            ["pending_by_id"],
            ["reusable_section_id"],
            ["parent_id"],
            ["social_image_id"],
            ["published_by_id"],
            ["updated_by_id"],
        )

    return [op for op in diff if not known(op)]


def _app(tmp_path, name):
    url = f"sqlite:///{tmp_path / name}"
    return create_app("testing", {"SQLALCHEMY_DATABASE_URI": url, "SQLALCHEMY_ENGINE_OPTIONS": {}})


def test_upgrade_downgrade_and_no_model_drift(tmp_path):
    url = f"sqlite:///{tmp_path / 'migrations.db'}"
    app = create_app("testing", {"SQLALCHEMY_DATABASE_URI": url, "SQLALCHEMY_ENGINE_OPTIONS": {}})
    with app.app_context():
        upgrade(directory=MIGRATIONS)
        tables = set(inspect(db.engine).get_table_names())
        assert {
            "users",
            "roles",
            "user_roles",
            "articles",
            "topics",
            "tags",
            "authors",
            "media_assets",
            "site_settings",
            "navigation_menus",
            "navigation_items",
            "pages",
            "page_sections",
            "audit_logs",
            "refresh_tokens",
        } <= tables
        kinds = dict(db.session.execute(text("SELECT name, kind FROM roles")).all())
        assert {k for k, v in kinds.items() if v == "system"} == {
            "super_admin",
            "editor",
            "moderator",
            "analyst",
        }
        assert {k for k, v in kinds.items() if v == "template"} == {r.key for r in TEMPLATE_ROLES}

        with db.engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn), db.metadata)
        assert _real_drift(diff) == [], f"Models and migrations differ: {diff}"
        fks = db.session.execute(text("PRAGMA foreign_key_list(articles)")).all()
        assert any(r[3] == "approved_by_id" and r[2] == "users" and r[6] == "SET NULL" for r in fks)
        # The migration's frozen snapshot matches the code catalogue exactly.
        assert set(sync_rbac().values()) == {0}
        db.session.rollback()

        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="base")
        assert set(inspect(db.engine).get_table_names()) <= {"alembic_version"}


def test_app_startup_does_not_create_tables(tmp_path):
    url = f"sqlite:///{tmp_path / 'empty.db'}"
    app = create_app("testing", {"SQLALCHEMY_DATABASE_URI": url, "SQLALCHEMY_ENGINE_OPTIONS": {}})
    with app.app_context():
        assert inspect(db.engine).get_table_names() == []


def test_rbac_upgrade_preserves_users_roles_and_invitations(tmp_path):
    app = _app(tmp_path, "upgrade.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="5e0cca7bc654")
        conn = db.session
        role_ids = dict(conn.execute(text("SELECT name, id FROM roles")).all())
        if not role_ids:  # the previous release created the four roles at first use
            for name in ("super_admin", "editor", "moderator", "analyst"):
                conn.execute(
                    text("INSERT INTO roles (name, description) VALUES (:n, '')"), {"n": name}
                )
            role_ids = dict(conn.execute(text("SELECT name, id FROM roles")).all())
        now = "2026-10-01 10:00:00"
        users = {
            "owner@example.org": ["super_admin"],
            "ed@example.org": ["editor", "analyst"],
            "mod@example.org": ["moderator"],
        }
        for email, roles in users.items():
            uid = conn.execute(
                text(
                    "INSERT INTO users (email, display_name, password_hash, status, "
                    "session_version, created_at, updated_at) "
                    "VALUES (:e, :e, 'x', 'active', 1, :now, :now) RETURNING id"
                ),
                {"e": email, "now": now},
            ).scalar_one()
            for role in roles:
                conn.execute(
                    text(
                        "INSERT INTO user_roles (user_id, role_id, assigned_at) "
                        "VALUES (:u, :r, :now)"
                    ),
                    {"u": uid, "r": role_ids[role], "now": now},
                )
        conn.execute(
            text(
                "INSERT INTO account_tokens (purpose, token_hash, email, roles, created_at, "
                "expires_at, delivery) VALUES ('invitation', :h, 'new@example.org', "
                "'[\"editor\"]', :now, '2099-01-01 00:00:00', 'memory')"
            ),
            {"h": "a" * 64, "now": now},
        )
        conn.commit()
        conn.remove()

        statements = []

        def capture(_conn, _cursor, statement, *_args):
            statements.append(statement.upper())

        event.listen(db.engine, "before_cursor_execute", capture)
        upgrade(directory=MIGRATIONS, revision="7cf88d33a308")
        event.remove(db.engine, "before_cursor_execute", capture)
        # Incremental: nothing is dropped, renamed or rebuilt.
        assert not [s for s in statements if "DROP TABLE" in s or "_ALEMBIC_TMP" in s]
        assert not [s for s in statements if "CREATE TABLE" in s and "PERMISSIONS" not in s]

        from app.models import AccountToken, Role, User

        assert (
            dict(db.session.execute(text("SELECT name, id FROM roles WHERE kind = 'system'")).all())
            == role_ids
        )
        for email, roles in users.items():
            user = db.session.scalar(db.select(User).where(User.email == email))
            assert user.role_names == sorted(roles)
        owner = db.session.scalar(db.select(User).where(User.email == "owner@example.org"))
        editor = db.session.scalar(db.select(User).where(User.email == "ed@example.org"))
        assert db.session.scalar(db.select(Role).where(Role.name == "super_admin")).grants_all
        assert "roles.manage" in effective_permissions(owner)
        # Specs include later additions (Batch 03); at this revision only the original set exists.
        assert {"articles.edit_any", "analytics.view", "articles.publish"} <= effective_permissions(
            editor
        )
        invite = db.session.scalar(db.select(AccountToken))
        assert invite.roles == ["editor"] and invite.used_at is None
        db.session.rollback()
        db.session.remove()

        downgrade(directory=MIGRATIONS, revision="5e0cca7bc654")
        assert db.session.execute(text("SELECT COUNT(*) FROM users")).scalar_one() == 3
        assert db.session.execute(text("SELECT COUNT(*) FROM user_roles")).scalar_one() == 4
        assert db.session.execute(text("SELECT COUNT(*) FROM account_tokens")).scalar_one() == 1
        assert {r[0] for r in db.session.execute(text("SELECT name FROM roles"))} == set(role_ids)


def test_batch03_upgrade_preserves_content_and_adds_permissions(tmp_path):
    """7cf88d33a308 -> a817c9636960: existing data survives, tables are only extended."""
    app = _app(tmp_path, "batch03.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="7cf88d33a308")
        conn = db.session
        now = "2026-10-01 10:00:00"
        uid = conn.execute(
            text(
                "INSERT INTO users (email, display_name, password_hash, status, session_version, "
                "created_at, updated_at) VALUES ('w@example.org', 'W', 'x', 'active', 1, :n, :n) "
                "RETURNING id"
            ),
            {"n": now},
        ).scalar_one()
        writer_role = conn.execute(
            text("SELECT id FROM roles WHERE name = 'content_writer'")
        ).scalar_one()
        conn.execute(
            text("INSERT INTO user_roles (user_id, role_id, assigned_at) VALUES (:u, :r, :n)"),
            {"u": uid, "r": writer_role, "n": now},
        )
        media_id = conn.execute(
            text(
                "INSERT INTO media_assets (filename, mime_type, storage_key, size_bytes, alt_text, "
                "width, height, visibility, created_at) VALUES ('calm.svg', 'image/svg+xml', "
                "'/images/articles/calm.svg', 0, 'Calm', 1600, 1000, 'public', :n) RETURNING id"
            ),
            {"n": now},
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO articles (title, slug, excerpt, body, status, featured, noindex, "
                "source, created_at, updated_at, featured_image_id, review_status) VALUES "
                "('Kept', 'kept', 'e', '[]', 'draft', 0, 0, 'original', :n, :n, :m, 'none')"
            ),
            {"n": now, "m": media_id},
        )
        conn.execute(
            text(
                "INSERT INTO site_settings (key, value, updated_at) VALUES "
                "('site.name', '\"TPA\"', :n)"
            ),
            {"n": now},
        )
        conn.commit()
        conn.remove()

        statements = []

        def capture(_conn, _cursor, statement, *_args):
            statements.append(statement.upper())

        event.listen(db.engine, "before_cursor_execute", capture)
        upgrade(directory=MIGRATIONS, revision="a817c9636960")
        event.remove(db.engine, "before_cursor_execute", capture)
        assert not [s for s in statements if "DROP TABLE" in s or "_ALEMBIC_TMP" in s]
        created = {
            s.split("CREATE TABLE ")[1].split(" ")[0].strip()
            for s in statements
            if "CREATE TABLE" in s
        }
        assert created == {"PUBLISH_JOBS", "REDIRECTS", "MEDIA_VARIANTS", "ARTICLE_REVISIONS"}

        from app.models import Article, MediaAsset, User

        # The sponsorship side table (Batch 07) doesn't exist at this revision yet: never load
        # it (raiseload fails loudly instead of querying). The backref exists once mappers
        # are configured.
        configure_mappers()
        # articles.content_modified_at arrives later (technical release): don't select it.
        article = db.session.scalar(
            db.select(Article)
            .where(Article.slug == "kept")
            .options(
                raiseload(Article.sponsorship),
                defer(Article.content_modified_at),
                # articles.content_type arrives with quote collections: don't select it.
                defer(Article.content_type),
            )
        )
        assert article.lock_version == 1 and article.pending_changes is None
        assert article.featured_image_id == media_id
        # media_assets.category arrives in Batch 08: don't select it at this revision.
        asset = db.session.get(
            MediaAsset, media_id, options=[defer(MediaAsset.category, raiseload=True)]
        )
        assert asset.status == "active" and asset.public_id is None and not asset.variants
        assert asset.as_image()["src"] == "/images/articles/calm.svg"
        writer = db.session.get(User, uid)
        perms = effective_permissions(writer)
        assert {"media.upload", "articles.view_revisions", "articles.preview"} <= perms
        assert "articles.publish" not in perms and "publishing.manage" not in perms
        assert db.session.execute(text("SELECT value FROM site_settings")).scalar_one() == '"TPA"'
        db.session.remove()
        upgrade(directory=MIGRATIONS)  # the catalogue matches the code only at head
        assert set(sync_rbac().values()) == {0}
        db.session.rollback()
        db.session.remove()

        downgrade(directory=MIGRATIONS, revision="7cf88d33a308")
        assert db.session.execute(text("SELECT COUNT(*) FROM articles")).scalar_one() == 1
        assert db.session.execute(text("SELECT COUNT(*) FROM media_assets")).scalar_one() == 1
        assert db.session.execute(text("SELECT COUNT(*) FROM user_roles")).scalar_one() == 1
        keys = set(db.session.scalars(text("SELECT key FROM permissions")))
        assert "media.edit" not in keys and "publishing.view" not in keys


def test_batch04_upgrade_converts_homepage_without_losing_edits(tmp_path):
    """a817c9636960 -> de3d968df6ce: unedited defaults become the Batch 04 homepage,
    edited text is kept, the live homepage gets its first snapshot and custom roles
    keep (only) the equivalent permissions."""
    from app.cms.sections import check_section

    # The Batch 04 hero defaults the migration writes (frozen in the migration itself; the
    # current defaults in app.cms.defaults are the later editorial layout).
    batch04_hero = {
        "eyebrow": "Think Positive Always",
        "heading": "A Better Mindset.",
        "highlight": "A Brighter Life.",
        "body": "Practical encouragement, thoughtful resources, and tools to help you grow "
        "through every season of life.",
        "primary_cta": {
            "label": "Explore Our Resources",
            "url": "/free-resources",
            "style": "",
            "cta_id": None,
        },
        "secondary_cta": {
            "label": "Read Our Articles",
            "url": "/articles",
            "style": "outline",
            "cta_id": None,
        },
    }

    app = _app(tmp_path, "batch04.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="a817c9636960")
        conn = db.session
        now = "2026-10-01 10:00:00"
        page_id = conn.execute(
            text(
                "INSERT INTO pages (slug, title, status, noindex, content, created_at, updated_at) "
                "VALUES ('home', 'Homepage', 'published', 0, '[]', :n, :n) RETURNING id"
            ),
            {"n": now},
        ).scalar_one()
        hero_v1 = {
            "eyebrow": "Think Positive Always",
            "heading": "A Better Mindset.",
            "highlight": "A Brighter Life.",
            "body": "Practical encouragement, thoughtful resources, and tools to help you grow "
            "through every season of life.",
            "primary_cta_label": "Explore Our Resources",
            "primary_cta_url": "/free-resources",
            "secondary_cta_label": "Read Our Articles",
            "secondary_cta_url": "/articles",
        }
        edited = {
            "eyebrow": "Our mission",
            "heading": "Welcome, friend",
            "body": "Edited by the team.",
            "cta_label": "Read our story",
            "cta_url": "/about",
        }
        import json

        for order, (key, stype, variant, content) in enumerate(
            [
                ("hero", "hero", "default", hero_v1),
                ("welcome", "brand_intro", "default", edited),
                ("notes", "rich_text", "default", {"heading": "", "body": "One\n\nTwo"}),
            ]
        ):
            conn.execute(
                text(
                    "INSERT INTO page_sections (page_id, key, section_type, variant, content, "
                    "is_visible, display_order, created_at, updated_at) VALUES "
                    "(:p, :k, :t, :v, :c, 1, :o, :n, :n)"
                ),
                {
                    "p": page_id,
                    "k": key,
                    "t": stype,
                    "v": variant,
                    "c": json.dumps(content),
                    "o": order,
                    "n": now,
                },
            )
        role_id = conn.execute(
            text(
                "INSERT INTO roles (name, label, description, kind, is_active, grants_all) "
                "VALUES ('site_helper', 'Site helper', '', 'custom', 1, 0) RETURNING id"
            )
        ).scalar_one()
        for key in ("pages.view", "pages.edit", "settings.manage"):
            conn.execute(
                text(
                    "INSERT INTO role_permissions (role_id, permission_id) "
                    "SELECT :r, id FROM permissions WHERE key = :k"
                ),
                {"r": role_id, "k": key},
            )
        conn.commit()
        conn.remove()

        statements = []

        def capture(_conn, _cursor, statement, *_args):
            statements.append(statement.upper())

        event.listen(db.engine, "before_cursor_execute", capture)
        upgrade(directory=MIGRATIONS, revision="de3d968df6ce")
        event.remove(db.engine, "before_cursor_execute", capture)
        assert not [s for s in statements if "DROP TABLE" in s or "_ALEMBIC_TMP" in s]
        created = {
            s.split("CREATE TABLE ")[1].split(" ")[0].strip()
            for s in statements
            if "CREATE TABLE" in s
        }
        assert created == {"ANNOUNCEMENTS", "GLOBAL_CTAS", "REUSABLE_SECTIONS", "PAGE_REVISIONS"}

        from app.models import Page, PageRevision, Role

        page = db.session.get(Page, page_id)
        assert (
            page.path == page.published_path == "/" and page.is_system and page.template == "home"
        )
        by_key = {s.key: s for s in page.sections}
        assert by_key["hero"].content == batch04_hero  # unedited -> Batch 04 default
        assert by_key["hero"].variant == "split" and by_key["hero"].design["background"] == "ivory"
        welcome = by_key["welcome"]
        assert welcome.content["heading"] == "Welcome, friend"  # edits are kept
        assert welcome.content["cta"] == {
            "label": "Read our story",
            "url": "/about",
            "style": "outline",
            "cta_id": None,
        }
        assert by_key["notes"].content["body"] == [
            {"type": "paragraph", "text": "One"},
            {"type": "paragraph", "text": "Two"},
        ]
        for section in page.sections:  # converted content is valid in the new editor
            _, errors, _ = check_section(
                section.section_type,
                section.variant,
                section.content,
                section.design,
                section.visibility,
            )
            assert errors == {}, (section.key, errors)
        assert page.published_snapshot["sections"][1]["content"]["heading"] == "Welcome, friend"
        assert db.session.query(PageRevision).filter_by(page_id=page_id).count() == 1
        helper = db.session.get(Role, role_id)
        granted = {p.key for p in helper.permissions}
        assert {"homepage.view", "homepage.edit", "branding.manage"} <= granted
        assert (
            not {"homepage.publish", "pages.publish", "pages.create", "settings.technical"}
            & granted
        )
        db.session.remove()
        upgrade(directory=MIGRATIONS)  # the catalogue matches the code only at head
        assert set(sync_rbac().values()) == {0}
        db.session.rollback()
        db.session.remove()

        # Downgrade restores the Batch 02 field format; upgrading again is safe.
        downgrade(directory=MIGRATIONS, revision="a817c9636960")
        row = db.session.execute(
            text("SELECT content, variant FROM page_sections WHERE key = 'welcome'")
        ).one()
        assert json.loads(row[0])["cta_label"] == "Read our story" and row[1] == "default"
        db.session.remove()
        upgrade(directory=MIGRATIONS)
        page = db.session.get(Page, page_id)
        assert {s.key: s for s in page.sections}["welcome"].content["heading"] == "Welcome, friend"


COMMERCE_TABLES = {
    "PRODUCTS",
    "PRODUCT_CATEGORIES",
    "PRODUCT_CATEGORY_LINKS",
    "PRODUCT_TAGS",
    "PRODUCT_COLLECTIONS",
    "PRODUCT_COLLECTION_ITEMS",
    "PRODUCT_PRICES",
    "PRODUCT_FILES",
    "PRODUCT_FILE_VERSIONS",
    "PRODUCT_REVISIONS",
    "BUNDLE_ITEMS",
    "CUSTOMERS",
    "CUSTOMER_SESSIONS",
    "CUSTOMER_TOKENS",
    "ORDERS",
    "ORDER_ITEMS",
    "PAYMENT_ATTEMPTS",
    "PAYMENT_TRANSACTIONS",
    "PAYMENT_EVENTS",
    "RECEIPTS",
    "REFUNDS",
    "EMAIL_DELIVERIES",
    "ENTITLEMENTS",
    "ENTITLEMENT_EVENTS",
    "DOWNLOAD_GRANTS",
    "DOWNLOAD_EVENTS",
}


def test_batch05_upgrade_preserves_data_and_grants_commerce_roles_only(tmp_path):
    app = _app(tmp_path, "batch05.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="de3d968df6ce")
        conn = db.session
        now = "2026-10-20 09:00:00"
        ids = {}
        for email, role in (
            ("editor@example.org", "editor"),
            ("pm@example.org", "product_manager"),
            ("help@example.org", "customer_support"),
        ):
            uid = conn.execute(
                text(
                    "INSERT INTO users (email, display_name, password_hash, status, "
                    "session_version, created_at, updated_at) VALUES (:e, 'U', 'x', 'active', 1, "
                    ":n, :n) RETURNING id"
                ),
                {"e": email, "n": now},
            ).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO user_roles (user_id, role_id, assigned_at) "
                    "SELECT :u, id, :n FROM roles WHERE name = :r"
                ),
                {"u": uid, "r": role, "n": now},
            )
            ids[role] = uid
        role_id = conn.execute(
            text(
                "INSERT INTO roles (name, label, description, kind, is_active, grants_all) "
                "VALUES ('helper', 'Helper', '', 'custom', 1, 0) RETURNING id"
            )
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO role_permissions (role_id, permission_id) "
                "SELECT :r, id FROM permissions WHERE key = 'pages.view'"
            ),
            {"r": role_id},
        )
        conn.execute(
            text(
                "INSERT INTO site_settings (key, value, updated_at) "
                "VALUES ('site.name', '\"TPA Test\"', :n)"
            ),
            {"n": now},
        )
        conn.commit()
        before = {
            t: conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one()
            for t in ("users", "roles", "user_roles", "role_permissions", "site_settings", "pages")
        }
        conn.remove()

        statements = []

        def capture(_conn, _cursor, statement, *_args):
            statements.append(statement.upper())

        event.listen(db.engine, "before_cursor_execute", capture)
        upgrade(directory=MIGRATIONS, revision="758d4c510551")
        event.remove(db.engine, "before_cursor_execute", capture)
        assert not [s for s in statements if "DROP TABLE" in s or "_ALEMBIC_TMP" in s]
        assert not [s for s in statements if s.lstrip().startswith("ALTER TABLE")]
        created = {
            s.split("CREATE TABLE ")[1].split(" ")[0].strip()
            for s in statements
            if "CREATE TABLE" in s
        }
        assert created == COMMERCE_TABLES

        after = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in before
        }
        assert {k: v for k, v in after.items() if k != "role_permissions"} == {
            k: v for k, v in before.items() if k != "role_permissions"
        }
        assert after["role_permissions"] > before["role_permissions"]

        from app.models import Product, ProductPrice, Role, User

        editor = effective_permissions(db.session.get(User, ids["editor"]))
        assert not {
            p
            for p in editor
            if p.split(".")[0]
            in (
                "products",
                "orders",
                "finance",
                "payments",
                "customers",
                "entitlements",
                "downloads",
                "refunds",
            )
        }
        pm = effective_permissions(db.session.get(User, ids["product_manager"]))
        assert {"products.manage_prices", "products.manage_files", "products.publish"} <= pm
        assert "payments.configure" not in pm and "orders.view" not in pm
        support = effective_permissions(db.session.get(User, ids["customer_support"]))
        assert {"orders.view", "customers.support"} <= support and "refunds.issue" not in support
        helper = db.session.get(Role, role_id)
        assert helper.permission_keys == {"pages.view"}  # custom roles unchanged

        # Checked with SQL: the ORM model already has later (Batch 08) product columns.
        products = db.session.execute(
            text(
                "SELECT id, status, sales_status, page_count, published_snapshot, product_type "
                "FROM products ORDER BY id"
            )
        ).all()
        assert len(products) == 6
        live = [p for p in products if p.status == "published"]
        assert len(live) == 5 and all(p.sales_status == "coming_soon" for p in live)
        assert all(p.page_count is None and p.published_snapshot for p in live)
        bundle = products[-1]
        assert bundle.product_type == "bundle" and bundle.status == "draft"
        items = db.session.execute(
            text("SELECT COUNT(*) FROM bundle_items WHERE bundle_id = :b"), {"b": bundle.id}
        ).scalar_one()
        assert items == 3
        assert db.session.scalar(db.select(db.func.count(ProductPrice.id))) == 0
        db.session.rollback()
        db.session.remove()
        upgrade(directory=MIGRATIONS)  # the code catalogue is ahead of this revision
        assert set(sync_rbac().values()) == {0}
        db.session.rollback()
        db.session.remove()

        downgrade(directory=MIGRATIONS, revision="de3d968df6ce")
        tables = {t.upper() for t in inspect(db.engine).get_table_names()}
        assert not tables & COMMERCE_TABLES
        assert (
            db.session.execute(text("SELECT COUNT(*) FROM users")).scalar_one() == before["users"]
        )
        available = db.session.execute(
            text("SELECT is_available FROM permissions WHERE key = 'products.view'")
        ).scalar_one()
        assert not available
        db.session.remove()
        upgrade(directory=MIGRATIONS)
        assert db.session.scalar(db.select(db.func.count(Product.id))) == 6


def test_starter_catalogue_never_overwrites_admin_products(app):
    import secrets

    from app.models import Product
    from app.services.seed_service import seed_commerce_catalogue

    with app.app_context():
        db.session.add(
            Product(
                public_id=secrets.token_hex(8),
                slug="the-power-of-starting-again",
                product_type="ebook",
                title="Our real edition",
                status="draft",
            )
        )
        db.session.commit()
        first = seed_commerce_catalogue()
        second = seed_commerce_catalogue()
        db.session.commit()
        assert first["products"] == 5 and second["products"] == 0
        mine = db.session.scalar(
            db.select(Product).where(Product.slug == "the-power-of-starting-again")
        )
        assert mine.title == "Our real edition" and mine.status == "draft"


NEWSLETTER_TABLES = {
    "SUBSCRIBERS",
    "SUBSCRIBER_TAGS",
    "SUBSCRIBER_TAG_LINKS",
    "SUBSCRIBER_EVENTS",
    "SUBSCRIBER_SEGMENTS",
    "EMAIL_SUPPRESSIONS",
    "EMAIL_TEMPLATES",
    "EMAIL_CAMPAIGNS",
    "EMAIL_MESSAGES",
    "EMAIL_AUTOMATIONS",
    "EMAIL_AUTOMATION_STEPS",
    "EMAIL_AUTOMATION_ENROLLMENTS",
    "EMAIL_AUTOMATION_EVENTS",
    "LEAD_MAGNETS",
    "LEAD_MAGNET_CLAIMS",
}


def test_batch06_upgrade_adds_newsletter_tables_only_and_preserves_data(tmp_path):
    app = _app(tmp_path, "batch06.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="758d4c510551")
        conn = db.session
        now = "2026-10-23 09:00:00"
        ids = {}
        for email, role in (
            ("editor@example.org", "editor"),
            ("news@example.org", "newsletter_manager"),
            ("mkt@example.org", "marketing_manager"),
        ):
            uid = conn.execute(
                text(
                    "INSERT INTO users (email, display_name, password_hash, status, "
                    "session_version, created_at, updated_at) VALUES (:e, 'U', 'x', 'active', 1, "
                    ":n, :n) RETURNING id"
                ),
                {"e": email, "n": now},
            ).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO user_roles (user_id, role_id, assigned_at) "
                    "SELECT :u, id, :n FROM roles WHERE name = :r"
                ),
                {"u": uid, "r": role, "n": now},
            )
            ids[role] = uid
        conn.execute(
            text(
                "INSERT INTO customers (public_id, email, display_name, status, "
                "is_test_account, support_notes, created_at, updated_at) "
                "VALUES ('c1', 'buyer@example.com', 'B', 'active', 0, '', :n, :n)"
            ),
            {"n": now},
        )
        conn.commit()
        tables = ("users", "roles", "user_roles", "customers", "products", "site_settings", "pages")
        before = {t: conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in tables}
        conn.remove()

        statements = []

        def capture(_conn, _cursor, statement, *_args):
            statements.append(statement.upper())

        event.listen(db.engine, "before_cursor_execute", capture)
        upgrade(directory=MIGRATIONS, revision="0ded798b0061")
        event.remove(db.engine, "before_cursor_execute", capture)
        assert not [s for s in statements if "DROP TABLE" in s or "_ALEMBIC_TMP" in s]
        assert not [s for s in statements if s.lstrip().startswith("ALTER TABLE")]
        created = {
            s.split("CREATE TABLE ")[1].split(" ")[0].strip()
            for s in statements
            if "CREATE TABLE" in s
        }
        assert created == NEWSLETTER_TABLES
        after = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in before
        }
        assert after == before
        # Customers are never turned into subscribers.
        assert db.session.execute(text("SELECT COUNT(*) FROM subscribers")).scalar_one() == 0

        from app.models import User

        editor = effective_permissions(db.session.get(User, ids["editor"]))
        assert not {p for p in editor if p.split(".")[0] in ("newsletters", "subscribers")}
        news = effective_permissions(db.session.get(User, ids["newsletter_manager"]))
        assert {"newsletters.send", "subscribers.export", "lead_magnets.manage"} <= news
        assert "email_settings.manage" not in news
        mkt = effective_permissions(db.session.get(User, ids["marketing_manager"]))
        assert "newsletters.edit" in mkt and "newsletters.send" not in mkt
        db.session.rollback()
        db.session.remove()

        downgrade(directory=MIGRATIONS, revision="758d4c510551")
        names = {t.upper() for t in inspect(db.engine).get_table_names()}
        assert not names & NEWSLETTER_TABLES
        available = db.session.execute(
            text("SELECT is_available FROM permissions WHERE key = 'subscribers.view'")
        ).scalar_one()
        assert not available
        db.session.remove()
        upgrade(directory=MIGRATIONS)  # the code catalogue is ahead of this revision
        assert set(sync_rbac().values()) == {0}
        db.session.rollback()


PARTNERSHIP_TABLES = {
    "AD_PLACEMENTS",
    "AFFILIATE_PROGRAMS",
    "AUDIENCE_METRICS",
    "COMMERCIAL_EVENTS",
    "RATE_CARDS",
    "PARTNERS",
    "PARTNER_CONTACTS",
    "PARTNERSHIP_OPPORTUNITIES",
    "AFFILIATE_LINKS",
    "PARTNERSHIP_INQUIRIES",
    "SPONSORSHIP_CAMPAIGNS",
    "AD_BOOKINGS",
    "AFFILIATE_CLICK_DAILY",
    "AFFILIATE_COMMISSIONS",
    "ARTICLE_SPONSORSHIPS",
    "NEWSLETTER_SPONSORSHIPS",
    "PARTNERSHIP_FINANCE_ENTRIES",
}


def test_batch07_upgrade_adds_partnership_tables_only_and_preserves_data(tmp_path):
    app = _app(tmp_path, "batch07.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="0ded798b0061")
        conn = db.session
        now = "2026-10-26 09:00:00"
        ids = {}
        for email, role in (
            ("writer@example.org", "content_writer"),
            ("pm@example.org", "partnerships_manager"),
            ("fin@example.org", "finance_manager"),
        ):
            uid = conn.execute(
                text(
                    "INSERT INTO users (email, display_name, password_hash, status, "
                    "session_version, created_at, updated_at) VALUES (:e, 'U', 'x', 'active', 1, "
                    ":n, :n) RETURNING id"
                ),
                {"e": email, "n": now},
            ).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO user_roles (user_id, role_id, assigned_at) "
                    "SELECT :u, id, :n FROM roles WHERE name = :r"
                ),
                {"u": uid, "r": role, "n": now},
            )
            ids[role] = uid
        conn.commit()
        tables = ("users", "roles", "user_roles", "site_settings", "pages", "email_campaigns")
        before = {t: conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in tables}
        conn.remove()

        statements = []

        def capture(_conn, _cursor, statement, *_args):
            statements.append(statement.upper())

        event.listen(db.engine, "before_cursor_execute", capture)
        upgrade(directory=MIGRATIONS, revision="4a65b8174c82")
        event.remove(db.engine, "before_cursor_execute", capture)
        assert not [s for s in statements if "DROP TABLE" in s or "_ALEMBIC_TMP" in s]
        assert not [s for s in statements if s.lstrip().startswith("ALTER TABLE")]
        created = {
            s.split("CREATE TABLE ")[1].split(" ")[0].strip()
            for s in statements
            if "CREATE TABLE" in s
        }
        assert created == PARTNERSHIP_TABLES
        after = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in before
        }
        assert after == before

        from app.models import User

        writer = effective_permissions(db.session.get(User, ids["content_writer"]))
        commercial = ("partnerships", "sponsorships", "advertising", "affiliates", "media_kit")
        assert not {p for p in writer if p.split(".")[0] in commercial or "partnership" in p}
        pm = effective_permissions(db.session.get(User, ids["partnerships_manager"]))
        assert {"partnerships.manage", "advertising.manage_bookings"} <= pm
        assert "partnership_finance.manage" not in pm
        fin = effective_permissions(db.session.get(User, ids["finance_manager"]))
        assert {"partnership_finance.manage", "partnership_reports.export"} <= fin
        db.session.remove()
        upgrade(directory=MIGRATIONS)  # the code catalogue is ahead of this revision
        assert set(sync_rbac().values()) == {0}
        db.session.rollback()
        db.session.remove()

        downgrade(directory=MIGRATIONS, revision="0ded798b0061")
        names = {t.upper() for t in inspect(db.engine).get_table_names()}
        assert not names & PARTNERSHIP_TABLES
        db.session.remove()
        upgrade(directory=MIGRATIONS)


def test_batch076_guest_checkout_upgrade_preserves_orders_and_downgrades_safely(tmp_path):
    import pytest

    app = _app(tmp_path, "batch076.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="4a65b8174c82")
        conn = db.session
        now = "2026-10-26 09:00:00"
        cid = conn.execute(
            text(
                "INSERT INTO customers (public_id, email, display_name, password_hash, status, "
                "is_test_account, support_notes, created_at, updated_at) VALUES "
                "('c1', 'reader@example.com', 'Reader', 'x', 'active', 0, '', :n, :n) "
                "RETURNING id"
            ),
            {"n": now},
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO orders (number, public_id, customer_id, email, status, currency, "
                "subtotal_minor, discount_minor, tax_minor, total_minor, refunded_minor, provider, "
                "mode, idempotency_key, cart_hash, terms_version, needs_review, review_reason, "
                "notes, created_at, updated_at) VALUES ('TPA-1', 'o1', :c, 'reader@example.com', "
                "'paid', 'USD', 1500, 0, 0, 1500, 0, 'paystack', 'test', 'k1', 'h1', 'v1', 0, '', "
                "'', :n, :n)"
            ),
            {"c": cid, "n": now},
        )
        conn.execute(
            text(
                "INSERT INTO customer_tokens (customer_id, purpose, token_hash, expires_at, "
                "created_at) VALUES (:c, 'verify_email', 'h', :n, :n)"
            ),
            {"c": cid, "n": now},
        )
        conn.execute(
            text(
                "INSERT INTO customer_sessions (customer_id, token_hash, csrf_hash, created_at, "
                "last_seen_at, expires_at, user_agent) VALUES (:c, 's', 'c', :n, :n, :n, '')"
            ),
            {"c": cid, "n": now},
        )
        conn.commit()
        # customer_sessions/customer_tokens cascade on delete: a careless rebuild of
        # "customers" would silently empty them.
        counts = ("customers", "orders", "customer_tokens", "customer_sessions")
        before = {t: conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts}
        conn.remove()

        upgrade(directory=MIGRATIONS, revision="a136d95dd67c")
        after = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        assert after == before
        assert db.session.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
        assert db.session.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        row = db.session.execute(
            text("SELECT number, status, is_guest, guest_token_hash FROM orders")
        ).one()
        assert tuple(row) == ("TPA-1", "paid", 0, None)  # existing orders are account orders
        db.session.execute(
            text(
                "INSERT INTO customers (public_id, email, display_name, status, is_test_account, "
                "support_notes, created_at, updated_at) VALUES ('g1', 'guest@example.com', '', "
                "'guest', 0, '', :n, :n)"
            ),
            {"n": now},
        )
        db.session.commit()
        db.session.remove()
        # Guest buyer records would violate the old constraint: the downgrade refuses.
        with pytest.raises(SystemExit):  # Flask-Migrate reports the RuntimeError and exits
            downgrade(directory=MIGRATIONS, revision="4a65b8174c82")
        db.session.remove()
        assert db.session.execute(text("SELECT COUNT(*) FROM customers")).scalar_one() == 2
        db.session.execute(text("DELETE FROM customers WHERE status = 'guest'"))
        db.session.commit()
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="4a65b8174c82")
        columns = {c["name"] for c in inspect(db.engine).get_columns("orders")}
        assert "is_guest" not in columns and "guest_token_hash" not in columns
        assert db.session.execute(text("SELECT number FROM orders")).scalar_one() == "TPA-1"
        db.session.remove()
        upgrade(directory=MIGRATIONS)


def test_batch09_courses_upgrade_is_additive_and_downgrade_protects_learners(tmp_path):
    import pytest

    app = _app(tmp_path, "batch09.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="c3e8d1f20b47")
        now = "2026-10-27 09:00:00"
        db.session.execute(
            text(
                "INSERT INTO customers (public_id, email, display_name, password_hash, status, "
                "is_test_account, support_notes, created_at, updated_at) VALUES "
                "('c1', 'reader@example.com', 'Reader', 'x', 'active', 0, '', :n, :n)"
            ),
            {"n": now},
        )
        db.session.commit()
        counts = ("customers", "permissions", "roles", "role_permissions")
        before = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        db.session.remove()

        upgrade(directory=MIGRATIONS, revision="d4f9a2c61e58")
        tables = set(inspect(db.engine).get_table_names())
        assert {
            "courses",
            "course_categories",
            "course_topics",
            "course_modules",
            "course_lessons",
            "course_assessments",
            "assessment_questions",
            "course_enrollments",
            "lesson_progress",
            "assessment_attempts",
            "course_certificates",
        } <= tables
        after = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        assert after["customers"] == before["customers"] and after["roles"] == before["roles"]
        assert after["permissions"] == before["permissions"] + 10
        assert db.session.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        # (That the frozen grants match the code is checked at the head revision below:
        # later batches add permissions, so a sync here would add those.)
        placeholder = db.session.execute(
            text("SELECT is_available FROM permissions WHERE key = 'courses.manage'")
        ).scalar_one()
        assert placeholder in (0, False)
        editor_perms = set(
            db.session.execute(
                text(
                    "SELECT p.key FROM permissions p JOIN role_permissions rp ON rp.permission_id = p.id "
                    "JOIN roles r ON r.id = rp.role_id WHERE r.name = 'editor' AND p.key LIKE 'courses.%'"
                )
            ).scalars()
        )
        assert "courses.publish" in editor_perms and "courses.view_enrollments" not in editor_perms

        db.session.execute(
            text(
                "INSERT INTO courses (public_id, slug, title, subtitle, summary, description, "
                "outcomes, prerequisites, audience, level, access_type, availability, "
                "enrollment_open, certificate_enabled, is_featured, featured_order, noindex, "
                "status, lock_version, created_at, updated_at) VALUES ('k1', 'kept', 'Kept', '', "
                "'', '[]', '[]', '[]', '[]', 'all_levels', 'free', 'available', 1, 1, 0, 0, 0, "
                "'draft', 1, :n, :n)"
            ),
            {"n": now},
        )
        db.session.commit()
        db.session.remove()
        with pytest.raises(SystemExit):  # refuses: learners' records would be deleted
            downgrade(directory=MIGRATIONS, revision="c3e8d1f20b47")
        db.session.remove()
        assert db.session.execute(text("SELECT COUNT(*) FROM courses")).scalar_one() == 1
        db.session.execute(text("DELETE FROM courses"))
        db.session.commit()
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="c3e8d1f20b47")
        assert "courses" not in set(inspect(db.engine).get_table_names())
        restored = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        assert restored == before
        db.session.remove()
        upgrade(directory=MIGRATIONS)
        assert set(sync_rbac().values()) == {0}  # re-upgrading lands on the same state


def test_batch09_upgrade_after_an_early_rbac_sync(tmp_path):
    """If the new code's RBAC sync runs before the migration, the result is the same."""
    app = _app(tmp_path, "batch09-sync.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="c3e8d1f20b47")
        sync_rbac()
        db.session.commit()
        db.session.remove()
        upgrade(directory=MIGRATIONS)
        assert set(sync_rbac().values()) == {0}
        db.session.rollback()


def test_batch091_study_upgrade_preserves_content_and_downgrade_protects_learners(tmp_path):
    """Lesson content survives word for word (gaining block/checklist ids), published
    lessons get revision 1 and a search entry, and the downgrade refuses to delete
    learners' study records or unpublished drafts."""
    import json

    import pytest

    app = _app(tmp_path, "batch091.db")
    body = [
        {"type": "paragraph", "text": "Breathe in slowly."},
        {"type": "checklist", "title": "Before bed", "items": ["Phone away", "Curtains"]},
    ]
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="d4f9a2c61e58")
        now = "2026-10-27 09:00:00"
        db.session.execute(
            text(
                "INSERT INTO customers (id, public_id, email, display_name, password_hash, status, "
                "is_test_account, support_notes, created_at, updated_at) VALUES "
                "(1, 'c1', 'reader@example.com', 'Reader', 'x', 'active', 0, '', :n, :n)"
            ),
            {"n": now},
        )
        db.session.execute(
            text(
                "INSERT INTO courses (id, public_id, slug, title, subtitle, summary, description, "
                "outcomes, prerequisites, audience, level, access_type, availability, "
                "enrollment_open, certificate_enabled, is_featured, featured_order, noindex, "
                "status, lock_version, created_at, updated_at) VALUES (1, 'k1', 'kept', 'Kept', "
                "'', '', '[]', '[]', '[]', '[]', 'all_levels', 'free', 'available', 1, 1, 0, 0, 0, "
                "'published', 1, :n, :n)"
            ),
            {"n": now},
        )
        db.session.execute(
            text(
                "INSERT INTO course_modules (id, course_id, title, description, objectives, "
                "position, created_at, updated_at) VALUES (1, 1, 'M', '', '[]', 0, :n, :n)"
            ),
            {"n": now},
        )
        for lesson_id, status in ((1, "published"), (2, "draft")):
            db.session.execute(
                text(
                    "INSERT INTO course_lessons (id, course_id, module_id, slug, title, summary, "
                    "body, status, is_preview, completion_required, position, created_at, "
                    "updated_at) VALUES (:id, 1, 1, :slug, 'Lesson', '', :body, :status, 0, 1, "
                    ":pos, :n, :n)"
                ),
                {
                    "id": lesson_id,
                    "slug": f"lesson-{lesson_id}",
                    "body": json.dumps(body),
                    "status": status,
                    "pos": lesson_id,
                    "n": now,
                },
            )
        db.session.execute(
            text(
                "INSERT INTO course_enrollments (id, customer_id, course_id, source, status, "
                "enrolled_at, progress_percent, revoked_reason) VALUES "
                "(1, 1, 1, 'free', 'active', :n, 50, '')"
            ),
            {"n": now},
        )
        db.session.execute(
            text(
                "INSERT INTO lesson_progress (enrollment_id, lesson_id, first_viewed_at, "
                "last_viewed_at, acknowledged, responses) VALUES (1, 1, :n, :n, '[]', '{}')"
            ),
            {"n": now},
        )
        db.session.commit()
        db.session.remove()

        upgrade(directory=MIGRATIONS, revision="e5a7c3b91d20")
        # (Frozen grants are compared with the code at the head revision, below: later
        # batches add permissions, so a sync at this revision would add those.)
        rows = db.session.execute(
            text(
                "SELECT id, body, live_revision, lock_version, draft FROM course_lessons ORDER BY id"
            )
        ).fetchall()
        for row in rows:
            migrated = json.loads(row.body) if isinstance(row.body, str) else row.body
            assert [b["type"] for b in migrated] == ["paragraph", "checklist"]
            assert migrated[0]["text"] == "Breathe in slowly." and migrated[0]["uid"]
            assert [i["text"] for i in migrated[1]["items"]] == ["Phone away", "Curtains"]
            assert all(i["id"] for i in migrated[1]["items"]) and row.lock_version == 1
            assert row.draft is None
        assert [r.live_revision for r in rows] == [1, None]
        revision = db.session.execute(
            text("SELECT lesson_id, number, action, title FROM course_lesson_revisions")
        ).fetchall()
        assert [tuple(r) for r in revision] == [(1, 1, "migrated", "Lesson")]
        search = db.session.execute(
            text("SELECT lesson_id, content FROM course_lesson_search")
        ).fetchall()
        assert [r.lesson_id for r in search] == [1] and "Breathe in slowly." in search[0].content
        progress = db.session.execute(text("SELECT checklist, position FROM lesson_progress")).one()
        assert progress.checklist in ("[]", []) and progress.position is None
        assert db.session.execute(text("SELECT COUNT(*) FROM course_enrollments")).scalar_one() == 1
        assert db.session.execute(text("PRAGMA foreign_key_check")).fetchall() == []

        # Learners' notes block the downgrade; so do unpublished drafts.
        db.session.execute(
            text(
                "INSERT INTO learner_notes (public_id, customer_id, course_id, lesson_id, "
                "lesson_title, body, created_at, updated_at) VALUES "
                "('n1', 1, 1, 1, 'Lesson', 'Mine', :n, :n)"
            ),
            {"n": now},
        )
        db.session.commit()
        db.session.remove()
        with pytest.raises(SystemExit):
            downgrade(directory=MIGRATIONS, revision="d4f9a2c61e58")
        db.session.remove()
        db.session.execute(text("DELETE FROM learner_notes"))
        db.session.execute(
            text('UPDATE course_lessons SET draft = \'{"title": "x"}\' WHERE id = 2')
        )
        db.session.commit()
        db.session.remove()
        with pytest.raises(SystemExit):
            downgrade(directory=MIGRATIONS, revision="d4f9a2c61e58")
        db.session.remove()
        db.session.execute(text("UPDATE course_lessons SET draft = NULL"))
        db.session.commit()
        db.session.remove()

        downgrade(directory=MIGRATIONS, revision="d4f9a2c61e58")
        tables = set(inspect(db.engine).get_table_names())
        assert "learner_notes" not in tables and "course_lesson_revisions" not in tables
        restored = db.session.execute(
            text("SELECT body FROM course_lessons WHERE id = 1")
        ).scalar_one()
        restored = json.loads(restored) if isinstance(restored, str) else restored
        assert restored == body  # the Batch 09 format, word for word
        assert (
            db.session.execute(
                text("SELECT COUNT(*) FROM permissions WHERE key = 'courses.view_drafts'")
            ).scalar_one()
            == 0
        )
        db.session.remove()
        upgrade(directory=MIGRATIONS)
        assert set(sync_rbac().values()) == {0}


def test_batch092_assignments_upgrade_is_additive_and_downgrade_protects_work(tmp_path):
    """Existing accounts, courses, progress and certificates are untouched; the RBAC
    grants match the code; downgrade refuses while any assignment exists."""
    import pytest

    app = _app(tmp_path, "batch092.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="e5a7c3b91d20")
        now = "2026-10-28 09:00:00"
        db.session.execute(
            text(
                "INSERT INTO customers (id, public_id, email, display_name, password_hash, status, "
                "is_test_account, support_notes, created_at, updated_at) VALUES "
                "(1, 'c1', 'reader@example.com', 'Reader', 'x', 'active', 0, '', :n, :n)"
            ),
            {"n": now},
        )
        db.session.execute(
            text(
                "INSERT INTO courses (id, public_id, slug, title, subtitle, summary, description, "
                "outcomes, prerequisites, audience, level, access_type, availability, "
                "enrollment_open, certificate_enabled, is_featured, featured_order, noindex, "
                "status, lock_version, created_at, updated_at) VALUES (1, 'k1', 'kept', 'Kept', "
                "'', '', '[]', '[]', '[]', '[]', 'all_levels', 'free', 'available', 1, 1, 0, 0, 0, "
                "'published', 1, :n, :n)"
            ),
            {"n": now},
        )
        db.session.execute(
            text(
                "INSERT INTO course_enrollments (id, customer_id, course_id, source, status, "
                "enrolled_at, progress_percent, completed_at, revoked_reason) VALUES "
                "(1, 1, 1, 'free', 'active', :n, 100, :n, '')"
            ),
            {"n": now},
        )
        db.session.execute(
            text(
                "INSERT INTO course_certificates (code, enrollment_id, customer_id, course_id, "
                "recipient_name, course_title, issued_at, revoked_reason, correction_note) VALUES "
                "('TPA-AAAA-BBBB-CCCC', 1, 1, 1, 'Reader', 'Kept', :n, '', '')"
            ),
            {"n": now},
        )
        db.session.commit()
        counts = ("customers", "courses", "course_enrollments", "course_certificates", "roles")
        before = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        db.session.remove()

        upgrade(directory=MIGRATIONS, revision="f6b8d4a2c913")
        tables = set(inspect(db.engine).get_table_names())
        assert {
            "course_assignments",
            "assignment_rubrics",
            "assignment_submissions",
            "assignment_attempts",
            "assignment_grades",
            "assignment_files",
            "assignment_exceptions",
            "course_assessors",
        } <= tables
        after = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        assert after == before
        assert db.session.execute(
            text("SELECT completed_at FROM course_enrollments WHERE id = 1")
        ).scalar_one()
        assert db.session.execute(text("PRAGMA foreign_key_check")).fetchall() == []

        db.session.execute(
            text(
                "INSERT INTO course_assignments (public_id, course_id, kind, title, instructions, "
                "prompts, requirements, required, resubmission_policy, late_policy, status, "
                "position, lock_version, created_at, updated_at) VALUES ('a1', 1, 'essay', 'A', "
                "'', '[]', '{}', 1, 'none', 'block', 'draft', 0, 1, :n, :n)"
            ),
            {"n": now},
        )
        db.session.commit()
        db.session.remove()
        with pytest.raises(SystemExit):  # refuses: learners' work would be deleted
            downgrade(directory=MIGRATIONS, revision="e5a7c3b91d20")
        db.session.remove()
        db.session.execute(text("DELETE FROM course_assignments"))
        db.session.commit()
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="e5a7c3b91d20")
        assert "course_assignments" not in set(inspect(db.engine).get_table_names())
        restored = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        assert restored == before
        assert (
            db.session.execute(
                text("SELECT COUNT(*) FROM permissions WHERE key LIKE 'assignments.%'")
            ).scalar_one()
            == 0
        )
        db.session.remove()
        upgrade(directory=MIGRATIONS)
        assert set(sync_rbac().values()) == {0}


def test_batch092_question_banks_preserve_attempts_and_downgrade_protects_data(tmp_path):
    """Existing quizzes keep behaving as before, existing attempts become "submitted" with
    their scores and times intact, completion and certificates are untouched; downgrade
    refuses while question banks or started attempts exist."""
    import pytest

    app = _app(tmp_path, "batch092_banks.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="f6b8d4a2c913")
        now = "2026-10-29 09:00:00"
        for sql in (
            "INSERT INTO customers (id, public_id, email, display_name, password_hash, status, "
            "is_test_account, support_notes, created_at, updated_at) VALUES "
            "(1, 'c1', 'reader@example.com', 'Reader', 'x', 'active', 0, '', :n, :n)",
            "INSERT INTO courses (id, public_id, slug, title, subtitle, summary, description, "
            "outcomes, prerequisites, audience, level, access_type, availability, "
            "enrollment_open, certificate_enabled, is_featured, featured_order, noindex, "
            "status, lock_version, created_at, updated_at) VALUES (1, 'k1', 'kept', 'Kept', "
            "'', '', '[]', '[]', '[]', '[]', 'all_levels', 'free', 'available', 1, 1, 0, 0, 0, "
            "'published', 1, :n, :n)",
            "INSERT INTO course_enrollments (id, customer_id, course_id, source, status, "
            "enrolled_at, progress_percent, completed_at, revoked_reason) VALUES "
            "(1, 1, 1, 'free', 'active', :n, 100, :n, '')",
            "INSERT INTO course_certificates (code, enrollment_id, customer_id, course_id, "
            "recipient_name, course_title, issued_at, revoked_reason, correction_note) VALUES "
            "('TPA-AAAA-BBBB-CCCC', 1, 1, 1, 'Reader', 'Kept', :n, '', '')",
            "INSERT INTO course_assessments (id, course_id, kind, title, description, "
            "passing_score, max_attempts, show_answers, required_for_completion, status, "
            "position, created_at, updated_at) VALUES (1, 1, 'quiz', 'Check-in', '', 60, 3, "
            "'after_submit', 1, 'published', 0, :n, :n)",
            "INSERT INTO assessment_questions (id, assessment_id, kind, prompt, help_text, "
            "options, correct, explanation, settings, points, required, position, created_at, "
            "updated_at) VALUES (1, 1, 'true_false', 'Sleep matters.', '', "
            '\'[{"id": "true", "text": "True"}, {"id": "false", "text": "False"}]\', '
            "'[\"true\"]', '', '{}', 1, 1, 0, :n, :n)",
            "INSERT INTO assessment_attempts (id, assessment_id, enrollment_id, attempt_number, "
            "answers, results, score, max_score, percent, passed, submitted_at) VALUES "
            "(1, 1, 1, 1, '{\"1\": \"true\"}', '[]', 1, 1, 100, 1, :n)",
        ):
            db.session.execute(text(sql), {"n": now})
        db.session.commit()
        counts = (
            "customers",
            "courses",
            "course_enrollments",
            "course_certificates",
            "course_assessments",
            "assessment_questions",
            "assessment_attempts",
        )
        before = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        db.session.remove()

        upgrade(directory=MIGRATIONS, revision="a7c9e5b3d104")
        assert {"question_banks", "bank_questions"} <= set(inspect(db.engine).get_table_names())
        after = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        assert after == before
        row = db.session.execute(
            text(
                "SELECT status, score, percent, passed, submitted_at, started_at, snapshot, "
                "lock_version FROM assessment_attempts WHERE id = 1"
            )
        ).one()
        assert row[0] == "submitted" and row[1:4] == (1, 100, 1)
        assert str(row[4]).startswith("2026-10-29 09:00:00") and row[5] is None and row[6] is None
        assert row[7] == 1
        quiz = db.session.execute(
            text(
                "SELECT practice, time_limit_minutes, selection, shuffle_questions, "
                "shuffle_options, required_for_completion FROM course_assessments WHERE id = 1"
            )
        ).one()
        assert tuple(quiz) == (0, None, None, 0, 0, 1)
        assert db.session.execute(
            text("SELECT completed_at FROM course_enrollments WHERE id = 1")
        ).scalar_one()
        assert db.session.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        db.session.rollback()

        from app.models import CourseEnrollment
        from app.services.courses import learning

        # completion_snapshot is added by a later revision (c3e9a5f17b42).
        # courses.format is added by a later revision (a4d7e2c9b630) and the learning
        # services load courses through joined relationships: give this check a temporary
        # column, removed again before the real upgrade adds it.
        db.session.execute(
            text("ALTER TABLE courses ADD COLUMN format VARCHAR(20) NOT NULL DEFAULT 'course'")
        )
        # products.outcomes/contents/related_article_slugs come from b3f6d2a8c041.
        for column in ("outcomes", "contents", "related_article_slugs"):
            db.session.execute(
                text(f"ALTER TABLE products ADD COLUMN {column} JSON NOT NULL DEFAULT '[]'")
            )
        db.session.commit()
        enrollment = db.session.get(
            CourseEnrollment, 1, options=[defer(CourseEnrollment.completion_snapshot)]
        )
        state = learning.progress(enrollment)
        assert state["required_assessments"] == 1 and state["completed_assessments"] == 1
        db.session.rollback()
        db.session.execute(text("ALTER TABLE courses DROP COLUMN format"))
        for column in ("outcomes", "contents", "related_article_slugs"):
            db.session.execute(text(f"ALTER TABLE products DROP COLUMN {column}"))
        db.session.commit()

        db.session.execute(
            text(
                "INSERT INTO question_banks (public_id, title, description, status, "
                "lock_version, created_at, updated_at) VALUES ('qb1', 'Bank', '', 'active', 1, "
                ":n, :n)"
            ),
            {"n": now},
        )
        db.session.commit()
        db.session.remove()
        with pytest.raises(SystemExit):  # refuses: banks would be lost
            downgrade(directory=MIGRATIONS, revision="f6b8d4a2c913")
        db.session.remove()
        db.session.execute(text("DELETE FROM question_banks"))
        db.session.commit()
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="f6b8d4a2c913")
        assert "question_banks" not in set(inspect(db.engine).get_table_names())
        restored = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        assert restored == before
        assert (
            db.session.execute(
                text("SELECT percent FROM assessment_attempts WHERE id = 1")
            ).scalar_one()
            == 100
        )
        assert (
            db.session.execute(
                text("SELECT COUNT(*) FROM permissions WHERE key LIKE 'question_banks.%'")
            ).scalar_one()
            == 0
        )
        db.session.remove()
        upgrade(directory=MIGRATIONS)
        assert set(sync_rbac().values()) == {0}


def test_batch101_membership_plans_upgrade_is_additive_and_downgrade_protects_plans(tmp_path):
    """New tables only; existing purchases and entitlements are untouched; the
    memberships.manage placeholder becomes available; RBAC matches the code at head;
    downgrade refuses while plans exist and restores the placeholder."""
    import pytest

    app = _app(tmp_path, "batch101.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="a7c9e5b3d104")
        manage = db.session.execute(
            text("SELECT label, is_available FROM permissions WHERE key = 'memberships.manage'")
        ).one()
        assert manage == ("Manage memberships", 0)
        counts = ("roles", "permissions", "products", "entitlements", "orders")
        before = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        db.session.remove()

        upgrade(directory=MIGRATIONS, revision="b8d0f6c4e215")
        tables = set(inspect(db.engine).get_table_names())
        assert {"membership_plans", "membership_plan_prices", "membership_plan_access"} <= tables
        indexes = {i["name"] for i in inspect(db.engine).get_indexes("membership_plan_prices")}
        assert "uq_membership_plan_prices_active" in indexes
        after = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        assert after["permissions"] == before["permissions"] + 2
        assert {k: v for k, v in after.items() if k != "permissions"} == {
            k: v for k, v in before.items() if k != "permissions"
        }
        manage = db.session.execute(
            text("SELECT label, is_available FROM permissions WHERE key = 'memberships.manage'")
        ).one()
        assert manage == ("Manage membership plans", 1)
        # At this revision only the Batch 10.1 grants exist (sync_rbac() would also add
        # permissions from later batches, so head-level sync is checked after upgrade below).
        from app.auth.permissions import BATCH_10_GRANTS

        rows = db.session.execute(
            text(
                "SELECT r.name, p.key FROM role_permissions rp "
                "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id "
                "WHERE p.key LIKE 'memberships.%'"
            )
        ).all()
        granted: dict[str, set[str]] = {}
        for role, key in rows:
            granted.setdefault(role, set()).add(key)
        expected = {r: set(k) for r, k in BATCH_10_GRANTS.items() if r in granted}
        assert {r: k for r, k in granted.items() if r in BATCH_10_GRANTS} == expected
        assert set(granted) - set(BATCH_10_GRANTS) <= {"super_admin"}
        db.session.rollback()

        now = "2026-10-28 09:00:00"
        db.session.execute(
            text(
                "INSERT INTO membership_plans (public_id, slug, name, tagline, description, "
                "benefits, tier_rank, status, lock_version, created_at, updated_at) VALUES "
                "('mp1', 'circle', 'Circle', '', '', '[]', 1, 'draft', 1, :n, :n)"
            ),
            {"n": now},
        )
        # The partial unique index allows retired history but one active price per interval.
        for status in ("retired", "active"):
            db.session.execute(
                text(
                    "INSERT INTO membership_plan_prices (public_id, plan_id, interval, currency, "
                    "amount_minor, status, created_at) VALUES (:p, 1, 'month', 'USD', 999, :s, :n)"
                ),
                {"p": f"pr-{status}", "s": status, "n": now},
            )
        db.session.commit()
        with pytest.raises(Exception):  # noqa: B017
            db.session.execute(
                text(
                    "INSERT INTO membership_plan_prices (public_id, plan_id, interval, currency, "
                    "amount_minor, status, created_at) VALUES ('dup', 1, 'month', 'USD', 1, "
                    "'active', :n)"
                ),
                {"n": now},
            )
        db.session.rollback()
        db.session.remove()
        with pytest.raises(SystemExit):  # refuses: plans would be deleted
            downgrade(directory=MIGRATIONS, revision="a7c9e5b3d104")
        db.session.remove()
        db.session.execute(text("DELETE FROM membership_plans"))
        db.session.commit()
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="a7c9e5b3d104")
        assert "membership_plans" not in set(inspect(db.engine).get_table_names())
        manage = db.session.execute(
            text("SELECT label, is_available FROM permissions WHERE key = 'memberships.manage'")
        ).one()
        assert manage == ("Manage memberships", 0)
        restored = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        assert restored == before
        db.session.remove()
        upgrade(directory=MIGRATIONS)
        assert set(sync_rbac().values()) == {0}


def test_batch102_subscription_upgrade_preserves_orders_and_downgrade_protects_billing(tmp_path):
    """Subscription tables are new; existing orders become purchases, enrolment rows are
    kept across the constraint rebuild; downgrade refuses while subscription orders exist."""
    import pytest

    app = _app(tmp_path, "batch102.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="b8d0f6c4e215")
        now = "2026-10-28 09:00:00"
        cid = db.session.execute(
            text(
                "INSERT INTO customers (public_id, email, display_name, password_hash, status, "
                "is_test_account, support_notes, created_at, updated_at) VALUES "
                "('c1', 'reader@example.com', 'Reader', 'x', 'active', 0, '', :n, :n) "
                "RETURNING id"
            ),
            {"n": now},
        ).scalar_one()
        db.session.execute(
            text(
                "INSERT INTO orders (number, public_id, customer_id, email, status, currency, "
                "subtotal_minor, discount_minor, tax_minor, total_minor, refunded_minor, provider, "
                "mode, idempotency_key, cart_hash, terms_version, needs_review, review_reason, "
                "notes, is_guest, created_at, updated_at) VALUES ('TPA-1', 'o1', :c, "
                "'reader@example.com', 'paid', 'USD', 1500, 0, 0, 1500, 0, 'paystack', 'test', "
                "'k1', 'h1', 'v1', 0, '', '', 0, :n, :n)"
            ),
            {"c": cid, "n": now},
        )
        db.session.commit()
        counts = (
            "customers",
            "orders",
            "products",
            "membership_plans",
            "course_enrollments",
            "permissions",  # Batch 10.2 adds no permissions or role grants
            "role_permissions",
        )
        before = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        db.session.remove()

        upgrade(directory=MIGRATIONS, revision="c9e1a7d5f326")
        tables = set(inspect(db.engine).get_table_names())
        assert {
            "membership_provider_plans",
            "customer_subscriptions",
            "subscription_periods",
            "subscription_events",
        } <= tables
        indexes = {i["name"] for i in inspect(db.engine).get_indexes("customer_subscriptions")}
        assert "uq_customer_subscriptions_live" in indexes
        after = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        assert after == before
        assert db.session.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
        assert db.session.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        assert db.session.execute(text("SELECT kind FROM orders")).scalar_one() == "purchase"
        # Head-level RBAC sync is verified after the final upgrade at the end of this test.
        db.session.execute(text("UPDATE orders SET kind = 'subscription'"))
        db.session.commit()
        db.session.remove()
        with pytest.raises(SystemExit):  # refuses: subscription billing records would be lost
            downgrade(directory=MIGRATIONS, revision="b8d0f6c4e215")
        db.session.remove()
        db.session.execute(text("UPDATE orders SET kind = 'purchase'"))
        db.session.commit()
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="b8d0f6c4e215")
        assert "customer_subscriptions" not in set(inspect(db.engine).get_table_names())
        assert "kind" not in {c["name"] for c in inspect(db.engine).get_columns("orders")}
        assert db.session.execute(text("SELECT number FROM orders")).scalar_one() == "TPA-1"
        db.session.remove()
        upgrade(directory=MIGRATIONS)
        assert set(sync_rbac().values()) == {0}


def test_batch103_lifecycle_upgrade_is_additive_and_downgrade_protects_state(tmp_path):
    import pytest

    app = _app(tmp_path, "batch103.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="c9e1a7d5f326")
        counts = ("customers", "orders", "customer_subscriptions", "subscription_periods")
        before = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        db.session.remove()
        upgrade(directory=MIGRATIONS, revision="d4a2f7c9e815")
        columns = {c["name"] for c in inspect(db.engine).get_columns("customer_subscriptions")}
        assert {
            "cancel_at_period_end",
            "cancel_requested_at",
            "past_due_since",
            "last_reconciled_at",
        } <= columns
        indexes = {i["name"] for i in inspect(db.engine).get_indexes("subscription_periods")}
        assert "uq_subscription_periods_order" in indexes
        after = {
            t: db.session.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in counts
        }
        assert after == before
        assert db.session.execute(text("PRAGMA foreign_key_check")).fetchall() == []
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="c9e1a7d5f326")
        columns = {c["name"] for c in inspect(db.engine).get_columns("customer_subscriptions")}
        assert "cancel_at_period_end" not in columns
        db.session.remove()
        upgrade(directory=MIGRATIONS)
        assert set(sync_rbac().values()) == {0}
        db.session.rollback()
        db.session.remove()
        # Refuses while lifecycle state exists (here: a scheduled cancellation).
        db.session.execute(text("PRAGMA foreign_keys=OFF"))
        db.session.execute(
            text(
                "INSERT INTO customer_subscriptions (public_id, customer_id, plan_id, price_id, "
                "provider_plan_id, status, provider, mode, interval, currency, amount_minor, "
                "idempotency_key, end_reason, lock_version, cancel_at_period_end, created_at, "
                "updated_at) VALUES ('s1', 1, 1, 1, 1, 'ended', 'paystack', 'test', 'month', "
                "'USD', 999, 'k', '', 1, 1, '2026-10-28', '2026-10-28')"
            )
        )
        db.session.commit()
        db.session.remove()
        with pytest.raises(SystemExit):
            downgrade(directory=MIGRATIONS, revision="c9e1a7d5f326")


def test_batch104_operations_upgrade_adds_grants_and_permissions(tmp_path):
    import pytest

    app = _app(tmp_path, "batch104.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="d4a2f7c9e815")
        before = db.session.execute(text("SELECT COUNT(*) FROM permissions")).scalar_one()
        db.session.remove()
        upgrade(directory=MIGRATIONS, revision="e8c4a2d6b917")
        assert "membership_grants" in set(inspect(db.engine).get_table_names())
        keys = set(
            db.session.execute(
                text("SELECT key FROM permissions WHERE key LIKE 'memberships.%'")
            ).scalars()
        )
        assert {"memberships.manage_subscriptions", "memberships.view_reports"} <= keys
        after = db.session.execute(text("SELECT COUNT(*) FROM permissions")).scalar_one()
        assert after == before + 2
        db.session.remove()
        upgrade(directory=MIGRATIONS)  # later migrations add the remaining catalogue entries
        assert set(sync_rbac().values()) == {0}
        db.session.rollback()
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="d4a2f7c9e815")
        assert "membership_grants" not in set(inspect(db.engine).get_table_names())

        assert db.session.execute(text("SELECT COUNT(*) FROM permissions")).scalar_one() == before
        db.session.remove()
        upgrade(directory=MIGRATIONS)
        assert set(sync_rbac().values()) == {0}
        db.session.rollback()
        db.session.execute(text("PRAGMA foreign_keys=OFF"))
        db.session.execute(
            text(
                "INSERT INTO membership_grants (public_id, customer_id, plan_id, status, "
                "starts_at, expires_at, reason, idempotency_key, revoke_reason, created_at) "
                "VALUES ('g1', 1, 1, 'active', '2026-10-28', '2026-11-28', 'x', 'k', '', "
                "'2026-10-28')"
            )
        )
        db.session.commit()
        db.session.remove()
        with pytest.raises(SystemExit):
            downgrade(directory=MIGRATIONS, revision="d4a2f7c9e815")


def test_batch111_analytics_tables_upgrade_and_downgrade(tmp_path):
    app = _app(tmp_path, "batch111.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="e8c4a2d6b917")
        before = db.session.execute(text("SELECT COUNT(*) FROM permissions")).scalar_one()
        db.session.remove()
        upgrade(directory=MIGRATIONS, revision="f2b6d8e4a173")
        tables = set(inspect(db.engine).get_table_names())
        assert {
            "analytics_page_views",
            "analytics_daily_pages",
            "analytics_daily_sources",
            "analytics_rollup_days",
            "analytics_salts",
        } <= tables
        indexes = {i["name"] for i in inspect(db.engine).get_indexes("analytics_page_views")}
        assert {"ix_analytics_page_views_day", "ix_analytics_page_views_visitor"} <= indexes
        columns = {c["name"] for c in inspect(db.engine).get_columns("analytics_page_views")}
        assert not columns & {"ip_address", "user_agent", "query", "customer_id", "user_id"}
        # No permission changes: reports reuse analytics.view.
        assert db.session.execute(text("SELECT COUNT(*) FROM permissions")).scalar_one() == before
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="e8c4a2d6b917")
        assert "analytics_page_views" not in set(inspect(db.engine).get_table_names())
        db.session.remove()
        upgrade(directory=MIGRATIONS)
        assert set(sync_rbac().values()) == {0}


def test_running_migrations_keeps_application_logging_enabled(tmp_path):
    """Alembic's fileConfig disables already-created loggers by default; after an
    in-process upgrade the app's warnings (CSP reports, errors) must still be logged."""
    app = _app(tmp_path, "logging.db")
    assert app.logger.disabled is False  # created before the migration runs
    with app.app_context():
        upgrade(directory=MIGRATIONS)
    assert app.logger.disabled is False


def test_collection_only_status_upgrade_keeps_subscribers_and_downgrades_safely(tmp_path):
    """The ``collected`` status only widens a check constraint: existing subscribers,
    their events and tags are untouched; downgrading turns collected rows into
    quarantined ones (never mailed) and keeps their consent evidence."""
    app = _app(tmp_path, "collection.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="c4e6a8b0d235")
        now = "2026-11-01 10:00:00"
        db.session.execute(
            text(
                "INSERT INTO subscribers (id, public_id, email, first_name, status, source, "
                "source_detail, consent_at, consent_text, consent_version, consent_ip_hash, "
                "unsubscribe_reason, preferences, interests, import_batch, token_version, "
                "created_at, updated_at) VALUES (1, 'p1', 'reader@example.com', 'Ada', "
                "'subscribed', 'footer', '', :now, 'Yes', '2026-10', '', '', '[\"weekly\"]', "
                "'[]', '', 1, :now, :now)"
            ),
            {"now": now},
        )
        db.session.execute(
            text(
                "INSERT INTO subscriber_events (subscriber_id, event, details, created_at) "
                "VALUES (1, 'confirmed', '{}', :now)"
            ),
            {"now": now},
        )
        db.session.commit()
        db.session.remove()
        upgrade(directory=MIGRATIONS, revision="d7f1a3c5e908")
        db.session.execute(
            text(
                "INSERT INTO subscribers (id, public_id, email, first_name, status, source, "
                "source_detail, consent_at, consent_text, consent_version, consent_ip_hash, "
                "unsubscribe_reason, preferences, interests, import_batch, token_version, "
                "created_at, updated_at) VALUES (2, 'p2', 'new@example.com', '', 'collected', "
                "'article', '', :now, 'Yes', '2026-11-collection', '', '', '[\"weekly\"]', "
                "'[]', '', 1, :now, :now)"
            ),
            {"now": now},
        )
        db.session.commit()
        rows = dict(db.session.execute(text("SELECT email, status FROM subscribers")).all())
        assert rows == {"reader@example.com": "subscribed", "new@example.com": "collected"}
        assert db.session.execute(text("SELECT COUNT(*) FROM subscriber_events")).scalar() == 1
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="c4e6a8b0d235")
        rows = dict(db.session.execute(text("SELECT email, status FROM subscribers")).all())
        assert rows == {"reader@example.com": "subscribed", "new@example.com": "quarantined"}
        version = db.session.execute(
            text("SELECT consent_version FROM subscribers WHERE id = 2")
        ).scalar()
        assert version == "2026-11-collection"
        assert db.session.execute(text("SELECT COUNT(*) FROM subscriber_events")).scalar() == 1


def test_social_publishing_upgrade_adds_tables_and_permissions(tmp_path):
    app = _app(tmp_path, "social.db")
    tables = {"social_accounts", "social_posts", "social_imports"}
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="e1a4c6b8d920")
        before = db.session.execute(text("SELECT COUNT(*) FROM permissions")).scalar_one()
        db.session.remove()
        upgrade(directory=MIGRATIONS, revision="f2b6d8e0a314")
        assert tables <= set(inspect(db.engine).get_table_names())
        rows = dict(
            db.session.execute(
                text("SELECT key, is_sensitive FROM permissions WHERE key LIKE 'social.%'")
            ).all()
        )
        assert set(rows) == {"social.view", "social.publish", "social.connect"}
        assert bool(rows["social.connect"]) and not bool(rows["social.publish"])
        after = db.session.execute(text("SELECT COUNT(*) FROM permissions")).scalar_one()
        assert after == before + 3
        db.session.remove()
        upgrade(directory=MIGRATIONS)
        assert set(sync_rbac().values()) == {0}
        db.session.rollback()
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="e1a4c6b8d920")
        assert not tables & set(inspect(db.engine).get_table_names())
        left = db.session.execute(
            text("SELECT COUNT(*) FROM permissions WHERE key LIKE 'social.%'")
        ).scalar_one()
        assert left == 0


def test_certificate_completion_awards_upgrade_keeps_certificates_as_they_are(tmp_path):
    """c3e9a5f17b42 is additive: existing completions and certificates are kept unchanged
    and never emailed retroactively; one *valid* certificate per enrolment is enforced by
    a partial unique index, so a revoked certificate and its replacement can coexist."""
    import pytest
    from sqlalchemy.exc import IntegrityError

    app = _app(tmp_path, "certificates.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="f2b6d8e0a314")
        now = "2026-11-01 09:00:00"
        for sql in (
            "INSERT INTO customers (id, public_id, email, display_name, password_hash, status, "
            "is_test_account, support_notes, created_at, updated_at) VALUES "
            "(1, 'c1', 'reader@example.com', 'Reader', 'x', 'active', 0, '', :n, :n)",
            "INSERT INTO courses (id, public_id, slug, title, subtitle, summary, description, "
            "outcomes, prerequisites, audience, level, access_type, availability, "
            "enrollment_open, certificate_enabled, is_featured, featured_order, noindex, "
            "status, lock_version, created_at, updated_at) VALUES (1, 'k1', 'kept', 'Kept', "
            "'', '', '[]', '[]', '[]', '[]', 'all_levels', 'free', 'available', 1, 1, 0, 0, 0, "
            "'published', 1, :n, :n)",
            "INSERT INTO course_enrollments (id, customer_id, course_id, source, status, "
            "enrolled_at, progress_percent, completed_at, revoked_reason) VALUES "
            "(1, 1, 1, 'free', 'active', :n, 100, :n, '')",
            "INSERT INTO course_certificates (id, code, enrollment_id, customer_id, course_id, "
            "recipient_name, course_title, issued_at, revoked_reason, correction_note) VALUES "
            "(1, 'TPA-AAAA-BBBB-CCCC', 1, 1, 1, 'Reader', 'Kept', :n, '', '')",
        ):
            db.session.execute(text(sql), {"n": now})
        db.session.commit()
        db.session.remove()

        upgrade(directory=MIGRATIONS, revision="c3e9a5f17b42")
        row = db.session.execute(
            text(
                "SELECT code, recipient_name, course_title, revoked_at, email_status, "
                "email_attempts, signatory_name, replaces_id, completed_at, course_slug "
                "FROM course_certificates WHERE id = 1"
            )
        ).one()
        assert tuple(row) == (
            "TPA-AAAA-BBBB-CCCC",
            "Reader",
            "Kept",
            None,
            None,
            0,
            "",
            None,
            None,
            None,
        )
        snapshot, completed = db.session.execute(
            text("SELECT completion_snapshot, completed_at FROM course_enrollments WHERE id = 1")
        ).one()
        assert snapshot is None and completed is not None
        insert = (
            "INSERT INTO course_certificates (code, enrollment_id, customer_id, course_id, "
            "recipient_name, course_title, issued_at, revoked_at, revoked_reason, "
            "correction_note) VALUES (:code, 1, 1, 1, 'Reader', 'Kept', :n, :revoked, '', '')"
        )
        with pytest.raises(IntegrityError):  # a second valid certificate
            db.session.execute(
                text(insert), {"code": "TPA-DDDD-EEEE-FFFF", "n": now, "revoked": None}
            )
        db.session.rollback()
        db.session.execute(text(insert), {"code": "TPA-GGGG-HHHH-JJJJ", "n": now, "revoked": now})
        db.session.commit()
        db.session.execute(text("DELETE FROM course_certificates WHERE id <> 1"))
        db.session.commit()
        db.session.remove()

        upgrade(directory=MIGRATIONS)
        assert set(sync_rbac().values()) == {0}
        db.session.rollback()
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="f2b6d8e0a314")
        assert db.session.execute(text("SELECT code FROM course_certificates")).scalars().all() == [
            "TPA-AAAA-BBBB-CCCC"
        ]
        columns = {c["name"] for c in inspect(db.engine).get_columns("course_certificates")}
        assert "email_status" not in columns and "replaces_id" not in columns


HEAD = "b3f6d2a8c041"


def test_single_linear_history_and_upgrade_from_mains_previous_head(tmp_path):
    """Phase 0 baseline: one base, one head, no branches; a database at main's previous head
    (c4e6a8b0d235, as on main before the release line was merged) upgrades to the head,
    downgrades back to exactly the same tables, and upgrades again."""
    from alembic.script import ScriptDirectory

    script = ScriptDirectory(MIGRATIONS)
    assert script.get_heads() == [HEAD]
    assert len(script.get_bases()) == 1
    for rev in script.walk_revisions():
        assert not rev.is_merge_point, f"{rev.revision} is a merge point"
        assert len(rev.nextrev) <= 1, f"{rev.revision} branches"
    release_line = [
        "d7f1a3c5e908",
        "e1a4c6b8d920",
        "f2b6d8e0a314",
        "c3e9a5f17b42",
        "a4d7e2c9b630",  # content imports (Publishing Studio)
        "c5e1f7a2b948",  # learning paths and saved templates
        "d8f3a6b1c274",  # quotes & daily inspiration studio
        "a9e4c7b2d518",  # commerce studio: promotions (USD-first)
        "b3f6d2a8c041",  # commerce studio: product editorial sections
    ]
    chain = [
        r.revision
        for r in script.iterate_revisions("heads", "c4e6a8b0d235")
        if r.revision != "c4e6a8b0d235"
    ]
    assert list(reversed(chain)) == release_line

    app = _app(tmp_path, "baseline.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="c4e6a8b0d235")
        old_tables = set(inspect(db.engine).get_table_names())
        upgrade(directory=MIGRATIONS)
        version = db.session.execute(text("SELECT version_num FROM alembic_version")).scalar()
        assert version == HEAD
        assert old_tables <= set(inspect(db.engine).get_table_names())
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="c4e6a8b0d235")
        db.session.remove()
        assert set(inspect(db.engine).get_table_names()) == old_tables
        upgrade(directory=MIGRATIONS)
        version = db.session.execute(text("SELECT version_num FROM alembic_version")).scalar()
        assert version == HEAD


def test_content_imports_migration_is_additive_and_reversible(tmp_path):
    """a4d7e2c9b630 only adds content_imports and product_samples; downgrade removes just those."""
    app = _app(tmp_path, "imports.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="c3e9a5f17b42")
        before = set(inspect(db.engine).get_table_names())
        upgrade(directory=MIGRATIONS, revision="a4d7e2c9b630")
        after = set(inspect(db.engine).get_table_names())
        assert after - before == {"content_imports", "product_samples"}
        columns = {c["name"]: c for c in inspect(db.engine).get_columns("courses")}
        assert "format" in columns and not columns["format"]["nullable"]
        db.session.execute(
            text(
                "INSERT INTO content_imports (kind, status, source_name, source_format, checksum,"
                " size_bytes, preview, records, error, created_by_id, created_at) VALUES "
                "('article', 'committed', 'a.md', 'markdown', 'abc', 10, '{}', '[]', '', NULL, "
                "CURRENT_TIMESTAMP)"
            )
        )
        db.session.commit()
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="c3e9a5f17b42")
        db.session.remove()
        assert set(inspect(db.engine).get_table_names()) == before


def test_learning_paths_migration_is_additive_and_reversible(tmp_path):
    """c5e1f7a2b948 only adds the path and template tables and widens content_imports.kind;
    existing rows (courses, enrolments, import history) survive upgrade and downgrade."""
    app = _app(tmp_path, "paths.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="a4d7e2c9b630")
        before = set(inspect(db.engine).get_table_names())
        db.session.execute(
            text(
                "INSERT INTO content_imports (kind, status, source_name, source_format, checksum,"
                " size_bytes, preview, records, error, created_by_id, created_at) VALUES "
                "('article', 'committed', 'a.md', 'markdown', 'abc', 10, '{}', '[]', '', NULL, "
                "CURRENT_TIMESTAMP)"
            )
        )
        db.session.commit()
        upgrade(directory=MIGRATIONS, revision="c5e1f7a2b948")
        after = set(inspect(db.engine).get_table_names())
        assert after - before == {
            "learning_paths",
            "learning_path_topics",
            "learning_path_items",
            "learning_path_enrollments",
            "content_templates",
        }
        db.session.execute(
            text(
                "INSERT INTO content_imports (kind, status, source_name, source_format, checksum,"
                " size_bytes, preview, records, error, created_by_id, created_at) VALUES "
                "('learning_path', 'previewed', 'p.md', 'markdown', 'def', 10, '{}', '[]', '', "
                "NULL, CURRENT_TIMESTAMP)"
            )
        )
        db.session.commit()
        assert db.session.execute(text("SELECT count(*) FROM content_imports")).scalar() == 2
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="a4d7e2c9b630")
        db.session.remove()
        assert set(inspect(db.engine).get_table_names()) == before
        kinds = db.session.execute(text("SELECT kind FROM content_imports")).scalars().all()
        assert kinds == ["article"]


def test_quotes_studio_migration_is_additive_and_reversible(tmp_path):
    """d8f3a6b1c274 only adds the quote library tables (plus the initial taxonomies) and
    widens content_imports.kind; existing collections and import history survive."""
    app = _app(tmp_path, "quotes.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="c5e1f7a2b948")
        before = set(inspect(db.engine).get_table_names())
        db.session.execute(
            text(
                "INSERT INTO content_imports (kind, status, source_name, source_format, checksum,"
                " size_bytes, preview, records, error, created_by_id, created_at) VALUES "
                "('quotes', 'committed', 'q.csv', 'csv', 'abc', 10, '{}', '[]', '', NULL, "
                "CURRENT_TIMESTAMP)"
            )
        )
        db.session.commit()
        upgrade(directory=MIGRATIONS, revision="d8f3a6b1c274")
        after = set(inspect(db.engine).get_table_names())
        assert after - before == {
            "quotes",
            "quote_terms",
            "quote_term_links",
            "quote_term_topics",
            "quote_tags",
            "quote_revisions",
            "collection_quotes",
            "quote_links",
            "daily_quotes",
            "quote_saves",
            "quote_boards",
            "quote_board_items",
            "quote_image_templates",
            "quote_image_jobs",
            "quote_image_job_items",
            "quote_images",
            "quote_events_daily",
            "quote_social_drafts",
        }
        counts = dict(
            db.session.execute(text("SELECT kind, count(*) FROM quote_terms GROUP BY kind")).all()
        )
        assert counts == {"category": 35, "emotion": 20, "affirmation": 15}
        db.session.execute(
            text(
                "INSERT INTO content_imports (kind, status, source_name, source_format, checksum,"
                " size_bytes, preview, records, error, created_by_id, created_at) VALUES "
                "('quote_library', 'previewed', 'l.csv', 'csv', 'def', 10, '{}', '[]', '', "
                "NULL, CURRENT_TIMESTAMP)"
            )
        )
        db.session.commit()
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="c5e1f7a2b948")
        db.session.remove()
        assert set(inspect(db.engine).get_table_names()) == before
        kinds = db.session.execute(text("SELECT kind FROM content_imports")).scalars().all()
        assert kinds == ["quotes"]


def test_commerce_studio_migration_is_additive_and_keeps_orders(tmp_path):
    """a9e4c7b2d518 only adds the promotion tables and two order columns; existing orders
    (amounts, currencies) are untouched, and it downgrades back to the same tables."""
    app = _app(tmp_path, "commerce_studio.db")
    with app.app_context():
        upgrade(directory=MIGRATIONS, revision="d8f3a6b1c274")
        before = set(inspect(db.engine).get_table_names())
        order_columns = {c["name"] for c in inspect(db.engine).get_columns("orders")}
        db.session.execute(
            text(
                "INSERT INTO customers (public_id, email, display_name, status, "
                "is_test_account, support_notes, created_at, updated_at) VALUES ('c1', "
                "'a@example.com', 'A', 'active', 0, '', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        )
        cid = db.session.execute(text("SELECT id FROM customers")).scalar()
        db.session.execute(
            text(
                "INSERT INTO orders (number, public_id, customer_id, email, status, currency, "
                "subtotal_minor, discount_minor, tax_minor, total_minor, refunded_minor, provider,"
                " mode, idempotency_key, cart_hash, terms_version, needs_review, review_reason, "
                "notes, is_guest, kind, created_at, updated_at) VALUES ('TPA-1', 'o1', :c, "
                "'a@example.com', 'paid', 'KES', 195000, 0, 0, 195000, 0, 'paystack', 'test', 'k1',"
                " '', '', 0, '', '', 0, 'purchase', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {"c": cid},
        )
        db.session.commit()
        upgrade(directory=MIGRATIONS, revision="a9e4c7b2d518")
        assert set(inspect(db.engine).get_table_names()) - before == {
            "promotions",
            "promotion_redemptions",
        }
        row = db.session.execute(
            text("SELECT currency, total_minor, promotion_code, promotion_id FROM orders")
        ).one()
        assert tuple(row) == ("KES", 195000, "", None)
        db.session.remove()
        downgrade(directory=MIGRATIONS, revision="d8f3a6b1c274")
        db.session.remove()
        assert set(inspect(db.engine).get_table_names()) == before
        assert {c["name"] for c in inspect(db.engine).get_columns("orders")} == order_columns
        assert db.session.execute(text("SELECT total_minor FROM orders")).scalar() == 195000
