"""Task 3 acceptance and authorization tests."""
import time
import pytest
from sqlalchemy import select, func
from mini_shop.models import Customer, Order, Wishlist, WishlistItem, Cart, Product
from test_app import client, database_factory, csrf_from, register_test_customer
from test_persistent_cart import login_customer, logout_customer, add_product, checkout_data
from mini_shop.main import app


def post(client, url, page, **data):
    return client.post(url, data={'csrf_token': csrf_from(client.get(page)), **data})


def admin_login(client):
    assert post(client, '/admin/login', '/admin/login', username='admin', password='test-password').status_code == 303


def customer_login(client):
    assert register_test_customer(client).status_code == 303
    login_customer(client)


def create_customer(client, email='second@example.com', **overrides):
    data = dict(full_name='Second Customer', email=email, phone='3135550123', address='100 College Avenue', password='test-password') | overrides
    return post(client, '/admin/customers/new', '/admin/customers/new', **data)


def test_customer_protected_pages(client):
    for url in ('/profile', '/profile/edit', '/profile/password', '/wishlist', '/orders', '/orders/1'):
        assert client.get(url).location == '/login'
    assert client.post('/wishlist/items/1').location == '/login'


def test_admin_protected_pages(client):
    customer_login(client)
    for url in ('/admin/customers', '/admin/customers/new', '/admin/customers/1/edit', '/admin/orders', '/admin/orders/1'):
        assert client.get(url).location == '/admin/login'
    for url in ('/admin/customers/1/status', '/admin/customers/1/delete', '/admin/orders/1/status'):
        assert client.post(url).location == '/admin/login'


def test_profile_update(client, database_factory):
    customer_login(client)
    assert 'Test Customer' in client.get('/profile').get_data(as_text=True)
    result = post(client, '/profile/edit', '/profile/edit', full_name='Updated Customer', email='updated@example.com', phone='3135550123', address='100 College Avenue')
    assert result.location == '/profile'
    assert 'Updated Customer' in client.get('/profile').get_data(as_text=True)
    with database_factory() as db:
        customer = db.scalar(select(Customer))
        assert customer.email == 'updated@example.com' and customer.phone == '3135550123'
    logout_customer(client)
    login_customer(client, 'updated@example.com')


def test_profile_invalid_preserves(client, database_factory):
    customer_login(client)
    assert post(client, '/profile/edit', '/profile/edit', full_name=' ', email='bad').status_code == 422
    with database_factory() as db:
        assert db.scalar(select(Customer)).full_name == 'Test Customer'


def test_duplicate_email(client, database_factory):
    customer_login(client)
    with database_factory() as db:
        other = Customer(full_name='Other', email='other@example.com'); other.set_password('test-password'); db.add(other); db.commit()
    assert post(client, '/profile/edit', '/profile/edit', full_name='Test Customer', email='other@example.com').status_code == 422
    with database_factory() as db:
        assert db.get(Customer, 1).email == 'customer@example.com'


def test_password_change(client, database_factory):
    customer_login(client)
    assert post(client, '/profile/password', '/profile/password', current_password='wrong', new_password='new-password', confirm_password='new-password').status_code == 422
    assert post(client, '/profile/password', '/profile/password', current_password='test-password', new_password='new-password', confirm_password='different').status_code == 422
    assert post(client, '/profile/password', '/profile/password', current_password='test-password', new_password='new-password', confirm_password='new-password').location == '/profile'
    with database_factory() as db:
        c = db.get(Customer, 1)
        assert c.check_password('new-password') and not c.check_password('test-password')
    logout_customer(client)
    assert post(client, '/login', '/login', email='customer@example.com', password='test-password').status_code == 401
    assert post(client, '/login', '/login', email='customer@example.com', password='new-password').status_code == 303


def test_wishlist_persistence_and_duplicates(client, database_factory):
    customer_login(client)
    assert 'Your wishlist is empty' in client.get('/wishlist').get_data(as_text=True)
    assert 'Add to wishlist' in client.get('/products/1').get_data(as_text=True)
    for _ in range(2):
        assert post(client, '/wishlist/items/1', '/').location == '/wishlist'
    with database_factory() as db:
        assert db.scalar(select(func.count()).select_from(WishlistItem)) == 1
    logout_customer(client); login_customer(client)
    assert 'Test Product' in client.get('/wishlist').get_data(as_text=True)
    assert post(client, '/wishlist/items/1/remove', '/wishlist').location == '/wishlist'
    with database_factory() as db:
        assert db.scalar(select(func.count()).select_from(WishlistItem)) == 0


def test_wishlist_isolation(client, database_factory):
    customer_login(client)
    post(client, '/wishlist/items/1', '/')
    logout_customer(client)
    assert post(client, '/register', '/register', full_name='Other Customer', email='other@example.com', password='test-password').status_code == 303
    login_customer(client, 'other@example.com')
    assert 'Your wishlist is empty' in client.get('/wishlist').get_data(as_text=True)
    post(client, '/wishlist/items/1/remove', '/')
    with database_factory() as db:
        assert db.get(Customer, 1).wishlist.items[0].product_id == 1


def test_wishlist_invalid_products(client, database_factory):
    customer_login(client)
    with database_factory() as db:
        db.get(Product, 1).is_active = False; db.commit()
    for product_id in (1, 999):
        post(client, f'/wishlist/items/{product_id}', '/profile')
    with database_factory() as db:
        assert db.scalar(select(func.count()).select_from(WishlistItem)) == 0


def test_history_and_ownership(client, database_factory):
    customer_login(client)
    assert 'no previous orders' in client.get('/orders').get_data(as_text=True)
    add_product(client)
    assert client.post('/checkout', data=checkout_data(client)).status_code == 303
    assert 'View details' in client.get('/orders').get_data(as_text=True)
    assert 'Test Product' in client.get('/orders/1').get_data(as_text=True)
    logout_customer(client)
    post(client, '/register', '/register', full_name='Other Customer', email='other@example.com', password='test-password')
    login_customer(client, 'other@example.com')
    assert 'no previous orders' in client.get('/orders').get_data(as_text=True)
    assert client.get('/orders/1').status_code == 404
    assert client.get('/orders/1/confirmation').status_code == 404


def test_admin_customer_create_edit_and_delete(client, database_factory):
    admin_login(client)
    assert create_customer(client).location == '/admin/customers'
    assert create_customer(client).status_code == 422
    assert 'second@example.com' in client.get('/admin/customers').get_data(as_text=True)
    assert post(client, '/admin/customers/1/edit', '/admin/customers/1/edit', full_name='Edited', email='edited@example.com', phone='123', address='New address').location == '/admin/customers'
    with database_factory() as db:
        c = db.get(Customer, 1); assert c.full_name == 'Edited' and c.check_password('test-password')
    assert post(client, '/admin/customers/1/delete', '/admin/customers').location == '/admin/customers'
    with database_factory() as db:
        assert db.get(Customer, 1) is None


def test_admin_invalid_customer_create(client, database_factory):
    admin_login(client)
    assert create_customer(client, email='invalid', password='x').status_code == 422
    with database_factory() as db:
        assert db.scalar(select(Customer)) is None


def test_disable_enable_revokes_previous_session(client, database_factory):
    customer_login(client)
    admin = app.test_client()
    admin_login(admin)
    post(admin, '/admin/customers/1/status', '/admin/customers', status='Disabled')
    post(admin, '/admin/customers/1/status', '/admin/customers', status='Active')
    assert client.get('/profile').location == '/login'
    post(admin, '/admin/customers/1/status', '/admin/customers', status='Disabled')
    assert post(client, '/login', '/login', email='customer@example.com', password='test-password').status_code == 401
    post(admin, '/admin/customers/1/status', '/admin/customers', status='Active')
    login_customer(client)
    assert client.get('/profile').status_code == 200


def test_delete_customer_with_orders_blocked(client, database_factory):
    customer_login(client); add_product(client)
    client.post('/checkout', data=checkout_data(client))
    admin_login(client)
    post(client, '/admin/customers/1/delete', '/admin/customers')
    with database_factory() as db:
        assert db.get(Customer, 1) is not None and db.get(Order, 1).customer_id == 1
    assert 'Deletion is not permitted' in client.get('/admin/customers').get_data(as_text=True)


def test_delete_customer_cascades_cart_wishlist(client, database_factory):
    customer_login(client); add_product(client); post(client, '/wishlist/items/1', '/')
    admin_login(client); post(client, '/admin/customers/1/delete', '/admin/customers')
    with database_factory() as db:
        for model in (Customer, Cart, Wishlist, WishlistItem):
            assert db.scalar(select(func.count()).select_from(model)) == 0


def test_admin_order_workflow(client, database_factory):
    customer_login(client); add_product(client); client.post('/checkout', data=checkout_data(client))
    admin_login(client)
    assert 'View details' in client.get('/admin/orders').get_data(as_text=True)
    assert 'Test Product' in client.get('/admin/orders/1').get_data(as_text=True)
    def transition(status, expected):
        assert post(client, '/admin/orders/1/status', '/admin/orders/1', status=status).location == '/admin/orders/1'
        with database_factory() as db:
            assert db.get(Order, 1).status == expected
    transition('Completed', 'Created')
    transition('Confirmed', 'Confirmed')
    transition('Created', 'Confirmed')
    transition('Processing', 'Processing')
    transition('Completed', 'Completed')
    transition('Processing', 'Completed')


def test_guest_order_visible_to_admin(client, database_factory):
    add_product(client); client.post('/checkout', data=checkout_data(client)); admin_login(client)
    assert '(Guest)' in client.get('/admin/orders').get_data(as_text=True)
    assert client.get('/admin/orders/1').status_code == 200


@pytest.mark.parametrize('role', ['customer', 'admin'])
def test_inactivity_expiration(client, role):
    if role == 'customer': customer_login(client); url = '/profile'; login = '/login'
    else: admin_login(client); url = '/admin/orders'; login = '/admin/login'
    with client.session_transaction() as saved:
        saved['last_activity'] = time.time() - 1801
    assert client.get(url).location == login


def test_csrf_required(client):
    customer_login(client)
    assert client.post('/wishlist/items/1').status_code == 400
    assert client.post('/profile/edit', data={'full_name': 'No token'}).status_code == 400
    admin_login(client)
    assert client.post('/admin/customers/1/delete').status_code == 400