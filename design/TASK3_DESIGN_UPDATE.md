# Task 3 — Updated design artifacts (Assignment 3 addendum)

This addendum supplies the revised portions of the design artifacts, rather than silently changing the original submitted PDFs. Use these revisions with Assignment 3; all unaffected design content remains unchanged. The decisions below require team approval where the source left a rule unspecified. Source basis: Assignment 2 FR-ACC-01–09, FR-ORD-05–06, FR-WISH-01–04, FR-ADM-CUST-01–05, FR-ADM-ORD-01–03; UC-07, UC-08, UC-09, UC-15, UC-16; Assignment 3 CD-01, ER-01, SD-02, SD-04, SD-06, AD-02, AD-04, STM-01 (Order), STM-02 (Customer Account), UF-01, UF-02, and NFR-SEC-01/03.

## CD-01 and ER-01 — revised account and wishlist portions

Customer has the inherited attributes id, full_name, email, password_hash, phone, address, account_status, created_at; add **auth_version: VARCHAR(64), NOT NULL**, a random opaque session-revocation value. It is generated on account creation and rotated when the account is disabled/enabled or its password changes. It is not displayed as profile information. The Flask authenticated session carries the customer ID and matching auth_version. The customer has zero or one persistent Cart, zero or one persistent Wishlist (created on first add), and zero or more Orders. Guest orders have no customer ID; registered orders have one. No orders are deleted by customer-account management. The approved Wishlist and WishlistItem entities are implemented without changing their relationships. WishlistItem has a unique constraint on (wishlist_id, product_id). Cart and Wishlist depend on Customer and their items are removed on permitted account deletion. Product deletion is refused if a persistent cart or wishlist refers to it; an administrator may deactivate the product instead. The OrderItem snapshot continues to preserve the product name and price even when a product is removed from the catalog.

Revised data dictionary row:

| Entity | Attribute | Type | Constraint | Description |
|---|---|---|---|---|
| Customer | auth_version | VARCHAR(64) | NOT NULL | Random session-revocation value; rotate on password or account-status changes; compare to authenticated session before account access. |

Existing Task 2 implementation field: Order.checkout_token, VARCHAR(64), UNIQUE, nullable for legacy orders; prevents multiple orders from one checkout attempt. Product.stock_quantity remains nonnegative. These fields are retained.

See `CD-01_ER-01_Task3.puml` for the revised class and relationship portion. Attribute `id` is the existing physical implementation of conceptual identifiers such as customer_id and wishlist_id; foreign-key columns preserve the conceptual relationships.

## SD-02 / AD-02 — revised authenticated session and profile behavior

1. Validate email and password and require Active account status. Reject invalid credentials without disclosing the account's existence.
2. Apply the approved guest-cart transfer flow SD-04. Commit before replacing the guest session; on a storage failure preserve guest cart and ask the user to retry.
3. Create a new authenticated session with customer ID, auth_version, last_activity timestamp, and fresh CSRF token. Administrator login sets admin ID and last_activity and a fresh CSRF token on the next request.
4. At each authenticated request, expire the session after 30 minutes of inactivity; otherwise refresh last_activity. For a customer, confirm the account still exists, is Active, and auth_version matches. For an administrator, confirm the account exists. Deny protected requests on failed authentication. Customer logout removes authentication and rotates CSRF; administrator logout clears the session.
5. UC-07: authenticated customer views their own full name, email, phone and address; validates and saves supported edits only; duplicate email and invalid input leave previous data unchanged. Optional password change: require the existing password and matching new password confirmation, hash the new password, rotate auth_version, and keep the current session with the new value. Previous customer sessions become invalid.

`SD-02_Task3.puml` depicts the revised login and access check. Password-change support is an implementation addition under appropriate password handling, not a separately numbered approved requirement. No email verification, password-reset email, or MFA was specified or implemented. HTTPS requires deployment configuration.

## STM-02 / UC-15 — revised deletion guard

Active <-> Disabled is administrator-only. Both Active and Disabled can transition to Deleted only when the customer has **no associated orders**. If orders exist, reject deletion and advise disabling. If permitted, delete the customer, their persistent cart and wishlist, and their cart/wishlist items in one transaction. Preserve registered order history and all guest orders. Rotate auth_version for enable/disable. Deleted is terminal for that account identity; a later registration is a new account, not reactivation. This guard resolves the unspecified deletion policy in FR-ADM-CUST-05 / UC-15; team confirmation is required. See `STM-02_Task3.puml`.

## SD-06 / AD-04 / STM-01 — order state rules retained

Created -> Confirmed -> Processing -> Completed. Only administrators may apply the next transition. No skipping, reverse, repeated or post-completion transitions; preserve state on failure. `Order.can_transition_to()` validates and the conditional SQL update checks the previous state before saving. Both registered and guest orders appear in administrator order management. Customers see only their own registered orders. The Task 6 state diagram titles are used here: STM-01 = Order, STM-02 = Customer Account (earlier references in Assignment 3 are inconsistent).

## UF-01 / UF-02 — navigation

Authenticated customer navigation: Products, Cart, Profile (Edit Profile, Change Password), Wishlist (Add from catalog/detail, Remove from Wishlist), Order History (View Details), Logout. Guest users cannot access profile, wishlist, or order history. Administrator navigation: Dashboard, product/category management, Customers (Create/Edit/Enable/Disable/Delete), Orders (View Details/Next Status), Logout. New routes are implemented by `mini_shop/account_routes.py`; this is part of the Flask application logic layer, not a new architecture layer.

## Traceability / acceptance evidence

| Requirements | Implementation | Verification in test_task3.py |
|---|---|---|
| FR-ACC-06/07/09 | profile, profile_edit, ProfileForm | profile update, invalid data, duplicate email, protected pages |
| FR-ACC-01–05/08, NFR-SEC-01/03 | existing registration/login/logout; auth_version; change_password; session expiry | password change, disable/enable session invalidation, inactivity, inherited authentication suite |
| FR-ORD-05/06 | orders, order_detail, Order.customer_id | history and ownership; existing checkout regression |
| FR-WISH-01–04 | Wishlist, WishlistItem, wishlist routes | persistence, duplicates, ownership, unavailable products |
| FR-ADM-CUST-01–05 | administrator customer list/create/edit/status/delete | valid/invalid creation, editing, status, deletion guard and dependent cleanup |
| FR-ADM-ORD-01–03 | admin_orders, admin_order_detail, admin_order_status, Order.can_transition_to | workflow and guest order visibility |
| FR-ADM-03, FR-ACC-09 | route guards and CSRF | unauthorized access and CSRF |

## Verification boundaries

The code and tests implement the specified behavior on SQLite. Team approval is still needed for the deletion and previously proposed additive guest-cart rule. Browser/manual usability, MySQL migration, HTTPS deployment, concurrent stress testing, and copied-cookie replay after logout are outside the verified scope; Flask signed-cookie sessions are not a server-side per-session revocation store. For production, enforce TLS, a strong secret, deployment security, and a server-side session store if immediate individual-session revocation is required. Existing guest/legacy orders are not retrospectively assigned based on email, to avoid exposing someone else's order.