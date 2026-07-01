from flask import current_app, render_template
from . import ads_bp

@ads_bp.route("/", methods=["GET"])
def index():
    """Render the applicant ADS landing page."""
    current_app.logger.info("Applicant ADS landing page accessed.")
    return render_template("applicant/index.html")
