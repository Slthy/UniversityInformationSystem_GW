from flask import current_app, render_template
from . import regs_bp

@regs_bp.route("/", methods=["GET"])
def index():
    """Render the applicant REGS landing page."""
    current_app.logger.info("Applicant REGS landing page accessed.")
    return render_template("applicant/index.html")
