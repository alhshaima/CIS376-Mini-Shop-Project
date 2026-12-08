"""Flask routes for the server-rendered customer and admin pages."""

import os
import secrets
import time
from datetime import timedelta
from decimal import Decimal

from flask import (
    Flask,
    abort,
    flash,
    g,
    get_flashed_messages,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from pydantic import ValidationError
from sqlalchemy import select, or_, update
from sqlalchemy.exc import SQLAlchemyError

from .database import SessionLocal
from .models import Admin, Category, Customer, Order, OrderItem, Product, CartItem, WishlistItem
from .schemas import CheckoutForm, ProductForm, RegistrationForm, CustomerLoginForm, CartQuantityForm
from .cart_storage import (get_cart_quantities, add_cart_item, update_cart_item,
                           remove_cart_item, clear_persistent_cart)


app = Flask(
    __name__,
    template_folder="../templates",
    static_folder="../static",
)
app.config.update(
    SECRET_KEY=os.getenv("SECRET_KEY", "dev-only-change-me"),
    PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "0") == "1",
    SESSION_COOKIE_HTTPONLY=True,
)


def get_db():
    """Open one database session for the current web request."""
    if "database" not in g:
        g.database = SessionLocal()
    return g.database


@app.teardown_appcontext
def close_db(error=None):
    database = g.pop("database", None)
    if database is not None:
        database.close()


@app.before_request
def prepare_session():
    session.permanent = True
    g.current_customer = None
    now = time.time()
    authenticated = "customer_id" in session or "admin_id" in session
    if authenticated:
        last = session.get("last_activity")
        if not isinstance(last, (int, float)) or now - last >= 1800 or last > now:
            session.clear()
            session.permanent = True
            flash("Your session has expired. Please log in again.", "warning")
        else:
            session["last_activity"] = now

    if "customer_id" in session:
        customer = get_db().get(Customer, session["customer_id"])
        if (customer is not None and customer.account_status == "Active"
                and session.get("auth_version") == customer.auth_version):
            g.current_customer = customer
        else:
            session.clear()
            session.permanent = True
            flash("Your customer session has ended. Please log in again.", "danger")

    if "admin_id" in session and get_db().get(Admin, session["admin_id"]) is None:
        session.clear()
        session.permanent = True
        flash("Your administrator session has ended.", "danger")

    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)


@app.context_processor
def shared_page_values():
    messages = [
        {"category": category, "text": text}
        for category, text in get_flashed_messages(with_categories=True)
    ]
    return {
        "csrf_token": session.get("csrf_token", ""),
        "messages": messages,
        "cart_count": sum(get_cart_quantities(get_db()).values()),
        "current_admin": session.get("admin_username"),
        "current_customer": g.get("current_customer"),
    }


def check_csrf():
    saved_token = session.get("csrf_token", "")
    submitted_token = request.form.get("csrf_token", "")
    if not saved_token or not secrets.compare_digest(saved_token.encode(), submitted_token.encode()):
        abort(400, description="Invalid form security token")


def require_admin():
    if "admin_id" not in session:
        flash("Please log in as an administrator.", "danger")
        return redirect(url_for("admin_login_page"), code=303)
    return None


def find_or_404(model, item_id):
    item = get_db().get(model, item_id)
    if item is None:
        abort(404)
    return item


def cart_rows():
    quantities = get_cart_quantities(get_db())
    ids = [int(key) for key in quantities]
    products = get_db().scalars(select(Product).where(Product.id.in_(ids))).all() if ids else []
    return [{"product": p, "quantity": quantities[str(p.id)],
             "line_total": p.price * quantities[str(p.id)]}
            for p in products if type(quantities[str(p.id)]) is int and quantities[str(p.id)] > 0]


def cart_total(rows):
    return sum((r["line_total"] for r in rows), Decimal("0.00"))


def checkout_cart_is_valid(rows):
    return bool(rows) and len(rows) == len(get_cart_quantities(get_db())) and all(
        r["product"].is_active and 0 < r["quantity"] <= r["product"].stock_quantity for r in rows)


@app.route("/api/health")
def health_check():
    return {"status": "ok"}


@app.route("/")
def catalog():
    database = get_db()
    q = request.args.get("q", "").strip()[:150]
    category = request.args.get("category", "")
    sort = request.args.get("sort", "name_asc")
    options = {"name_asc": Product.name.asc(), "name_desc": Product.name.desc(),
               "price_asc": Product.price.asc(), "price_desc": Product.price.desc()}
    if sort not in options:
        sort = "name_asc"
    categories = database.scalars(select(Category).order_by(Category.name)).all()
    query = select(Product).where(Product.is_active.is_(True))
    if q:
        query = query.where(or_(Product.name.icontains(q, autoescape=True),
                                Product.description.icontains(q, autoescape=True)))
    if category:
        if category.isascii() and category.isdecimal() and len(category) <= 10:
            query = query.where(Product.category_id == int(category))
        else:
            category = ""
    products = database.scalars(query.order_by(options[sort], Product.id)).all()
    return render_template("catalog.html", products=products, categories=categories,
                           q=q, selected_category=category, sort=sort)


@app.route("/products/<int:product_id>")
def product_detail(product_id):
    product = find_or_404(Product, product_id)
    if not product.is_active:
        abort(404)
    return render_template("product_detail.html", product=product)


@app.route("/cart/items/<int:product_id>", methods=["POST"])
def add_to_cart(product_id):
    check_csrf()
    database = get_db()
    try:
        add_cart_item(database, product_id)
    except ValueError as error:
        database.rollback()
        flash(str(error), "danger")
        return redirect(url_for("view_cart"), code=303)
    except SQLAlchemyError:
        database.rollback()
        flash("The product could not be added.", "danger")
        return redirect(url_for("view_cart"), code=303)
    flash("Product added to your cart.", "success")
    return redirect(url_for("catalog"), code=303)


@app.route("/cart")
def view_cart():
    rows = cart_rows()
    ids = {str(r["product"].id) for r in rows}
    missing = [k for k in get_cart_quantities(get_db()) if k not in ids]
    return render_template("cart.html", rows=rows, total=cart_total(rows), missing_items=missing)


@app.route("/cart/items/<int:product_id>/update", methods=["POST"])
def update_cart_quantity(product_id):
    check_csrf()
    database = get_db()
    try:
        form = CartQuantityForm(quantity=request.form.get("quantity", ""))
        update_cart_item(database, product_id, form.quantity)
    except ValidationError:
        database.rollback()
        flash("Quantity must be a positive whole number.", "danger")
    except ValueError as error:
        database.rollback()
        flash(str(error), "danger")
    except SQLAlchemyError:
        database.rollback()
        flash("The quantity could not be updated.", "danger")
    else:
        flash("Cart quantity updated.", "success")
    return redirect(url_for("view_cart"), code=303)


@app.route("/cart/items/<int:product_id>/remove", methods=["POST"])
def remove_from_cart(product_id):
    check_csrf()
    database = get_db()
    try:
        remove_cart_item(database, product_id)
    except SQLAlchemyError:
        database.rollback()
        flash("The item could not be removed.", "danger")
    else:
        flash("Item removed from the cart.", "success")
    return redirect(url_for("view_cart"), code=303)


def checkout_view(rows, form, errors=None, status=200):
    if not session.get("checkout_token"):
        session["checkout_token"] = secrets.token_urlsafe(32)
    return render_template("checkout.html", rows=rows, total=cart_total(rows),
                           form=form, errors=errors or {}, checkout_token=session["checkout_token"]), status


@app.route("/checkout")
def checkout_page():
    rows = cart_rows()
    if not checkout_cart_is_valid(rows):
        flash("Your cart is empty or contains invalid or unavailable products.", "danger")
        return redirect(url_for("view_cart"), code=303)
    customer = g.current_customer
    values = {"name": customer.full_name, "email": customer.email, "address": customer.address or ""} if customer else {}
    return checkout_view(rows, values)


def can_view_order(order):
    if session.get("admin_id"):
        return True
    if order.customer_id is not None:
        return g.current_customer is not None and g.current_customer.id == order.customer_id
    return order.id in session.get("guest_receipts", [])


def complete_checkout(order_id, guest):
    if guest:
        session["cart"] = {}
        session["guest_receipts"] = list(dict.fromkeys(session.get("guest_receipts", []) + [order_id]))[-20:]
    session.pop("checkout_token", None)
    return redirect(url_for("order_confirmation", order_id=order_id), code=303)


@app.route("/checkout", methods=["POST"])
def submit_checkout():
    check_csrf()
    database = get_db()
    customer_id = g.current_customer.id if g.current_customer else None
    token = request.form.get("checkout_token", "")
    expected = session.get("checkout_token", "")
    # A unique database token also protects concurrent repeated submissions.
    if token and len(token) <= 64:
        existing = database.scalar(select(Order).where(Order.checkout_token == token))
        if existing is not None:
            if can_view_order(existing):
                return redirect(url_for("order_confirmation", order_id=existing.id), code=303)
            if expected and secrets.compare_digest(token.encode(), expected.encode()) and existing.customer_id == customer_id:
                return complete_checkout(existing.id, customer_id is None)
    rows = cart_rows()
    if not checkout_cart_is_valid(rows):
        flash("Your cart is empty or contains invalid or unavailable products.", "danger")
        return redirect(url_for("view_cart"), code=303)
    values = {key: request.form.get(key, "") for key in ("name", "email", "address")}
    if not expected or not secrets.compare_digest(token.encode(), expected.encode()):
        flash("Checkout has expired or changed. Please review your cart and try again.", "warning")
        return redirect(url_for("checkout_page"), code=303)
    try:
        form = CheckoutForm(**values)
    except ValidationError as error:
        errors = {item["loc"][0]: item["msg"] for item in error.errors()}
        return checkout_view(rows, values, errors, 422)
    try:
        # Serialize SQLite checkout writers, then re-read current stock and cart.
        database.rollback()
        if database.get_bind().dialect.name == "sqlite":
            database.connection().exec_driver_sql("BEGIN IMMEDIATE")
        existing = database.scalar(select(Order).where(Order.checkout_token == token))
        if existing is not None:
            if existing.customer_id != customer_id:
                raise ValueError("Invalid checkout token.")
            order_id = existing.id
            database.rollback()
            return complete_checkout(order_id, customer_id is None)
        if customer_id is not None:
            current = database.get(Customer, customer_id)
            if current is None or current.account_status != "Active" or current.auth_version != session.get("auth_version"):
                raise ValueError("Your account session is no longer valid. Please log in again.")
        rows = cart_rows()
        if not checkout_cart_is_valid(rows):
            raise ValueError("The cart changed or stock is no longer available.")
        total = cart_total(rows)
        if total > Decimal("99999999.99"):
            raise ValueError("Order total is too large.")
        order = Order(customer_id=customer_id, checkout_token=token,
                      customer_name=form.name, email=str(form.email), address=form.address,
                      total=total, status="Created")
        for row in rows:
            product = row["product"]
            order.items.append(OrderItem(product_id=product.id, product_name=product.name,
                                         quantity=row["quantity"], price_at_purchase=product.price))
            result = database.execute(update(Product).where(Product.id == product.id,
                Product.is_active.is_(True), Product.stock_quantity >= row["quantity"])
                .values(stock_quantity=Product.stock_quantity - row["quantity"]))
            if result.rowcount != 1:
                raise ValueError("Stock changed during checkout. Please review your cart.")
        database.add(order)
        database.flush()
        order_id = order.id
        if customer_id is not None:
            clear_persistent_cart(database)
        database.commit()
    except (SQLAlchemyError, ValueError) as error:
        database.rollback()
        try:
            existing = database.scalar(select(Order).where(Order.checkout_token == token))
        except SQLAlchemyError:
            database.rollback()
            existing = None
        if existing is not None and existing.customer_id == customer_id:
            return complete_checkout(existing.id, customer_id is None)
        flash(str(error) if isinstance(error, ValueError) else
              "Your order could not be completed. Your cart has been preserved.", "danger")
        return redirect(url_for("view_cart"), code=303)
    return complete_checkout(order_id, customer_id is None)


@app.route("/orders/<int:order_id>/confirmation")
def order_confirmation(order_id):
    order = find_or_404(Order, order_id)
    if not can_view_order(order):
        abort(404)
    return render_template("confirmation.html", order=order)


# Customer authentication (FR-ACC-01 through FR-ACC-05, FR-ACC-08).
@app.route("/register", methods=["GET", "POST"])
def customer_register():
    if g.current_customer is not None:
        return redirect(url_for("catalog"), code=303)
    if request.method == "GET":
        return render_template("register.html", form={}, errors=[])

    check_csrf()
    values = {
        "full_name": request.form.get("full_name", ""),
        "email": request.form.get("email", ""),
        "password": request.form.get("password", ""),
    }
    public_values = {key: values[key] for key in ("full_name", "email")}
    try:
        form = RegistrationForm(**values)
    except ValidationError as error:
        return render_template("register.html", form=public_values,
                               errors=[item["msg"] for item in error.errors()]), 422

    database = get_db()
    existing = database.scalar(select(Customer).where(Customer.email == str(form.email)))
    if existing is not None:
        return render_template("register.html", form=public_values,
                               errors=["That email address is already registered."]), 422

    customer = Customer(full_name=form.full_name, email=str(form.email), account_status="Active")
    customer.set_password(form.password)
    try:
        database.add(customer)
        database.commit()
    except SQLAlchemyError:
        database.rollback()
        return render_template("register.html", form=public_values,
                               errors=["Account could not be saved. Please try again."]), 422
    flash("Registration successful. Please log in.", "success")
    return redirect(url_for("customer_login"), code=303)


@app.route("/login", methods=["GET", "POST"])
def customer_login():
    if g.current_customer is not None:
        return redirect(url_for("catalog"), code=303)
    if request.method == "GET":
        return render_template("login.html", form={}, errors=[])

    check_csrf()
    values = {"email": request.form.get("email", ""),
              "password": request.form.get("password", "")}
    public_values = {"email": values["email"]}
    try:
        form = CustomerLoginForm(**values)
    except ValidationError:
        return render_template("login.html", form=public_values,
                               errors=["Enter a valid email address and password."]), 422

    customer = get_db().scalar(select(Customer).where(Customer.email == str(form.email)))
    if customer is None or not customer.check_password(form.password) or customer.account_status != "Active":
        return render_template("login.html", form=public_values,
                               errors=["Invalid email or password." ]), 401

    from .cart_storage import merge_guest_cart
    database = get_db()
    customer_id = customer.id
    guest_cart = dict(session.get("cart", {}))
    warnings = []
    if guest_cart:
        try:
            warnings = merge_guest_cart(database, customer_id, guest_cart)
            database.commit()
        except SQLAlchemyError:
            database.rollback()
            return render_template("login.html", form=public_values, errors=[
                "Your cart could not be transferred. Your guest cart has been preserved. Please try again."]), 503
    session.clear()
    session.permanent = True
    session["csrf_token"] = secrets.token_urlsafe(32)
    session["customer_id"] = customer_id
    session["auth_version"] = customer.auth_version
    session["last_activity"] = time.time()
    flash("You are now logged in.", "success")
    if guest_cart and not warnings:
        flash("Your guest cart has been transferred successfully.", "success")
    for warning in warnings:
        flash(warning, "warning")
    return redirect(url_for("catalog"), code=303)


@app.route("/logout", methods=["POST"])
def customer_logout():
    check_csrf()
    session.pop("customer_id", None)
    session.pop("auth_version", None)
    session.pop("last_activity", None)
    session.pop("checkout_token", None)
    session["csrf_token"] = secrets.token_urlsafe(32)
    flash("You have been logged out.", "success")
    return redirect(url_for("catalog"), code=303)


@app.route("/admin/login")
def admin_login_page():
    return render_template("admin/login.html")


@app.route("/admin/login", methods=["POST"])
def admin_login():
    check_csrf()
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    admin = get_db().scalar(select(Admin).where(Admin.username == username))
    if admin and admin.check_password(password):
        session.clear()
        session["admin_id"] = admin.id
        session["last_activity"] = time.time()
        session["admin_username"] = admin.username
        flash("Welcome to the admin area.", "success")
        return redirect(url_for("admin_dashboard"), code=303)
    flash("Invalid username or password.", "danger")
    return redirect(url_for("admin_login_page"), code=303)


@app.route("/admin/logout", methods=["POST"])
def admin_logout():
    check_csrf()
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("catalog"), code=303)


@app.route("/admin")
def admin_dashboard():
    login_redirect = require_admin()
    if login_redirect:
        return login_redirect
    products = get_db().scalars(select(Product).order_by(Product.name)).all()
    categories = get_db().scalars(select(Category).order_by(Category.name)).all()
    return render_template(
        "admin/dashboard.html",
        products=products,
        categories=categories,
    )


def product_form_page(product=None, values=None, errors=None):
    categories = get_db().scalars(select(Category).order_by(Category.name)).all()
    return (
        render_template(
            "admin/product_form.html",
            product=product,
            categories=categories,
            form=values or {},
            errors=errors or [],
        ),
        422 if errors else 200,
    )


def validate_product(values):
    try:
        return ProductForm(**values), []
    except ValidationError as error:
        return None, [item["msg"] for item in error.errors()]


def product_form_values():
    return {
        "name": request.form.get("name", ""),
        "description": request.form.get("description", ""),
        "price": request.form.get("price", ""),
        "stock_quantity": request.form.get("stock_quantity", ""),
        "image_url": request.form.get("image_url", ""),
        "category_id": request.form.get("category_id", ""),
        "is_active": request.form.get("is_active") == "on",
    }


def category_is_valid(category_id):
    return category_id.isascii() and category_id.isdecimal() and len(category_id) <= 10 and get_db().get(Category, int(category_id)) is not None


@app.route("/admin/products/new")
def admin_product_new_page():
    return require_admin() or product_form_page()


@app.route("/admin/products/new", methods=["POST"])
def admin_product_new():
    login_redirect = require_admin()
    if login_redirect:
        return login_redirect
    check_csrf()
    values = product_form_values()
    form, errors = validate_product(values)
    if not category_is_valid(values["category_id"]):
        errors.append("Choose an existing category.")
    if errors:
        return product_form_page(values=values, errors=errors)
    get_db().add(Product(**form.model_dump()))
    get_db().commit()
    flash("Product created.", "success")
    return redirect(url_for("admin_dashboard"), code=303)


@app.route("/admin/products/<int:product_id>/edit")
def admin_product_edit_page(product_id):
    return require_admin() or product_form_page(product=find_or_404(Product, product_id))


@app.route("/admin/products/<int:product_id>/edit", methods=["POST"])
def admin_product_edit(product_id):
    login_redirect = require_admin()
    if login_redirect:
        return login_redirect
    check_csrf()
    product = find_or_404(Product, product_id)
    values = product_form_values()
    form, errors = validate_product(values)
    if not category_is_valid(values["category_id"]):
        errors.append("Choose an existing category.")
    if errors:
        return product_form_page(product=product, values=values, errors=errors)
    for field, value in form.model_dump().items():
        setattr(product, field, value)
    get_db().commit()
    flash("Product updated.", "success")
    return redirect(url_for("admin_dashboard"), code=303)


@app.route("/admin/products/<int:product_id>/delete", methods=["POST"])
def admin_product_delete(product_id):
    login_redirect = require_admin()
    if login_redirect:
        return login_redirect
    check_csrf()
    product = find_or_404(Product, product_id)
    if get_db().scalar(select(CartItem.id).where(CartItem.product_id == product_id).limit(1)) is not None:
        flash("This product is in a customer cart. Deactivate it instead of deleting it.", "warning")
        return redirect(url_for("admin_dashboard"), code=303)
    if get_db().scalar(select(WishlistItem.id).where(WishlistItem.product_id == product_id).limit(1)) is not None:
        flash("This product is saved in a wishlist. Deactivate it instead of deleting it.", "warning")
        return redirect(url_for("admin_dashboard"), code=303)
    get_db().delete(product)
    get_db().commit()
    flash("Product deleted.", "success")
    return redirect(url_for("admin_dashboard"), code=303)


@app.route("/admin/categories", methods=["POST"])
def admin_category_new():
    login_redirect = require_admin()
    if login_redirect:
        return login_redirect
    check_csrf()
    clean_name = request.form.get("name", "").strip()
    existing = get_db().scalar(select(Category).where(Category.name == clean_name))
    if not clean_name:
        flash("Category name is required.", "danger")
    elif existing:
        flash("That category already exists.", "danger")
    else:
        get_db().add(Category(name=clean_name))
        get_db().commit()
        flash("Category created.", "success")
    return redirect(url_for("admin_dashboard"), code=303)


@app.route("/admin/categories/<int:category_id>/rename", methods=["POST"])
def admin_category_rename(category_id):
    login_redirect = require_admin()
    if login_redirect:
        return login_redirect
    check_csrf()
    category = find_or_404(Category, category_id)
    clean_name = request.form.get("name", "").strip()
    duplicate = get_db().scalar(
        select(Category).where(Category.name == clean_name, Category.id != category.id)
    )
    if not clean_name or duplicate:
        flash("Enter a unique category name.", "danger")
    else:
        category.name = clean_name
        get_db().commit()
        flash("Category renamed.", "success")
    return redirect(url_for("admin_dashboard"), code=303)


@app.route("/admin/categories/<int:category_id>/delete", methods=["POST"])
def admin_category_delete(category_id):
    login_redirect = require_admin()
    if login_redirect:
        return login_redirect
    check_csrf()
    category = find_or_404(Category, category_id)
    if category.products:
        flash("Move or delete this category's products first.", "danger")
    else:
        get_db().delete(category)
        get_db().commit()
        flash("Category deleted.", "success")
    return redirect(url_for("admin_dashboard"), code=303)


@app.errorhandler(404)
def not_found(error):
    return render_template("404.html"), 404


# Register Task 3 routes after the inherited routes and helpers are defined.
from .account_routes import account_bp
app.register_blueprint(account_bp)