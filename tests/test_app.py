import re

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

import mini_shop.main as main_module
from mini_shop.database import Base
from mini_shop.models import Admin, Category, Customer, Order, Product


@pytest.fixture()
def database_factory(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}",
        connect_args={"check_same_thread": False},
    )
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)
    with factory() as database:
        category = Category(name="Test")
        database.add(category)
        database.flush()
        database.add(
            Product(
                name="Test Product",
                description="Example",
                price="10.00",
                stock_quantity=10,
                category=category,
            )
        )
        admin = Admin(username="admin")
        admin.set_password("test-password")
        database.add(admin)
        database.commit()
    yield factory
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def client(database_factory, monkeypatch):
    monkeypatch.setattr(main_module, "SessionLocal", database_factory)
    main_module.app.config.update(TESTING=True, SECRET_KEY="test-secret-key")
    yield main_module.app.test_client()


def csrf_from(response):
    html = response.get_data(as_text=True)
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match is not None
    return match.group(1)


def test_catalog_lists_products(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Test Product" in response.get_data(as_text=True)


def test_health_endpoint(client):
    assert client.get("/api/health").get_json() == {"status": "ok"}


def test_add_to_cart(client):
    csrf = csrf_from(client.get("/"))
    response = client.post(
        "/cart/items/1",
        data={"csrf_token": csrf},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Cart (1)" in response.get_data(as_text=True)


def test_admin_page_requires_login(client):
    response = client.get("/admin", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/login"


def test_admin_can_log_in(client):
    csrf = csrf_from(client.get("/admin/login"))
    response = client.post(
        "/admin/login",
        data={
            "csrf_token": csrf,
            "username": "admin",
            "password": "test-password",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Inventory" in response.get_data(as_text=True)


def test_checkout_creates_order(client, database_factory):
    csrf = csrf_from(client.get("/"))
    client.post("/cart/items/1", data={"csrf_token": csrf})
    page = client.get("/checkout")
    csrf = csrf_from(page)
    token = checkout_token_from(page)
    response = client.post(
        "/checkout",
        data={
            "csrf_token": csrf,
            "checkout_token": token,
            "name": "Student Tester",
            "email": "student@example.edu",
            "address": "100 College Avenue",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "Order received" in response.get_data(as_text=True)
    with database_factory() as database:
        order = database.scalar(select(Order))
        assert order is not None
        assert order.items[0].product_name == "Test Product"


def register_test_customer(client):
    csrf = csrf_from(client.get("/register"))
    return client.post("/register", data={"csrf_token": csrf, "full_name": "Test Customer",
                       "email": "customer@example.com", "password": "test-password"})


def test_customer_registration(client, database_factory):
    assert register_test_customer(client).status_code == 303
    with database_factory() as database:
        customer = database.scalar(select(Customer))
        assert customer is not None
        assert customer.password_hash != "test-password"
        assert customer.check_password("test-password")
        assert customer.account_status == "Active"


def test_duplicate_registration(client):
    assert register_test_customer(client).status_code == 303
    assert register_test_customer(client).status_code == 422


def test_customer_login_logout(client):
    register_test_customer(client)
    csrf = csrf_from(client.get("/login"))
    response = client.post("/login", data={"csrf_token": csrf, "email": "customer@example.com",
                           "password": "test-password"}, follow_redirects=True)
    assert response.status_code == 200
    with client.session_transaction() as saved:
        assert saved.get("customer_id") is not None
        assert "admin_id" not in saved
    csrf = csrf_from(response)
    assert client.post("/logout", data={"csrf_token": csrf}).status_code == 303
    with client.session_transaction() as saved:
        assert "customer_id" not in saved


def test_customer_wrong_password(client):
    register_test_customer(client)
    csrf = csrf_from(client.get("/login"))
    assert client.post("/login", data={"csrf_token": csrf, "email": "customer@example.com",
                       "password": "wrong-password"}).status_code == 401
    with client.session_transaction() as saved:
        assert "customer_id" not in saved


def test_disabled_customer_login(client, database_factory):
    register_test_customer(client)
    with database_factory() as database:
        customer = database.scalar(select(Customer))
        customer.account_status = "Disabled"
        database.commit()
    csrf = csrf_from(client.get("/login"))
    assert client.post("/login", data={"csrf_token": csrf, "email": "customer@example.com",
                       "password": "test-password"}).status_code == 401
    with client.session_transaction() as saved:
        assert "customer_id" not in saved


def checkout_token_from(response):
    match = re.search(r'name="checkout_token"\s+value="([^"]+)"', response.get_data(as_text=True))
    assert match is not None
    return match.group(1)