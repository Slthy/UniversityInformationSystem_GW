from flask import current_app, render_template
from . import ads_bp


@ads_bp.route("/", methods=["GET"])
def index():
    """Render the reviewer ADS landing page."""
    current_app.logger.info("Reviewer ADS landing page accessed.")
    return render_template("reviewer/index.html")
