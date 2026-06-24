"""Generate a draw.io ER diagram from the current PostgreSQL schema."""

from __future__ import annotations

import html
import os
import sys
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import psycopg


EXCLUDED_TABLES = {"alembic_version"}


def db_url() -> str:
    url = os.environ["DATABASE_URL"]
    return url.replace("postgresql+psycopg://", "postgresql://")


def fetch_schema(conn):
    columns_sql = """
        SELECT
            c.table_name,
            c.column_name,
            c.data_type,
            c.udt_name,
            c.is_nullable,
            COALESCE(pk.is_pk, false) AS is_pk
        FROM information_schema.columns c
        LEFT JOIN (
            SELECT kcu.table_name, kcu.column_name, true AS is_pk
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name
             AND tc.table_schema = kcu.table_schema
            WHERE tc.table_schema = 'public'
              AND tc.constraint_type = 'PRIMARY KEY'
        ) pk
          ON pk.table_name = c.table_name
         AND pk.column_name = c.column_name
        WHERE c.table_schema = 'public'
          AND c.table_name <> ALL(%s)
        ORDER BY c.table_name, c.ordinal_position
    """
    fks_sql = """
        SELECT
            tc.constraint_name,
            kcu.table_name,
            kcu.column_name,
            ccu.table_name AS foreign_table_name,
            ccu.column_name AS foreign_column_name
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON tc.constraint_name = kcu.constraint_name
         AND tc.table_schema = kcu.table_schema
        JOIN information_schema.constraint_column_usage ccu
          ON ccu.constraint_name = tc.constraint_name
         AND ccu.table_schema = tc.table_schema
        WHERE tc.constraint_type = 'FOREIGN KEY'
          AND tc.table_schema = 'public'
          AND kcu.table_name <> ALL(%s)
          AND ccu.table_name <> ALL(%s)
        ORDER BY kcu.table_name, kcu.column_name
    """
    with conn.cursor() as cur:
        cur.execute(columns_sql, (list(EXCLUDED_TABLES),))
        column_rows = cur.fetchall()
        cur.execute(fks_sql, (list(EXCLUDED_TABLES), list(EXCLUDED_TABLES)))
        fk_rows = cur.fetchall()

    tables = defaultdict(list)
    for table, column, data_type, udt_name, nullable, is_pk in column_rows:
        tables[table].append(
            {
                "name": column,
                "type": udt_name if data_type == "USER-DEFINED" else data_type,
                "nullable": nullable == "YES",
                "pk": bool(is_pk),
                "fk": False,
            }
        )

    fk_columns = {(row[1], row[2]) for row in fk_rows}
    for table, column in fk_columns:
        for item in tables[table]:
            if item["name"] == column:
                item["fk"] = True

    return dict(sorted(tables.items())), fk_rows


def cell(cell_id, value="", style="", parent="1", vertex=False, edge=False, source=None, target=None, geometry=""):
    attrs = [f'id="{cell_id}"', f'parent="{parent}"']
    if value:
        attrs.append(f'value="{html.escape(value, quote=True)}"')
    if style:
        attrs.append(f'style="{style}"')
    if vertex:
        attrs.append('vertex="1"')
    if edge:
        attrs.append('edge="1"')
    if source:
        attrs.append(f'source="{source}"')
    if target:
        attrs.append(f'target="{target}"')
    geo = geometry or '<mxGeometry relative="1" as="geometry" />'
    return f'<mxCell {" ".join(attrs)}>{geo}</mxCell>'


def table_label(table, columns):
    lines = [f"<b>{table}</b>"]
    for col in columns:
        flags = []
        if col["pk"]:
            flags.append("PK")
        if col["fk"]:
            flags.append("FK")
        flag = f" [{' '.join(flags)}]" if flags else ""
        nullable = "" if col["nullable"] else " NOT NULL"
        lines.append(f"{col['name']}: {col['type']}{nullable}{flag}")
    return "<br>".join(lines)


def build_drawio(tables, fks):
    now = datetime.now(UTC).isoformat()
    table_ids = {table: f"table_{index}" for index, table in enumerate(tables, start=1)}
    cells = [
        '<mxCell id="0" />',
        '<mxCell id="1" parent="0" />',
    ]

    width = 310
    gap_x = 80
    gap_y = 70
    columns_per_row = 4
    row_heights = []
    table_sizes = {}
    for table, cols in tables.items():
        height = max(120, 32 + len(cols) * 18)
        table_sizes[table] = height
    table_names = list(tables)
    for row_start in range(0, len(table_names), columns_per_row):
        row = table_names[row_start : row_start + columns_per_row]
        row_heights.append(max(table_sizes[name] for name in row))

    y = 40
    for row_index, row_start in enumerate(range(0, len(table_names), columns_per_row)):
        row = table_names[row_start : row_start + columns_per_row]
        x = 40
        for table in row:
            height = table_sizes[table]
            style = (
                "rounded=1;whiteSpace=wrap;html=1;align=left;verticalAlign=top;"
                "spacing=8;fontSize=11;fillColor=#ffffff;strokeColor=#5b677a;"
                "shadow=0;"
            )
            geometry = f'<mxGeometry x="{x}" y="{y}" width="{width}" height="{height}" as="geometry" />'
            cells.append(cell(table_ids[table], table_label(table, tables[table]), style, vertex=True, geometry=geometry))
            x += width + gap_x
        y += row_heights[row_index] + gap_y

    for index, (constraint, table, column, foreign_table, foreign_column) in enumerate(fks, start=1):
        label = f"{column} -> {foreign_table}.{foreign_column}"
        style = (
            "endArrow=block;html=1;rounded=0;strokeColor=#2f5597;"
            "fontSize=10;edgeStyle=orthogonalEdgeStyle;"
        )
        cells.append(
            cell(
                f"fk_{index}",
                label,
                style,
                edge=True,
                source=table_ids[table],
                target=table_ids[foreign_table],
            )
        )

    graph = f"""<mxGraphModel dx="1800" dy="1200" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1800" pageHeight="2400" math="0" shadow="0">
  <root>
    {''.join(cells)}
  </root>
</mxGraphModel>"""
    return f"""<mxfile host="app.diagrams.net" modified="{now}" agent="Codex" version="24.7.17" type="device">
  <diagram id="production-training-er" name="Production Training Exam ER">
    {graph}
  </diagram>
</mxfile>
"""


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: generate_er_drawio.py OUTPUT.drawio", file=sys.stderr)
        return 2
    output = Path(sys.argv[1])
    output.parent.mkdir(parents=True, exist_ok=True)
    with psycopg.connect(db_url()) as conn:
        tables, fks = fetch_schema(conn)
    output.write_text(build_drawio(tables, fks), encoding="utf-8")
    print(f"Generated {output} with {len(tables)} tables and {len(fks)} foreign keys")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
