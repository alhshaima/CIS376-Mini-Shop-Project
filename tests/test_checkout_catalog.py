"""Task 2 final checkout, transaction and catalog acceptance tests."""
from decimal import Decimal
import pytest
from sqlalchemy import select, func, event
from mini_shop.models import Cart, Category, Customer, Order, OrderItem, Product
from test_app import client, database_factory, csrf_from, register_test_customer
from test_persistent_cart import add_product, login_customer, checkout_data
from test_cart_validation import registered, stored_quantity


@pytest.mark.parametrize('changes', [{'name': '   '}, {'email': 'not-an-email'}, {'address': 'short'}])
def test_checkout_invalid_input(client, database_factory, registered, changes):
    add_product(client)
    response = client.post('/checkout', data=checkout_data(client, **changes))
    assert response.status_code == 422
    assert 'is-invalid' in response.get_data(as_text=True)
    assert stored_quantity(client, database_factory, registered) == 1
    with database_factory() as db:
        assert db.scalar(select(func.count()).select_from(Order)) == 0
        assert db.get(Product, 1).stock_quantity == 10


def test_checkout_order_stock_confirmation(client, database_factory, registered):
    add_product(client)
    add_product(client)
    response = client.post('/checkout', data=checkout_data(client), follow_redirects=True)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'Order received' in html and 'Test Product' in html and '20.00' in html and 'Created' in html
    with database_factory() as db:
        order = db.scalar(select(Order))
        assert order.status == 'Created' and order.total == Decimal('20.00')
        assert len(order.items) == 1 and order.items[0].quantity == 2
        assert db.get(Product, 1).stock_quantity == 8
        assert (order.customer_id is not None) == registered
        if registered:
            assert order.customer_id == db.scalar(select(Customer)).id
    assert stored_quantity(client, database_factory, registered) == 0


def test_duplicate_checkout(client, database_factory, registered):
    add_product(client)
    payload = checkout_data(client)
    first = client.post('/checkout', data=payload)
    second = client.post('/checkout', data=payload)
    assert first.status_code == second.status_code == 303
    assert first.location == second.location
    with database_factory() as db:
        assert db.scalar(select(func.count()).select_from(Order)) == 1
        assert db.get(Product, 1).stock_quantity == 9


def test_checkout_bad_token(client, database_factory, registered):
    add_product(client)
    response = client.post('/checkout', data=checkout_data(client, checkout_token='invalid'))
    assert response.status_code == 303
    assert stored_quantity(client, database_factory, registered) == 1
    with database_factory() as db:
        assert db.scalar(select(Order)) is None


def test_checkout_rollback(client, database_factory, registered):
    add_product(client)
    payload = checkout_data(client)
    engine = database_factory.kw['bind']
    def fail_item(mapper, connection, target):
        from sqlalchemy.exc import SQLAlchemyError
        raise SQLAlchemyError('Simulated order-item insert failure')
    event.listen(OrderItem, 'before_insert', fail_item)
    try:
        response = client.post('/checkout', data=payload)
    finally:
        event.remove(OrderItem, 'before_insert', fail_item)
    assert response.status_code == 303 and response.location == '/cart'
    with database_factory() as db:
        assert db.scalar(select(Order)) is None
        assert db.scalar(select(OrderItem)) is None
        assert db.get(Product, 1).stock_quantity == 10
    assert stored_quantity(client, database_factory, registered) == 1
    assert client.post('/checkout', data=payload).status_code == 303
    with database_factory() as db:
        assert db.scalar(select(Order)) is not None


def test_confirmation_not_public(client, database_factory, registered):
    add_product(client)
    response = client.post('/checkout', data=checkout_data(client))
    with client.session_transaction() as session:
        session.clear()
    assert client.get(response.location).status_code == 404


@pytest.fixture
def catalog_data(database_factory):
    with database_factory() as db:
        cat = Category(name='Other')
        db.add(cat)
        db.flush()
        db.add_all([
            Product(name='Alpha Lamp', description='Desk light', price='30.00', stock_quantity=10, category_id=1),
            Product(name='Beta Lamp', description='Desk light', price='15.00', stock_quantity=10, category_id=1),
            Product(name='Other Lamp', description='Desk light', price='5.00', stock_quantity=10, category=cat),
            Product(name='Hidden Lamp', description='Desk light', price='1.00', stock_quantity=10, is_active=False, category_id=1),
        ])
        db.commit()


def test_catalog_keyword(client, catalog_data):
    html = client.get('/?q=LAMP').get_data(as_text=True)
    assert 'Alpha Lamp' in html and 'Other Lamp' in html
    assert 'Test Product' not in html and 'Hidden Lamp' not in html
    assert 'No products found' in client.get('/?q=notfound').get_data(as_text=True)


def test_catalog_category(client, catalog_data):
    html = client.get('/?category=1').get_data(as_text=True)
    assert 'Test Product' in html and 'Alpha Lamp' in html
    assert 'Other Lamp' not in html and 'Hidden Lamp' not in html


@pytest.mark.parametrize('sort,first,second', [('name_asc','Alpha Lamp','Beta Lamp'), ('name_desc','Beta Lamp','Alpha Lamp'), ('price_asc','Beta Lamp','Alpha Lamp'), ('price_desc','Alpha Lamp','Beta Lamp')])
def test_catalog_combined(client, catalog_data, sort, first, second):
    html = client.get(f'/?q=lamp&category=1&sort={sort}').get_data(as_text=True)
    assert first in html and second in html and html.index(first) < html.index(second)
    assert 'Test Product' not in html and 'Other Lamp' not in html and 'Hidden Lamp' not in html


def test_catalog_literal_search(client, catalog_data):
    assert 'No products found' in client.get('/?q=%25').get_data(as_text=True)
