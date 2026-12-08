"""Test guest-cart transfers and recovery from failed transfers."""
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from mini_shop.models import Cart, Product
import mini_shop.cart_storage as cart_storage
from test_app import client, database_factory, csrf_from, register_test_customer
from test_persistent_cart import add_product, login_customer, logout_customer


def saved_quantities(database_factory):
    with database_factory() as db:
        cart = db.scalar(select(Cart))
        return {item.product_id: item.quantity for item in cart.items} if cart else {}


def create_product(database_factory, name):
    with database_factory() as db:
        p = Product(name=name, description='Test product', price='15.00', stock_quantity=10, category_id=1)
        db.add(p)
        db.flush()
        pid = p.id
        db.commit()
        return pid


def test_guest_cart_transfer(client, database_factory):
    register_test_customer(client)
    add_product(client)
    add_product(client)
    login_customer(client)
    assert saved_quantities(database_factory) == {1: 2}
    with client.session_transaction() as saved:
        assert not saved.get('cart')
    logout_customer(client)
    login_customer(client)
    assert saved_quantities(database_factory) == {1: 2}


def test_merge_matching_products(client, database_factory):
    register_test_customer(client)
    second = create_product(database_factory, 'Second Product')
    third = create_product(database_factory, 'Third Product')
    login_customer(client)
    add_product(client)
    add_product(client)
    add_product(client, second)
    logout_customer(client)
    add_product(client)
    add_product(client, third)
    login_customer(client)
    assert saved_quantities(database_factory) == {1: 3, second: 1, third: 1}


def test_merge_invalid_products(client, database_factory):
    register_test_customer(client)
    second = create_product(database_factory, 'Unavailable Product')
    third = create_product(database_factory, 'Available Product')
    login_customer(client)
    add_product(client)
    add_product(client)
    logout_customer(client)
    add_product(client)
    add_product(client)
    add_product(client, second)
    add_product(client, third)
    with database_factory() as db:
        db.get(Product, 1).stock_quantity = 3
        db.get(Product, second).is_active = False
        db.commit()
    login_customer(client)
    assert saved_quantities(database_factory) == {1: 2, third: 1}
    html = client.get('/').get_data(as_text=True)
    assert 'available' in html and 'unavailable' in html
    with client.session_transaction() as saved:
        assert not saved.get('cart')


def test_empty_guest_cart(client, database_factory):
    register_test_customer(client)
    login_customer(client)
    add_product(client)
    logout_customer(client)
    login_customer(client)
    assert saved_quantities(database_factory) == {1: 1}


def test_failed_login_preserves_guest_cart(client, database_factory):
    register_test_customer(client)
    add_product(client)
    response = client.post('/login', data={'csrf_token': csrf_from(client.get('/login')), 'email': 'customer@example.com', 'password': 'incorrect-password'})
    assert response.status_code == 401
    with client.session_transaction() as saved:
        assert saved.get('cart', {}).get('1') == 1 and 'customer_id' not in saved
    assert saved_quantities(database_factory) == {}


def test_merge_database_failure(client, database_factory, monkeypatch):
    register_test_customer(client)
    add_product(client)
    original = cart_storage.merge_guest_cart
    def failed_merge(db, customer_id, guest_cart):
        original(db, customer_id, guest_cart)
        db.flush()
        raise SQLAlchemyError('Simulated failure')
    monkeypatch.setattr(cart_storage, 'merge_guest_cart', failed_merge)
    response = client.post('/login', data={'csrf_token': csrf_from(client.get('/login')), 'email': 'customer@example.com', 'password': 'test-password'})
    assert response.status_code == 503
    with client.session_transaction() as saved:
        assert saved.get('cart', {}).get('1') == 1 and 'customer_id' not in saved
    assert saved_quantities(database_factory) == {}
