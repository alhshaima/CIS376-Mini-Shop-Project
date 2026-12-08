"""Validate cart operations for guests and registered customers."""
import pytest
from sqlalchemy import select
from mini_shop.models import Cart, Order, Product
from test_app import client, database_factory, csrf_from, register_test_customer
from test_persistent_cart import login_customer


@pytest.fixture(params=[False, True], ids=['guest', 'registered'])
def registered(request, client):
    if request.param:
        register_test_customer(client)
        login_customer(client)
    return request.param


def post_cart(client, path, **values):
    return client.post(path, data={'csrf_token': csrf_from(client.get('/')), **values}, follow_redirects=True)


def stored_quantity(client, database_factory, registered):
    if registered:
        with database_factory() as db:
            cart = db.scalar(select(Cart))
            return cart.items[0].quantity if cart and cart.items else 0
    with client.session_transaction() as saved:
        return saved.get('cart', {}).get('1', 0)


def test_valid_quantity_update(client, database_factory, registered):
    post_cart(client, '/cart/items/1')
    response = post_cart(client, '/cart/items/1/update', quantity='3')
    assert response.status_code == 200 and '30.00' in response.get_data(as_text=True)
    assert stored_quantity(client, database_factory, registered) == 3


@pytest.mark.parametrize('quantity', ['0', '-1', '1.5', 'abc', '11'])
def test_invalid_quantity(client, database_factory, registered, quantity):
    post_cart(client, '/cart/items/1')
    response = post_cart(client, '/cart/items/1/update', quantity=quantity)
    assert response.status_code == 200
    assert stored_quantity(client, database_factory, registered) == 1


def test_add_exceeds_stock(client, database_factory, registered):
    with database_factory() as db:
        db.get(Product, 1).stock_quantity = 1
        db.commit()
    post_cart(client, '/cart/items/1')
    assert 'available' in post_cart(client, '/cart/items/1').get_data(as_text=True)
    assert stored_quantity(client, database_factory, registered) == 1


def test_unavailable_product(client, database_factory, registered):
    post_cart(client, '/cart/items/1')
    csrf = csrf_from(client.get('/'))
    with database_factory() as db:
        db.get(Product, 1).is_active = False
        db.commit()
    for pid in [1, 999]:
        assert client.post(f'/cart/items/{pid}', data={'csrf_token': csrf}, follow_redirects=True).status_code == 200
    assert stored_quantity(client, database_factory, registered) == 1


def test_checkout_insufficient_stock(client, database_factory, registered):
    post_cart(client, '/cart/items/1')
    post_cart(client, '/cart/items/1/update', quantity='3')
    with database_factory() as db:
        db.get(Product, 1).stock_quantity = 1
        db.commit()
    assert post_cart(client, '/checkout', name='Test Customer', email='customer@example.com', address='100 College Avenue').status_code == 200
    assert stored_quantity(client, database_factory, registered) == 3
    with database_factory() as db:
        assert db.scalar(select(Order)) is None


def test_update_missing_cart_item(client, database_factory, registered):
    assert post_cart(client, '/cart/items/1/update', quantity='2').status_code == 200
    assert stored_quantity(client, database_factory, registered) == 0
