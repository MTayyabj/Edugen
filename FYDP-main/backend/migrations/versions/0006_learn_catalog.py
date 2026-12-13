"""Replace the starter taxonomy with the Learn page mathematics catalog."""

from uuid import UUID, uuid5, NAMESPACE_URL

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert


revision = "0006_learn_catalog"
down_revision = "0005_gen_lesson_catalog"
branch_labels = None
depends_on = None


TOPICS = [
    ("Numbers", [
        r"The integers", r"Rules for addition", r"Rules for multiplication",
        r"Even and odd integers; divisibility", r"Rational numbers", r"Multiplicative inverses",
    ]),
    ("Linear Equations", [r"Equations in two unknowns", r"Equations in three unknowns"]),
    ("Real Numbers", [
        r"Addition and multiplication", r"Real numbers: positivity", r"Powers and roots", r"Inequalities",
    ]),
    ("Quadratic Equations", []),
    ("On Logic and Mathematical Expressions", [r"Logic", r"Sets and elements", r"Notation"]),
    ("Distance and Angles", [r"Distance", r"Angles", r"The Pythagoras theorem"]),
    ("Isometries", [
        r"Some standard mappings of the plane", r"Isometries", r"Composition of isometries",
        r"Inverse of isometries", r"Characterization of isometries", r"Congruences",
    ]),
    ("Area and Applications", [r"Area of a disc of radius $r$", r"Circumference of a circle of radius $r$"]),
    ("Coordinates and Geometry", [
        r"Coordinate systems", r"Distance between points", r"Equation of a circle", r"Rational points on a circle",
    ]),
    ("Operations on Points", [r"Dilations and reflections", r"Addition, subtraction, and the parallelogram law"]),
    ("Segments, Rays, and Lines", [r"Segments", r"Rays", r"Lines", r"Ordinary equation for a line"]),
    ("Chapter 11: Trigonometry", [
        r"Radian measure", r"Sine and cosine", r"The graphs", r"The tangent", r"Addition formulas", r"Rotations",
    ]),
    ("Chapter 12: Some Analytic Geometry", [
        r"The straight line again", r"The parabola", r"The ellipse", r"The hyperbola", r"Rotation of hyperbolas",
    ]),
    ("Chapter 13: Functions", [
        r"Definition of a function", r"Polynomial functions", r"Graphs of functions", r"Exponential function", r"Logarithms",
    ]),
    ("Chapter 14: Mappings", [r"Definition", r"Formalism of mappings", r"Permutations"]),
    ("Chapter 15: Complex Numbers", [r"The complex plane", r"Polar form"]),
    ("Chapter 16: Induction and Summations", [r"Induction", r"Summations", r"Geometric series"]),
    ("Chapter 17: Determinants", [
        r"Matrices", r"Determinants of order 2", r"Properties of $2 \times 2$ determinants",
        r"Determinants of order 3", r"Properties of $3 \times 3$ determinants", "Cramer’s Rule",
    ]),
]


def _slug(value: str) -> str:
    import re

    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _id(kind: str, slug: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"edugen:learn-catalog:{kind}:{slug}")


def upgrade():
    bind = op.get_bind()
    topics = sa.table(
        "math_topics",
        sa.column("id", sa.Uuid()), sa.column("slug", sa.String()), sa.column("title", sa.String()),
        sa.column("description", sa.Text()), sa.column("icon", sa.String()),
        sa.column("color", sa.String()), sa.column("order", sa.Integer()),
    )
    units = sa.table(
        "math_units",
        sa.column("id", sa.Uuid()), sa.column("topic_id", sa.Uuid()), sa.column("slug", sa.String()),
        sa.column("title", sa.String()), sa.column("description", sa.Text()), sa.column("order", sa.Integer()),
    )

    # These five IDs are the fixed starter rows from migration 0001. Removing them
    # (and their starter lesson via the existing cascade) leaves the requested catalog.
    bind.execute(
        sa.delete(topics).where(
            topics.c.id.in_([UUID(f"00000000-0000-4000-8000-{number:012d}") for number in range(1, 6)])
        )
    )

    for topic_order, (title, unit_titles) in enumerate(TOPICS, start=1):
        topic_slug = _slug(title)
        topic_id = _id("topic", topic_slug)
        topic_insert = insert(topics).values(
            id=topic_id, slug=topic_slug, title=title, description="", icon="Calculator",
            color="#16A34A", order=topic_order,
        )
        bind.execute(topic_insert.on_conflict_do_update(
            index_elements=[topics.c.slug],
            set_={"title": topic_insert.excluded.title, "description": topic_insert.excluded.description,
                  "icon": topic_insert.excluded.icon, "color": topic_insert.excluded.color,
                  "order": topic_insert.excluded.order},
        ))

        for unit_order, unit_title in enumerate(unit_titles, start=1):
            unit_slug = _slug(unit_title)
            unit_insert = insert(units).values(
                id=_id("unit", f"{topic_slug}:{unit_slug}"), topic_id=topic_id,
                slug=unit_slug, title=unit_title, description="", order=unit_order,
            )
            bind.execute(unit_insert.on_conflict_do_update(
                index_elements=[units.c.topic_id, units.c.slug],
                set_={"title": unit_insert.excluded.title, "description": unit_insert.excluded.description,
                      "order": unit_insert.excluded.order},
            ))


def downgrade():
    bind = op.get_bind()
    topic_ids = [_id("topic", _slug(title)) for title, _ in TOPICS]
    bind.execute(sa.text("DELETE FROM math_topics WHERE id = ANY(:ids)"), {"ids": topic_ids})
    # Restore only the empty taxonomy rows removed from the original starter migration.
    starter = [
        ("algebra", "Algebra", "Expressions, equations, and patterns.", "Calculator", "#16A34A"),
        ("geometry", "Geometry", "Shapes, measurement, and spatial reasoning.", "Shapes", "#0EA5E9"),
        ("trigonometry", "Trigonometry", "Angles and relationships in triangles.", "Triangle", "#8B5CF6"),
        ("calculus", "Calculus", "Change, limits, and accumulation.", "TrendingUp", "#F97316"),
        ("probability", "Probability", "Chance, data, and uncertainty.", "ChartNoAxesCombined", "#EC4899"),
    ]
    table = sa.table(
        "math_topics", sa.column("id", sa.Uuid()), sa.column("slug", sa.String()),
        sa.column("title", sa.String()), sa.column("description", sa.Text()),
        sa.column("icon", sa.String()), sa.column("color", sa.String()), sa.column("order", sa.Integer()),
    )
    bind.execute(insert(table).values([
        {"id": UUID(f"00000000-0000-4000-8000-{i:012d}"), "slug": slug, "title": title,
         "description": description, "icon": icon, "color": color, "order": i}
        for i, (slug, title, description, icon, color) in enumerate(starter, start=1)
    ]))
