from flask import current_app, render_template
from . import apps_bp

@apps_bp.route("/", methods=["GET"])
def index():
    """Render the instructor APPS landing page."""
    current_app.logger.info("Instructor APPS landing page accessed.")
    return render_template("instructor/index.html")
