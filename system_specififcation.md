# RBAC Implementation Specification
## Project: Poultry International ERP
## Objective: Modular, zero-touch integration of RBAC system.

### Constraints
1. **Zero-Touch Policy**: Existing business logic in `app.py` (25k+ lines) must remain 100% untouched.
2. **Minimal Modification**: Only 4 specific lines to be added to `app.py` as outlined in `implementation_plan.md`.
3. **Decoupling**: All logic must reside in `rbac.py`.
4. **Theme Consistency**: UI must maintain the existing Golden/Red corporate theme.

### Architecture Hooks
* **Registration Hook**: `register_rbac(app)` called immediately after `Flask` instance creation.
* **Database Hook**: `init_rbac_db()` called immediately after `init_db()` in the `__main__` block.

### Security Workflow
* **Authentication**: Maintain `session['role']` synchronization.
* **Authorization**: Global `before_request` middleware to intercept all routes.
* **UI**: `has_perm('ModuleName', 'ActionName')` context helper for sidebar and component visibility.
