"""Built-in starter templates for the Content Templates library (read-only "system" templates).

Each template is a Publishing Studio package (text files only) for the matching importer.
Placeholders use the restricted ``{{ name }}`` set from ``services/content_templates.py``;
anything left unfilled stays visible and blocks publication until replaced. The content is
original scaffolding: no invented quotes, attributions or claims.
"""

from __future__ import annotations

from typing import Any


def _article(title: str, body: str, excerpt: str) -> dict[str, str]:
    return {
        "article.md": f"""---
schema: tpa.article/1
mode: create
content_type: article
title: "{title}"
excerpt: "{excerpt}"
seo:
  title: "{title}"
  meta_description: "{excerpt}"
---

{body.strip()}
"""
    }


PERSONAL_GROWTH = """
{{ introduction }}

## Why this matters

Explain, in two or three sentences, why {{ topic }} matters to {{ audience }}. Use your own
experience or reliable sources; link any research you mention.

## What usually gets in the way

Describe the most common obstacle honestly. Readers trust articles that admit difficulty.

## A practical way forward

1. First small step the reader can take today.
2. A habit to try this week.
3. How to notice progress.

> [!TIP] Try this
> One short exercise the reader can do in five minutes.

## Closing thought

{{ call_to_action }}
"""

LISTICLE = """
{{ introduction }}

## 1. First idea about {{ topic }}

One paragraph: what it is and why it helps.

## 2. Second idea

One paragraph with a concrete example.

## 3. Third idea

One paragraph with a concrete example.

## 4. Fourth idea

One paragraph with a concrete example.

## 5. Fifth idea

One paragraph with a concrete example.

## Which one will you try first?

{{ call_to_action }}
"""

GUIDE = """
{{ introduction }}

## Before you start

What the reader needs (time, materials, mindset) to follow this guide on {{ topic }}.

## Step 1: Name the starting point

Explain the step and what "done" looks like.

## Step 2: Make a small plan

Explain the step and give an example.

## Step 3: Practise

Explain how to practise and how often.

## Step 4: Review

How to look back after a week, and what to adjust.

## Common questions

**What if I miss a day?** Write a kind, practical answer.

{{ call_to_action }}
"""


def _programme(
    fmt: str, title_hint: str, modules: list[tuple[str, list[str]]], *, estimate: int
) -> dict[str, str]:
    files: dict[str, str] = {}
    module_refs = []
    for m, (module_title, lessons) in enumerate(modules, start=1):
        folder = f"modules/{m:02d}-module"
        module_refs.append(f"  - folder: {folder}")
        lesson_refs = []
        for n, lesson in enumerate(lessons, start=1):
            slug = f"m{m}-lesson-{n}"
            lesson_refs.append(f"  - file: lessons/{n:02d}-{slug}.md")
            files[f"{folder}/lessons/{n:02d}-{slug}.md"] = f"""---
slug: {slug}
title: "{lesson}"
summary: "What learners will do in this lesson."
estimated_minutes: 10
---

Introduce the lesson in two or three sentences.

::: key_points
- First key point
- Second key point
:::

::: exercise
id: {slug}-reflection
title: Reflection
prompt: Write a short reflection prompt for this lesson.
required: false
:::

::: checklist
title: Before the next lesson
- Complete the reflection
- Try the practice once
:::
"""
        files[f"{folder}/module.yaml"] = (
            f'title: "{module_title}"\n'
            'description: "What this module covers."\n'
            "objectives:\n"
            '  - "{{ learning_objectives }}"\n'
            "lessons:\n" + "\n".join(lesson_refs) + "\n"
        )
    files["description.md"] = (
        "{{ introduction }}\n\n## Who this is for\n\n{{ audience }}\n\n"
        "## What you will practise\n\nDescribe the practice in this programme.\n"
    )
    files["assessments/final-reflection.yaml"] = """kind: reflection
title: "Final reflection"
description: "Look back at what changed."
required_for_completion: false
questions:
  - kind: short_text
    prompt: "What is one thing you will keep doing?"
    required: false
"""
    files["programme.yaml"] = f"""schema: tpa.programme/1
mode: create
format: {fmt}
title: "{{{{ title }}}}"
subtitle: "{title_hint}"
summary: "A short summary of the {title_hint.lower()}."
description_file: description.md
level: all_levels
estimated_minutes: {estimate}
outcomes:
  - "{{{{ learning_objectives }}}}"
audience:
  - "{{{{ audience }}}}"
access:
  type: free
completion:
  certificate: true
modules:
{chr(10).join(module_refs)}
assessments:
  - file: assessments/final-reflection.yaml
"""
    return files


def _product(product_type: str, label: str, included: str) -> dict[str, str]:
    return {
        "product.yaml": f"""schema: tpa.product/1
mode: create
product_type: {product_type}
title: "{{{{ title }}}}"
subtitle: "A {label.lower()} about {{{{ topic }}}}"
summary: "Describe what the buyer receives and how it helps."
description_file: description.md
edition: "{{{{ edition }}}}"
language: en
highlights:
  - "First highlight"
  - "Second highlight"
included:
  - {{ title: "{included}", format: "PDF" }}
audience:
  - "{{{{ audience }}}}"
faq:
  - question: "Who is this for?"
    answer: "Write a short, honest answer."
""",
        "description.md": "{{ introduction }}\n\n## Inside\n\n"
        "- What is included\n- How to use it\n\n"
        "Prices and the paid file are added in the product editor before publishing.\n",
    }


def _quotes(kind: str, label: str) -> dict[str, str]:
    item = (
        '{ "text": "{{ quote }}", "author": "{{ author }}", '
        '"source": "{{ source }}", "verified": false }'
        if kind == "quotes"
        else '{ "text": "{{ quote }}", "author": "", "source": "", "verified": false }'
    )
    return {
        "collection.json": f"""{{
  "schema": "tpa.quotes/1",
  "kind": "{kind}",
  "collections": [
    {{
      "title": "{{{{ title }}}}",
      "excerpt": "A short description of this {label}.",
      "intro": "{{{{ introduction }}}}",
      "tags": [],
      "items": [
        {item},
        {item}
      ]
    }}
  ]
}}
"""
    }


NEWSLETTER = {
    "edition.md": """---
schema: tpa.newsletter/1
title: "{{ title }}"
subject: "{{ title }}"
preview_text: "One line about this edition."
featured_articles: []
products: []
courses: []
ctas:
  - { label: "Read the latest articles", href: "/articles" }
closing: |
  {{ call_to_action }}
---

{{ introduction }}

## This week's idea

Two or three short paragraphs on {{ topic }}.

## Featured reading

Add article slugs to featured_articles above, or describe the pieces here.

## A practice to try

One small practice for the week.

## Resources

- A resource and why it helps
"""
}

LANDING_PAGE = {
    "page.md": """---
schema: tpa.page/1
mode: create
title: "{{ title }}"
seo:
  title: "{{ title }}"
  meta_description: "One sentence describing this page."
faq:
  - question: "A question visitors ask"
    answer: "A clear answer."
---

## {{ title }}

{{ introduction }}

- First benefit for {{ audience }}
- Second benefit
- Third benefit

> [!TIP] What happens next
> Explain the next step in one or two sentences.

::: button
label: Get started
href: /contact
:::
"""
}

LEARNING_PATH = {
    "path.md": """---
schema: tpa.learning-path/1
title: "{{ title }}"
subtitle: "A guided route through {{ topic }}"
summary: "Describe the path in one or two sentences."
level: all_levels
order_mode: recommended
audience:
  - "{{ audience }}"
objectives:
  - "{{ learning_objectives }}"
introduction: "{{ introduction }}"
completion_guidance: "The path is complete when the required programmes are complete."
stages:
  - key: foundations
    title: "Foundations"
  - key: practice
    title: "Practice"
  - key: next-steps
    title: "Next steps"
programmes: []
---

{{ introduction }}

Add the programmes in the curriculum builder after creating the draft.
"""
}


def system_templates() -> list[dict[str, Any]]:
    days7 = [f"Day {n}: Practice title" for n in range(1, 8)]
    weeks21 = [
        (f"Week {w}", [f"Day {d}: Practice title" for d in range(7 * (w - 1) + 1, 7 * w + 1)])
        for w in (1, 2, 3)
    ]
    six = [(f"Module {n}: Module title", ["Lesson 1 title", "Lesson 2 title"]) for n in range(1, 7)]
    t = [
        (
            "personal-growth-article",
            "Personal growth article",
            "article",
            "Articles",
            "Introduction, why it matters, obstacles, practical steps and a call to action.",
            _article("{{ title }}", PERSONAL_GROWTH, "One or two sentences about {{ topic }}."),
        ),
        (
            "listicle",
            "Listicle (5 ideas)",
            "article",
            "Articles",
            "An introduction, five numbered ideas and a closing question.",
            _article("{{ title }}", LISTICLE, "Five practical ideas about {{ topic }}."),
        ),
        (
            "step-by-step-guide",
            "Step-by-step guide",
            "article",
            "Articles",
            "Preparation, four steps, common questions and a call to action.",
            _article("{{ title }}", GUIDE, "A step-by-step guide to {{ topic }}."),
        ),
        (
            "six-module-course",
            "Standard six-module course",
            "course",
            "Programmes",
            "Six modules of two lessons with key points, reflection exercises and checklists.",
            _programme("course", "Course", six, estimate=180),
        ),
        (
            "masterclass",
            "Masterclass",
            "masterclass",
            "Programmes",
            "Two focused modules and a final reflection.",
            _programme(
                "masterclass",
                "Masterclass",
                [
                    ("Part 1: Core idea", ["The core idea", "Common mistakes"]),
                    ("Part 2: Practice", ["Guided practice", "Making it stick"]),
                ],
                estimate=90,
            ),
        ),
        (
            "seven-day-challenge",
            "Seven-day challenge",
            "challenge",
            "Programmes",
            "Seven daily practices with a reflection each day.",
            _programme(
                "challenge", "Seven-day challenge", [("The seven days", days7)], estimate=70
            ),
        ),
        (
            "twenty-one-day-challenge",
            "Twenty-one-day challenge",
            "challenge",
            "Programmes",
            "Three weekly modules of seven daily practices.",
            _programme("challenge", "Twenty-one-day challenge", weeks21, estimate=210),
        ),
        (
            "learning-path",
            "Learning path",
            "learning_path",
            "Learning paths",
            "Three stages (foundations, practice, next steps); add programmes after creating it.",
            LEARNING_PATH,
        ),
        (
            "ebook",
            "Ebook",
            "product",
            "Products",
            "Ebook product draft (no prices or files).",
            _product("ebook", "Ebook", "Ebook (PDF)"),
        ),
        (
            "workbook",
            "Workbook",
            "product",
            "Products",
            "Workbook product draft (no prices or files).",
            _product("workbook", "Workbook", "Workbook (PDF, A4)"),
        ),
        (
            "journal",
            "Journal",
            "product",
            "Products",
            "Journal product draft (no prices or files).",
            _product("journal", "Journal", "Journal (PDF)"),
        ),
        (
            "weekly-newsletter",
            "Weekly newsletter",
            "newsletter",
            "Newsletters",
            "Introduction, idea of the week, reading, practice, resources and closing. Never sent.",
            NEWSLETTER,
        ),
        (
            "quote-collection",
            "Quote collection",
            "quotes",
            "Quotes",
            "Two quote slots: add quotes you may use, with their real authors.",
            _quotes("quotes", "quote collection"),
        ),
        (
            "affirmation-collection",
            "Affirmation collection",
            "affirmations",
            "Quotes",
            "A collection with two affirmation slots.",
            _quotes("affirmations", "affirmation collection"),
        ),
        (
            "landing-page",
            "Landing page",
            "page",
            "Pages",
            "Heading, introduction, three benefits, next step, button and FAQ.",
            LANDING_PAGE,
        ),
    ]
    return [
        {
            "key": key,
            "name": name,
            "content_type": ctype,
            "folder": folder,
            "description": desc,
            "files": files,
        }
        for key, name, ctype, folder, desc, files in t
    ]
