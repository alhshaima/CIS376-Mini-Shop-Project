"""Add stock quantities to the existing SQLite database."""

from sqlalchemy import inspect, text

from mini_shop.database import engine


def migrate_stock():

    if engine.dialect.name != "sqlite":
        raise RuntimeError(
            "This migration is intended for SQLite."
        )

    with engine.begin() as connection:

        columns = inspect(connection).get_columns(
            "products"
        )

        column_names = [
            column["name"]
            for column in columns
        ]

        if "stock_quantity" not in column_names:

            connection.execute(
                text(
                    """
                    ALTER TABLE products
                    ADD COLUMN stock_quantity INTEGER
                    NOT NULL DEFAULT 0
                    CHECK (stock_quantity >= 0)
                    """
                )
            )

            # Initial stock for the local demonstration catalog.
            connection.execute(
                text(
                    """
                    UPDATE products
                    SET stock_quantity = 100
                    WHERE is_active = 1
                    """
                )
            )

            print("Stock quantity column added.")

            print("Demo stock initialized successfully.")

        else:

            print("Stock quantity column already exists.")


if __name__ == "__main__":
    migrate_stock()
