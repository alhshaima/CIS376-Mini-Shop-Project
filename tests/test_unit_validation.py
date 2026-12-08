"""Task 5: Focused unit tests for validation and order business logic."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from mini_shop.schemas import (
    CartQuantityForm,
    RegistrationForm,
    CustomerLoginForm,
    CheckoutForm,
    ProductForm,
    ProfileForm,
    PasswordChangeForm,
)
from mini_shop.models import Order


# --------------------------------------------------
# Cart quantity validation
# --------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    (1, 1),
    ("5", 5),
    (2147483647, 2147483647),
])
def test_unit_valid_cart_quantity(value, expected):
    form = CartQuantityForm(quantity=value)
    assert form.quantity == expected


@pytest.mark.parametrize("value", [
    0,
    -1,
    1.5,
    True,
    "abc",
    "1.5",
    2147483648,
])
def test_unit_invalid_cart_quantity(value):
    with pytest.raises(ValidationError):
        CartQuantityForm(quantity=value)


# --------------------------------------------------
# Customer registration and login validation
# --------------------------------------------------

def test_unit_registration_normalizes_input():
    form = RegistrationForm(
        full_name="  Test Customer  ",
        email="  CUSTOMER@EXAMPLE.COM  ",
        password="TestPassword123",
    )

    assert form.full_name == "Test Customer"
    assert form.email == "customer@example.com"


def test_unit_registration_rejects_short_password():
    with pytest.raises(ValidationError):
        RegistrationForm(
            full_name="Test Customer",
            email="customer@example.com",
            password="short",
        )


def test_unit_registration_rejects_invalid_email():
    with pytest.raises(ValidationError):
        RegistrationForm(
            full_name="Test Customer",
            email="invalid-email",
            password="TestPassword123",
        )


def test_unit_login_normalizes_email():
    form = CustomerLoginForm(
        email="  CUSTOMER@EXAMPLE.COM  ",
        password="TestPassword123",
    )

    assert form.email == "customer@example.com"


# --------------------------------------------------
# Checkout validation
# --------------------------------------------------

def test_unit_checkout_trims_input():
    form = CheckoutForm(
        name="  Test Customer  ",
        email="customer@example.com",
        address="  123 Test Street, Detroit  ",
    )

    assert form.name == "Test Customer"
    assert form.address == "123 Test Street, Detroit"


def test_unit_checkout_rejects_short_address():
    with pytest.raises(ValidationError):
        CheckoutForm(
            name="Test Customer",
            email="customer@example.com",
            address="Short",
        )


# --------------------------------------------------
# Product validation
# --------------------------------------------------

def test_unit_product_accepts_valid_price_and_stock():
    form = ProductForm(
        name="Test Product",
        price="19.99",
        stock_quantity=10,
        category_id=1,
    )

    assert form.price == Decimal("19.99")
    assert form.stock_quantity == 10


@pytest.mark.parametrize("changes", [
    {"price": "-1.00"},
    {"price": "19.999"},
    {"stock_quantity": -1},
    {"category_id": 0},
])
def test_unit_product_rejects_invalid_values(changes):
    data = {
        "name": "Test Product",
        "price": "19.99",
        "stock_quantity": 10,
        "category_id": 1,
    }

    data.update(changes)

    with pytest.raises(ValidationError):
        ProductForm(**data)


# --------------------------------------------------
# Customer profile validation
# --------------------------------------------------

def test_unit_profile_normalizes_fields():
    form = ProfileForm(
        full_name="  Test Customer  ",
        email="CUSTOMER@EXAMPLE.COM",
        phone="  313-555-0100  ",
        address="  123 Test Street  ",
    )

    assert form.full_name == "Test Customer"
    assert form.email == "customer@example.com"
    assert form.phone == "313-555-0100"
    assert form.address == "123 Test Street"


@pytest.mark.parametrize("phone", [
    "abc123",
    "++++",
    "123@456",
])
def test_unit_profile_rejects_invalid_phone(phone):
    with pytest.raises(ValidationError):
        ProfileForm(
            full_name="Test Customer",
            email="customer@example.com",
            phone=phone,
        )


# --------------------------------------------------
# Password validation
# --------------------------------------------------

def test_unit_password_change_rejects_short_password():
    with pytest.raises(ValidationError):
        PasswordChangeForm(
            current_password="OldPassword123",
            new_password="short",
            confirm_password="short",
        )


# --------------------------------------------------
# Order status transition logic
# --------------------------------------------------

@pytest.mark.parametrize("current, expected", [
    ("Created", "Confirmed"),
    ("Confirmed", "Processing"),
    ("Processing", "Completed"),
    ("Completed", None),
])
def test_unit_order_next_status(current, expected):
    order = Order(status=current)
    assert order.next_status() == expected


@pytest.mark.parametrize("current, target", [
    ("Created", "Confirmed"),
    ("Confirmed", "Processing"),
    ("Processing", "Completed"),
])
def test_unit_order_valid_transition(current, target):
    order = Order(status=current)
    assert order.can_transition_to(target) is True


@pytest.mark.parametrize("current, target", [
    ("Created", "Completed"),
    ("Created", "Processing"),
    ("Confirmed", "Created"),
    ("Processing", "Confirmed"),
    ("Completed", "Created"),
    ("Completed", "Completed"),
])
def test_unit_order_invalid_transition(current, target):
    order = Order(status=current)
    assert order.can_transition_to(target) is False