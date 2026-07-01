from flask import current_app, render_template
from . import ads_bp

@ads_bp.route("/", methods=["GET"])
def index():
    """Render the CAC ADS landing page."""
    current_app.logger.info("CAC ADS landing page accessed.")
    return render_template("cac/index.html")
