"""Task 3: account, wishlist, order history and administrator management."""
from functools import wraps
from secrets import token_hex, token_urlsafe

from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from .models import Customer, Order, Product, Wishlist, WishlistItem, utc_now
from .schemas import ProfileForm, AdminCustomerCreateForm, PasswordChangeForm
from .main import get_db, check_csrf, require_admin, find_or_404

account_bp = Blueprint("account", __name__)


def customer_required(view):
    @wraps(view)
    def guarded(*args, **kwargs):
        if g.current_customer is None:
            flash("Please log in as a customer.", "warning")
            return redirect(url_for("customer_login"), code=303)
        return view(*args, **kwargs)
    return guarded


def admin_required(view):
    @wraps(view)
    def guarded(*args, **kwargs):
        denied = require_admin()
        if denied is not None:
            return denied
        return view(*args, **kwargs)
    return guarded


def profile_values(customer=None):
    fields = ("full_name", "email", "phone", "address")
    if request.method == "POST":
        return {field: request.form.get(field, "") for field in fields}
    return {field: (getattr(customer, field) or "") if customer else "" for field in fields}


def validation_errors(error):
    return [f"{item['loc'][0].replace('_', ' ').capitalize()}: {item['msg']}" for item in error.errors()]


def save_profile(customer=None, create=False):
    """Validate all fields before changing a customer; never persist raw passwords."""
    db = get_db()
    values = profile_values(customer)
    try:
        if create:
            form = AdminCustomerCreateForm(**values, password=request.form.get("password", ""))
        else:
            form = ProfileForm(**values)
    except ValidationError as error:
        return validation_errors(error)
    existing = db.scalar(select(Customer).where(Customer.email == str(form.email)))
    if existing is not None and (customer is None or existing.id != customer.id):
        return ["Email: that address is already registered."]
    if create:
        customer = Customer(account_status="Active")
        customer.set_password(form.password)
        db.add(customer)
    for field in ("full_name", "email", "phone", "address"):
        setattr(customer, field, getattr(form, field) or None)
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        return ["The account could not be saved. Previous information was preserved."]
    return []


@account_bp.route("/profile")
@customer_required
def profile():
    return render_template("profile.html", customer=g.current_customer)


@account_bp.route("/profile/edit", methods=["GET", "POST"])
@customer_required
def profile_edit():
    customer = g.current_customer
    errors = []
    values = profile_values(customer)
    if request.method == "POST":
        check_csrf()
        errors = save_profile(customer)
        if not errors:
            flash("Your profile was updated.", "success")
            return redirect(url_for("account.profile"), code=303)
    return render_template("customer_form.html", heading="Edit profile", values=values,
                           errors=errors, create=False, back=url_for("account.profile")), 422 if errors else 200


@account_bp.route("/profile/password", methods=["GET", "POST"])
@customer_required
def change_password():
    errors = []
    if request.method == "POST":
        check_csrf()
        try:
            form = PasswordChangeForm(**{field: request.form.get(field, "") for field in
                                         ("current_password", "new_password", "confirm_password")})
            customer = g.current_customer
            if not customer.check_password(form.current_password):
                errors.append("Current password is incorrect.")
            elif form.new_password != form.confirm_password:
                errors.append("New passwords do not match.")
            else:
                customer.set_password(form.new_password)
                customer.auth_version = token_hex(32)
                get_db().commit()
                session["auth_version"] = customer.auth_version
                session["csrf_token"] = token_urlsafe(32)
                session.pop("checkout_token", None)
                flash("Password updated. Other customer sessions have ended.", "success")
                return redirect(url_for("account.profile"), code=303)
        except ValidationError as error:
            errors = validation_errors(error)
        except SQLAlchemyError:
            get_db().rollback()
            errors = ["Password could not be saved."]
    return render_template("password.html", errors=errors), 422 if errors else 200


@account_bp.route("/orders")
@customer_required
def orders():
    orders = get_db().scalars(select(Order).where(Order.customer_id == g.current_customer.id)
                             .order_by(Order.created_at.desc(), Order.id.desc())).all()
    return render_template("order_list.html", orders=orders, admin=False)


@account_bp.route("/orders/<int:order_id>")
@customer_required
def order_detail(order_id):
    order = get_db().scalar(select(Order).where(Order.id == order_id, Order.customer_id == g.current_customer.id))
    if order is None:
        abort(404)
    return render_template("order_detail.html", order=order, admin=False)


def get_wishlist():
    return get_db().scalar(select(Wishlist).where(Wishlist.customer_id == g.current_customer.id))


@account_bp.route("/wishlist")
@customer_required
def wishlist():
    saved = get_wishlist()
    return render_template("wishlist.html", items=saved.items if saved else [])


@account_bp.route("/wishlist/items/<int:product_id>", methods=["POST"])
@customer_required
def wishlist_add(product_id):
    check_csrf()
    db = get_db()
    product = db.get(Product, product_id)
    if product is None or not product.is_active:
        flash("This product is unavailable.", "danger")
        return redirect(url_for("account.wishlist"), code=303)
    try:
        saved = get_wishlist()
        if saved is None:
            saved = Wishlist(customer_id=g.current_customer.id)
            db.add(saved)
        if any(item.product_id == product_id for item in saved.items):
            flash("This product is already in your wishlist.", "warning")
        else:
            saved.items.append(WishlistItem(product_id=product_id))
            saved.updated_at = utc_now()
            db.commit()
            flash("Product added to your wishlist.", "success")
    except SQLAlchemyError:
        db.rollback()
        flash("Wishlist could not be updated. Please try again.", "danger")
    return redirect(url_for("account.wishlist"), code=303)


@account_bp.route("/wishlist/items/<int:product_id>/remove", methods=["POST"])
@customer_required
def wishlist_remove(product_id):
    check_csrf()
    db = get_db()
    saved = get_wishlist()
    item = next((item for item in saved.items if item.product_id == product_id), None) if saved else None
    if item is None:
        flash("That product is not in your wishlist.", "warning")
    else:
        try:
            saved.items.remove(item)
            saved.updated_at = utc_now()
            db.commit()
            flash("Product removed from your wishlist.", "success")
        except SQLAlchemyError:
            db.rollback()
            flash("Wishlist could not be updated.", "danger")
    return redirect(url_for("account.wishlist"), code=303)


@account_bp.route("/admin/customers")
@admin_required
def admin_customers():
    customers = get_db().scalars(select(Customer).order_by(Customer.full_name, Customer.id)).all()
    return render_template("admin/customers.html", customers=customers)


@account_bp.route("/admin/customers/new", methods=["GET", "POST"])
@admin_required
def admin_customer_new():
    errors = []
    values = profile_values()
    if request.method == "POST":
        check_csrf()
        errors = save_profile(create=True)
        if not errors:
            flash("Customer account created.", "success")
            return redirect(url_for("account.admin_customers"), code=303)
    return render_template("customer_form.html", heading="Create customer account", values=values,
                           errors=errors, create=True, back=url_for("account.admin_customers")), 422 if errors else 200


@account_bp.route("/admin/customers/<int:customer_id>/edit", methods=["GET", "POST"])
@admin_required
def admin_customer_edit(customer_id):
    customer = find_or_404(Customer, customer_id)
    values = profile_values(customer)
    errors = []
    if request.method == "POST":
        check_csrf()
        errors = save_profile(customer)
        if not errors:
            flash("Customer information updated.", "success")
            return redirect(url_for("account.admin_customers"), code=303)
    return render_template("customer_form.html", heading="Edit customer account", values=values,
                           errors=errors, create=False, back=url_for("account.admin_customers")), 422 if errors else 200


@account_bp.route("/admin/customers/<int:customer_id>/status", methods=["POST"])
@admin_required
def admin_customer_status(customer_id):
    check_csrf()
    customer = find_or_404(Customer, customer_id)
    status = request.form.get("status", "")
    if status not in ("Active", "Disabled") or customer.account_status not in ("Active", "Disabled"):
        flash("Invalid account status.", "danger")
    elif status != customer.account_status:
        try:
            customer.account_status = status
            customer.auth_version = token_hex(32)
            get_db().commit()
            flash(f"Customer account is now {status.lower()}.", "success")
        except SQLAlchemyError:
            get_db().rollback()
            flash("Account status could not be saved.", "danger")
    return redirect(url_for("account.admin_customers"), code=303)


@account_bp.route("/admin/customers/<int:customer_id>/delete", methods=["POST"])
@admin_required
def admin_customer_delete(customer_id):
    check_csrf()
    db = get_db()
    customer = find_or_404(Customer, customer_id)
    try:
        # Serialize SQLite deletion against checkout; preserve historical orders.
        if db.get_bind().dialect.name == "sqlite":
            db.rollback()
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            customer = find_or_404(Customer, customer_id)
        if db.scalar(select(Order.id).where(Order.customer_id == customer_id).limit(1)) is not None:
            db.rollback()
            flash("Deletion is not permitted because this account has orders. Disable the account instead.", "warning")
        else:
            db.delete(customer)
            db.commit()
            flash("Customer account deleted.", "success")
    except SQLAlchemyError:
        db.rollback()
        flash("Customer account could not be deleted.", "danger")
    return redirect(url_for("account.admin_customers"), code=303)


@account_bp.route("/admin/orders")
@admin_required
def admin_orders():
    orders = get_db().scalars(select(Order).order_by(Order.created_at.desc(), Order.id.desc())).all()
    return render_template("order_list.html", orders=orders, admin=True)


@account_bp.route("/admin/orders/<int:order_id>")
@admin_required
def admin_order_detail(order_id):
    return render_template("order_detail.html", order=find_or_404(Order, order_id), admin=True)


@account_bp.route("/admin/orders/<int:order_id>/status", methods=["POST"])
@admin_required
def admin_order_status(order_id):
    check_csrf()
    db = get_db()
    order = find_or_404(Order, order_id)
    target = request.form.get("status", "")
    if not order.can_transition_to(target):
        flash("That order-status transition is not permitted.", "danger")
    else:
        try:
            result = db.execute(update(Order).where(Order.id == order_id, Order.status == order.status).values(status=target))
            if result.rowcount != 1:
                db.rollback()
                flash("The order status changed. Please review it again.", "warning")
            else:
                db.commit()
                flash("Order status updated.", "success")
        except SQLAlchemyError:
            db.rollback()
            flash("Order status could not be saved.", "danger")
    return redirect(url_for("account.admin_order_detail", order_id=order_id), code=303)