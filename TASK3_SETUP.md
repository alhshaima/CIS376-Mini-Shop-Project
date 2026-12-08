# Assignment 4 — Task 3 final integration

## One-time installation (Windows / VS Code)

Stop the app. Back up the entire current project, particularly `instance/mini_shop.db` and `.env`. Extract `Task3_Final_Source.zip` into a separate folder. Copy its **contents** (not the outer folder) into your existing `Course-376-Mini-Shop-Project`, allowing file replacement. This archive includes the complete Task 2 baseline and Task 3 source, not your database, `.env`, `.venv`, or `.git`. Keep those existing files/folders. No manual per-file edits are required. The only new folder is `design/`, included automatically. Do not run seed against your existing database or delete it. Do not rerun the old stock migration.

From the original project directory in VS Code PowerShell (with the app stopped):

```powershell
.venv\Scripts\Activate.ps1
python migrate_task3.py
python -m pytest -v
python app.py
```

If dependencies are missing, use `python -m pip install -r requirements.txt` inside the virtual environment first. No new dependency was introduced. Migration supports SQLite only. It includes the idempotent Task 2 migration for users who did not run it. It adds `wishlists`, `wishlist_items`, and `customers.auth_version`; existing data is retained. Old signed-in sessions must sign in again. Existing passwords are unchanged. For a fresh empty database only, run `python seed.py` after migration to create demo inventory and a development admin. For local development, set a strong unique SECRET_KEY in `.env` (generate using `python -c "import secrets; print(secrets.token_hex(32))"`); do not commit `.env`. The inherited seed has a development-only default admin password and is not for deployment. Set SESSION_COOKIE_SECURE=1 only when serving HTTPS. Do not use the Flask dev server publicly.

## Files

Replace: `mini_shop/main.py`, `mini_shop/models.py`, `mini_shop/schemas.py`, `templates/base.html`, `templates/catalog.html`, `templates/product_detail.html`, `templates/confirmation.html`, `templates/admin/dashboard.html`, `tests/test_app.py` (test fixture correction). All unchanged Task 2 source is included as well so the final archive is self-contained.

New: `mini_shop/account_routes.py`, `migrate_task3.py`, `templates/profile.html`, `templates/customer_form.html`, `templates/password.html`, `templates/wishlist.html`, `templates/order_list.html`, `templates/order_detail.html`, `templates/admin/customers.html`, `tests/test_task3.py`, this setup file, and `design/` (design revisions). No file removal required. Retain the existing `migrate_stock.py` if you want, but do not run it.

## Final demo

Open http://127.0.0.1:8000/ and use the site's navigation. Use a separate browser/private window for administrator versus customer login. Use test data, not real personal information.

1. Register a fresh customer (e.g. demo@example.com, unique password of at least 8 characters), log in, open Profile, edit name/email/phone/address, verify saved information after login. Change password and verify old password fails.
2. Add a product to Wishlist from the catalog or product page. Try adding twice (one entry only), log out and back in (entry remains), remove it (empty state). Save another item if desired.
3. Add a product to the cart, check out, open Order History and View Details. Check product, quantity, total and Created status. A different customer must not see the first customer's orders or be able to open their order detail URL.
4. Administrator: sign in with your existing admin credentials at /admin/login. Click Customers. Create an additional demo account; update its information; disable it; confirm login is rejected; enable it and confirm login works. Delete the additional account with no orders; verify it disappears. Attempt to delete the customer with an order; verify rejection and preserved order.
5. Administrator: click Orders. Open an order and move through Created -> Confirmed -> Processing -> Completed. Only the next status is displayed; Completed has no further action. Customer logs back in and sees Completed in Order History. Guest orders also appear in the administrator list.
6. Regression: confirm Task 2 cart persistence, guest merge, validation, checkout and catalog search/filter/sort still work. Check narrow browser width and navigation manually. Run all automated tests. Capture screenshots for evidence and commit/push the source to the team repository after verification (never commit `.env`, `.venv`, or the live database).

## Expected tests and design

84 passed in the build environment (64 existing + 20 new); local environment may differ. Existing original database and representative Task 2 database migrations were run twice against copies, and the existing account/password, cart, order, status, token, stock and item data were checked. Actual local database and Git repository not modified by this archive. `design/TASK3_DESIGN_UPDATE.md` and PlantUML sources are updated portions of Assignment 3 artifacts; incorporate them into the team's design package if approved. The original submitted PDFs are unchanged. Deletion policy: block deletion for customers with linked orders; permit otherwise, cascading cart/wishlist cleanup. Additive guest merge is the prior proposed rule. Both need team confirmation. Browser/mobile appearance, production HTTPS, MySQL, load/concurrency and complete cookie-replay protection have not been verified.