from flask import current_app, render_template
from . import apps_bp

@apps_bp.route("/", methods=["GET"])
def index():
    """Render the advisor APPS landing page."""
    current_app.logger.info("Advisor APPS landing page accessed.")
    return render_template("advisor/index.html")
