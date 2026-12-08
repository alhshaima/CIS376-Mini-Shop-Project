# Assignment 4 — Task 2 final implementation

This source snapshot consolidates Steps 1–14 of Task 2 using the inherited Flask project and the Step 6 implementation discussed in the chat. It is intended for local SQLite development. It does not implement Assignment 4 Task 3 (profile management, wishlist, customer order-history screens, administrator customer/order management), or claim production deployment verification.

## Update the existing project once

1. Stop the development server (Ctrl+C). Back up the project, including its existing database and uncommitted changes, in a separate local folder. Do not upload the backup if it contains `.env` or customer information.
2. Extract the ZIP. Copy the included files and folders into `Course-376-Mini-Shop-Project` (the folder containing `app.py`) and choose Replace when prompted. Merge folders; do not delete the original folders. The archive does not contain `.env`, `.git`, `.venv`, or the database.
3. Open that original project in VS Code, use Terminal > New Terminal, and activate the existing environment if needed: `.venv\Scripts\Activate.ps1`.
4. Run `python -m pip install -r requirements.txt` only if dependencies are missing.
5. Run `python migrate_task2.py`. This adds missing SQLite columns, creates missing tables, preserves existing records, and maps legacy `Placed` status to `Created`. It does not reset existing stock. The old `migrate_stock.py` is no longer needed; do not rerun it. For a new empty database only, run `python seed.py` to add demo records.
6. Run `python -m pytest -v`. The supplied suite passed 64 cases in the test environment. Do not treat this as verification of your local repository until your tests pass.
7. Run `python app.py` and open http://127.0.0.1:8000/.

## Files to replace or add

Replace the complete files in the matching folder: `mini_shop/main.py`, `mini_shop/models.py`, `mini_shop/schemas.py`, `mini_shop/cart_storage.py`, `seed.py`, `templates/base.html`, `templates/login.html`, `templates/register.html`, `templates/cart.html`, `templates/catalog.html`, `templates/checkout.html`, `templates/confirmation.html`, `templates/product_detail.html`, `templates/admin/product_form.html`, `templates/admin/dashboard.html`, `static/styles.css`, `tests/test_app.py`, `tests/test_persistent_cart.py`, `tests/test_cart_validation.py`, `tests/test_guest_cart_merge.py`.

New files: `migrate_task2.py` (root), `tests/test_checkout_catalog.py`, `TASK2_SETUP.md` (optional documentation). No new folders are needed. Original unchanged source files are included for completeness. The test suite now submits the required checkout token; use the revised tests rather than mixing old and new versions.

## Final demo checklist

- Catalog: search, filter by category, change name and price sort in both directions, combine search/filter/sort, and clear filters.
- Cart: add, update, remove, reject invalid quantities and unavailable stock. Verify price totals and stock values.
- Register/log in; add products, log out/in, verify saved cart. Add a product as a guest and log in again to verify valid guest quantities merge.
- Checkout: submit invalid information, confirm feedback and retained cart. Correct the fields, submit once, and inspect purchased products, quantities, total and Created status. Confirm the cart clears. The order's stock deduction is visible in the administrator inventory.
- Administrator: log in at /admin/login, verify inventory and edit a stock quantity. Use existing administrator credentials. No real payment is collected.
- Browser responsive check: press F12, toggle device toolbar, verify the catalog, navigation, cart, checkout and administrator forms on a narrow viewport.

## Design decisions and verification scope

- Assignment 2 FR-CART-07 and Assignment 3 SD-04 proposed additive guest merging. Invalid guest items are skipped with feedback; saved quantities remain unchanged if combined stock is insufficient. Team approval and documentation alignment are still needed.
- Assignment 3 SD-05 / AD-01 use a one-time checkout token. This implementation additionally stores a unique checkout token on Order for database-backed duplicate prevention. The ER/data dictionary should document that technical column, the inherited `id`, `created_at`, `address` field mappings and retained order-item snapshots.
- Existing orders with legacy `Placed` status are mapped to `Created`; old orders without a known customer are not automatically linked to accounts. Legacy order rows retain nullable checkout tokens. Guest confirmation access is scoped to the current browser session, registered confirmation access to the authenticated owner (or administrator).
- Products with saved customer cart references cannot be hard deleted; an administrator can deactivate them instead. Existing order-item snapshots remain intact.
- SQLite migration was executed twice on a copy of the original uploaded database and preserved record counts. It has not been run on the user's current database. The source is reconstructed from the original ZIP plus prior code in the chat, not a live copy of the latest local repository.
- Tests cover inherited functions, authentication, persistent carts, quantity validation, guest merging, checkout validation, order ownership, stock deduction, replay protection, rollback, and combined catalog operations. Real browser/mobile and performance/load, simultaneous requests, MySQL, HTTPS/TLS, and formal final acceptance testing remain unverified. Bootstrap uses the existing CDN. Keep this a local demo; do not deploy with debug mode or the development secret/default administrator credentials.