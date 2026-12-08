"""Non-destructive upgrade of the local SQLite database to the Task 2 schema."""
import os
from sqlalchemy import inspect, text
from mini_shop.database import Base, engine
import mini_shop.models


def migrate():
    if engine.dialect.name != 'sqlite':
        raise RuntimeError('This migration supports SQLite only. Do not run it on MySQL.')
    os.makedirs('instance', exist_ok=True)
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        columns = {c['name'] for c in inspect(connection).get_columns('products')}
        if 'stock_quantity' not in columns:
            connection.execute(text('ALTER TABLE products ADD COLUMN stock_quantity INTEGER NOT NULL DEFAULT 0 CHECK (stock_quantity >= 0)'))
            connection.execute(text('UPDATE products SET stock_quantity = 100 WHERE is_active = 1'))
            print('Added stock quantity; initialized existing active demo products to 100.')
        columns = {c['name'] for c in inspect(connection).get_columns('orders')}
        if 'customer_id' not in columns:
            connection.execute(text('ALTER TABLE orders ADD COLUMN customer_id INTEGER REFERENCES customers(id)'))
        if 'checkout_token' not in columns:
            connection.execute(text('ALTER TABLE orders ADD COLUMN checkout_token VARCHAR(64)'))
        connection.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS ux_orders_checkout_token ON orders(checkout_token)'))
        connection.execute(text("UPDATE orders SET status = 'Created' WHERE status = 'Placed'"))
    print('Task 2 database migration complete. Existing records preserved.')


if __name__ == '__main__':
    migrate()
