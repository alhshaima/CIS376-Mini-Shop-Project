"""Preserve existing SQLite data and add the Task 3 schema."""
from sqlalchemy import inspect, text
from mini_shop.database import engine, Base
import mini_shop.models
from migrate_task2 import migrate as migrate_task2


def migrate():
    if engine.dialect.name != "sqlite":
        raise RuntimeError("This migration is for SQLite only.")
    migrate_task2()
    with engine.begin() as connection:
        columns = {c['name'] for c in inspect(connection).get_columns('customers')}
        if 'auth_version' not in columns:
            connection.execute(text("ALTER TABLE customers ADD COLUMN auth_version VARCHAR(64) NOT NULL DEFAULT ''"))
        connection.execute(text("UPDATE customers SET auth_version = lower(hex(randomblob(32))) WHERE auth_version = '' OR auth_version IS NULL"))
    Base.metadata.create_all(engine)
    print('Task 3 database migration complete. Existing records preserved.')


if __name__ == '__main__':
    migrate()