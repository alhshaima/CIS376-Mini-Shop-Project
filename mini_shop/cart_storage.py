"""Guest session carts and persistent customer carts."""
from flask import g, session
from sqlalchemy import select
from .models import Cart, CartItem, Product, utc_now


def get_persistent_cart(database, create=False, customer_id=None):
    if customer_id is None:
        customer = g.get('current_customer')
        if customer is None:
            return None
        customer_id = customer.id
    cart = database.scalar(select(Cart).where(Cart.customer_id == customer_id))
    if cart is None and create:
        cart = Cart(customer_id=customer_id)
        database.add(cart)
    return cart


def get_cart_quantities(database):
    if g.get('current_customer') is None:
        return dict(session.get('cart', {}))
    cart = get_persistent_cart(database)
    return {str(item.product_id): item.quantity for item in cart.items} if cart else {}


def validate_quantity(database, product_id, quantity):
    if type(quantity) is not int or quantity <= 0:
        raise ValueError('Quantity must be a positive whole number.')
    product = database.get(Product, product_id)
    if product is None:
        raise ValueError('This product does not exist.')
    if not product.is_active:
        raise ValueError('This product is unavailable.')
    if quantity > product.stock_quantity:
        raise ValueError(f'Only {product.stock_quantity} units of {product.name} are available.')
    return product


def set_cart_item(cart, product_id, quantity):
    item = next((item for item in cart.items if item.product_id == product_id), None)
    if item is None:
        cart.items.append(CartItem(product_id=product_id, quantity=quantity))
    else:
        item.quantity = quantity
    cart.updated_at = utc_now()


def save_cart_quantity(database, product_id, quantity):
    if g.get('current_customer') is None:
        cart = dict(session.get('cart', {}))
        cart[str(product_id)] = quantity
        session['cart'] = cart
    else:
        set_cart_item(get_persistent_cart(database, create=True), product_id, quantity)
        database.commit()
    session.pop('checkout_token', None)


def add_cart_item(database, product_id):
    quantity = get_cart_quantities(database).get(str(product_id), 0) + 1
    validate_quantity(database, product_id, quantity)
    save_cart_quantity(database, product_id, quantity)


def update_cart_item(database, product_id, quantity):
    if str(product_id) not in get_cart_quantities(database):
        raise ValueError('This product is not in your cart.')
    validate_quantity(database, product_id, quantity)
    save_cart_quantity(database, product_id, quantity)


def remove_cart_item(database, product_id):
    if g.get('current_customer') is None:
        cart = dict(session.get('cart', {}))
        cart.pop(str(product_id), None)
        session['cart'] = cart
    else:
        cart = get_persistent_cart(database)
        if cart is not None:
            item = next((i for i in cart.items if i.product_id == product_id), None)
            if item is not None:
                cart.items.remove(item)
                cart.updated_at = utc_now()
                database.commit()
    session.pop('checkout_token', None)


def clear_persistent_cart(database):
    cart = get_persistent_cart(database)
    if cart is not None:
        cart.items.clear()
        cart.updated_at = utc_now()


def merge_guest_cart(database, customer_id, guest_cart):
    if not guest_cart:
        return []
    warnings = []
    cart = get_persistent_cart(database, customer_id=customer_id)
    for key, quantity in guest_cart.items():
        try:
            product_id = int(key)
            if not 0 < product_id <= 2147483647 or type(quantity) is not int or quantity <= 0:
                raise ValueError('An invalid guest-cart item was skipped.')
            saved = next((i.quantity for i in cart.items if i.product_id == product_id), 0) if cart else 0
            validate_quantity(database, product_id, saved + quantity)
        except (ValueError, TypeError) as error:
            warnings.append(str(error))
            continue
        if cart is None:
            cart = get_persistent_cart(database, create=True, customer_id=customer_id)
        set_cart_item(cart, product_id, saved + quantity)
    return warnings
