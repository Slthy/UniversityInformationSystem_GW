from flask import current_app, render_template
from . import apps_bp

@apps_bp.route("/", methods=["GET"])
def index():
    """Render the alumni APPS landing page."""
    current_app.logger.info("Alumni APPS landing page accessed.")
    return render_template("alumni/index.html")
