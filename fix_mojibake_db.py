from __future__ import annotations

from collections import defaultdict

import psycopg
from psycopg import sql

from app.core.config import get_settings
from app.core.text import repair_mojibake

SUSPICIOUS_SQL = " OR ".join(
    [
        "CAST({column} AS TEXT) LIKE '%%Ã%%'",
        "CAST({column} AS TEXT) LIKE '%%Â%%'",
        "CAST({column} AS TEXT) LIKE '%%â%%'",
        "CAST({column} AS TEXT) LIKE '%%ðŸ%%'",
    ]
)


def main() -> None:
    settings = get_settings()
    summary: dict[str, int] = defaultdict(int)

    with psycopg.connect(settings.sqlalchemy_database_uri.replace("postgresql+psycopg://", "postgresql://")) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT c.table_name, c.column_name
                FROM information_schema.columns c
                JOIN information_schema.tables t
                  ON t.table_schema = c.table_schema
                 AND t.table_name = c.table_name
                WHERE c.table_schema = %s
                  AND t.table_type = 'BASE TABLE'
                  AND c.data_type IN ('text', 'character varying', 'character')
                ORDER BY table_name, ordinal_position
                """,
                (settings.db_schema,),
            )
            columns = cur.fetchall()

            for table_name, column_name in columns:
                table_ident = sql.Identifier(settings.db_schema, table_name)
                column_ident = sql.Identifier(column_name)
                where_sql = sql.SQL(SUSPICIOUS_SQL.format(column="{}")).format(column_ident, column_ident, column_ident, column_ident)
                select_query = sql.SQL("SELECT ctid, {column} FROM {table} WHERE ").format(
                    column=column_ident,
                    table=table_ident,
                ) + where_sql
                cur.execute(select_query)
                rows = cur.fetchall()

                for ctid, current_value in rows:
                    fixed_value = repair_mojibake(current_value)
                    if fixed_value is None or fixed_value == current_value:
                        continue

                    update_query = sql.SQL("UPDATE {table} SET {column} = %s WHERE ctid = %s").format(
                        table=table_ident,
                        column=column_ident,
                    )
                    cur.execute(update_query, (fixed_value, ctid))
                    summary[f"{table_name}.{column_name}"] += 1

        conn.commit()

    total = sum(summary.values())
    print(f"TOTAL_UPDATES={total}")
    for key in sorted(summary):
        print(f"{key}={summary[key]}")


if __name__ == "__main__":
    main()
