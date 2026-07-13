import os
import sys

# Inject backend path into sys.path to allow flat imports across all blueprints
backend_dir = os.path.dirname(os.path.abspath(__file__))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from flask import Flask, url_for, current_app
from werkzeug.routing.exceptions import BuildError
from extensions import (
    cache, init_db, format_currency, inject_integer_fields, datetimeformat
)
from rbac import register_rbac

# Import all blueprints
from modules.shared.routes import shared_bp
from modules.auth.routes import auth_bp
from modules.dashboard.routes import dashboard_bp
from modules.parameters.routes import parameters_bp
from modules.chart_of_accounts.routes import chart_of_accounts_bp
from modules.job.routes import job_bp
from modules.employee.routes import employee_bp
from modules.partner.routes import partner_bp
from modules.product.routes import product_bp
from modules.inventory.routes import inventory_bp
from modules.assets.routes import assets_bp
from modules.bank.routes import bank_bp
from modules.flock.routes import flock_bp
from modules.hatchery.routes import hatchery_bp
from modules.sales.routes import sales_bp
from modules.purchase.routes import purchase_bp
from modules.expense.routes import expense_bp
from modules.receipt.routes import receipt_bp
from modules.payable.routes import payable_bp
from modules.payment_voucher.routes import payment_voucher_bp
from modules.journal_voucher.routes import journal_voucher_bp
from modules.ledger.routes import ledger_bp
from modules.user_management.routes import user_management_bp
from modules.reports.routes import reports_bp

def create_app():
    # Resolve frontend templates and static files relative to project base
    base_dir = os.path.dirname(backend_dir)
    template_dir = os.path.join(base_dir, 'frontend', 'templates')
    static_dir = os.path.join(base_dir, 'frontend', 'static')
    
    app = Flask(__name__, template_folder=template_dir, static_folder=static_dir)
    
    # Session, upload and security config
    app.secret_key = os.environ.get('SECRET_KEY', 'your_secret_key')
    app.config['SESSION_PERMANENT'] = False
    app.config['UPLOAD_FOLDER'] = os.path.join(base_dir, 'uploads')
    
    # Initialize cache
    cache.init_app(app, config={'CACHE_TYPE': 'SimpleCache', 'CACHE_DEFAULT_TIMEOUT': 300})
    
    # Initialize RBAC
    register_rbac(app)
    
    # Initialize database schemas
    init_db()
    
    # Register custom filters and context processors
    app.template_filter('format_currency')(format_currency)
    app.template_filter('datetimeformat')(datetimeformat)
    app.context_processor(inject_integer_fields)
    
    # Register all Blueprints (all use url_prefix='' to keep existing paths unchanged)
    app.register_blueprint(shared_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(parameters_bp)
    app.register_blueprint(chart_of_accounts_bp)
    app.register_blueprint(job_bp)
    app.register_blueprint(employee_bp)
    app.register_blueprint(partner_bp)
    app.register_blueprint(product_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(assets_bp)
    app.register_blueprint(bank_bp)
    app.register_blueprint(flock_bp)
    app.register_blueprint(hatchery_bp)
    app.register_blueprint(sales_bp)
    app.register_blueprint(purchase_bp)
    app.register_blueprint(expense_bp)
    app.register_blueprint(receipt_bp)
    app.register_blueprint(payable_bp)
    app.register_blueprint(payment_voucher_bp)
    app.register_blueprint(journal_voucher_bp)
    app.register_blueprint(ledger_bp)
    app.register_blueprint(user_management_bp)
    app.register_blueprint(reports_bp)
    # Register build error handler to dynamically resolve flat url_for endpoints in blueprints
    def url_build_error_handler(error, endpoint, values):
        if '.' not in endpoint:
            for ep in current_app.view_functions:
                if ep.endswith('.' + endpoint):
                    try:
                        return url_for(ep, **values)
                    except BuildError:
                        pass
        raise error
    app.url_build_error_handlers.append(url_build_error_handler)
    
    return app

app = create_app()

if __name__ == '__main__':
    # Run the application
    app.run(debug=True)
