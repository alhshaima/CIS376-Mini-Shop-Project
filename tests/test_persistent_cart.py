"""Regression tests for persistent carts."""
from sqlalchemy import select
from mini_shop.models import Cart, Customer, Order
from test_app import client, database_factory, csrf_from, register_test_customer, checkout_token_from


def login_customer(client, email='customer@example.com'):
    response = client.post('/login', data={'csrf_token': csrf_from(client.get('/login')), 'email': email, 'password': 'test-password'})
    assert response.status_code == 303


def logout_customer(client):
    assert client.post('/logout', data={'csrf_token': csrf_from(client.get('/'))}).status_code == 303


def add_product(client, product_id=1):
    assert client.post(f'/cart/items/{product_id}', data={'csrf_token': csrf_from(client.get('/'))}).status_code == 303


def checkout_data(client, **changes):
    page = client.get('/checkout')
    assert page.status_code == 200
    return dict(csrf_token=csrf_from(page), checkout_token=checkout_token_from(page),
                name='Test Customer', email='customer@example.com', address='100 College Avenue') | changes


def test_persistent_cart_after_logout(client, database_factory):
    register_test_customer(client)
    login_customer(client)
    add_product(client)
    add_product(client)
    with database_factory() as db:
        cart = db.scalar(select(Cart))
        assert len(cart.items) == 1 and cart.items[0].quantity == 2
    logout_customer(client)
    login_customer(client)
    html = client.get('/cart').get_data(as_text=True)
    assert 'Test Product' in html and 'Cart (2)' in html


def test_remove_persistent_cart_item(client, database_factory):
    register_test_customer(client)
    login_customer(client)
    add_product(client)
    assert client.post('/cart/items/1/remove', data={'csrf_token': csrf_from(client.get('/cart'))}).status_code == 303
    with database_factory() as db:
        assert not db.scalar(select(Cart)).items
    logout_customer(client)
    login_customer(client)
    assert 'Your cart is empty' in client.get('/cart').get_data(as_text=True)


def test_customer_cart_isolation(client, database_factory):
    register_test_customer(client)
    login_customer(client)
    add_product(client)
    logout_customer(client)
    assert client.post('/register', data={'csrf_token': csrf_from(client.get('/register')), 'full_name': 'Second Customer', 'email': 'second@example.com', 'password': 'test-password'}).status_code == 303
    login_customer(client, 'second@example.com')
    assert 'Your cart is empty' in client.get('/cart').get_data(as_text=True)
    add_product(client)
    add_product(client)
    with database_factory() as db:
        for email, quantity in [('customer@example.com', 1), ('second@example.com', 2)]:
            customer = db.scalar(select(Customer).where(Customer.email == email))
            assert customer.cart.items[0].quantity == quantity


def test_persistent_cart_checkout(client, database_factory):
    register_test_customer(client)
    login_customer(client)
    add_product(client)
    response = client.post('/checkout', data=checkout_data(client, name='', email='invalid', address=''))
    assert response.status_code == 422
    with database_factory() as db:
        assert len(db.scalar(select(Cart)).items) == 1
        assert db.scalar(select(Order)) is None
    response = client.post('/checkout', data=checkout_data(client), follow_redirects=True)
    assert response.status_code == 200
    with database_factory() as db:
        assert not db.scalar(select(Cart)).items
        assert len(db.scalar(select(Order)).items) == 1
