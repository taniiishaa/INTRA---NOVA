"""Copy every table from one INTRA database to another (e.g. SQLite -> PostgreSQL). Non-destructive to the source.

    alembic upgrade head                       # with DATABASE_URL pointing at the (empty) PostgreSQL target
    python -m scripts.migrate_sqlite_to_postgres --source sqlite:///database/intra.db --target postgresql://user:pw@host/intra

The ORIGINAL helpdesk.db / CSV files are brought in with `scripts.import_datasets --legacy`, not with this tool.
Refuses to write into a target that already contains users.
"""
import argparse

from sqlalchemy import create_engine, func, select, text

from backend.config import normalize_database_url
from database.models import Base, User


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--target", required=True)
    a = ap.parse_args()
    src, dst = create_engine(normalize_database_url(a.source)), create_engine(normalize_database_url(a.target))
    with dst.connect() as c:
        if c.execute(select(func.count(User.id))).scalar():
            raise SystemExit("target already contains users - refusing to merge")
    total = {}
    with src.connect() as s, dst.begin() as d:
        if dst.dialect.name == "postgresql":
            d.execute(text("SET session_replication_role = replica"))      # circular FK (policies <-> versions)
        for table in Base.metadata.sorted_tables:
            rows = [dict(r._mapping) for r in s.execute(select(table))]
            if rows:
                d.execute(table.insert(), rows)
            total[table.name] = len(rows)
        if dst.dialect.name == "postgresql":
            for table in Base.metadata.sorted_tables:
                if "id" in table.c:
                    d.execute(text(f"SELECT setval(pg_get_serial_sequence('{table.name}','id'), "
                                   f"COALESCE((SELECT MAX(id) FROM {table.name}), 1))"))
            d.execute(text("SET session_replication_role = DEFAULT"))
    print("copied:", total)


if __name__ == "__main__":
    main()
