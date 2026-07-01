from flask import current_app, render_template
from . import regs_bp

@regs_bp.route("/", methods=["GET"])
def index():
    """Render the advisor REGS landing page."""
    current_app.logger.info("Advisor REGS landing page accessed.")
    return render_template("advisor/index.html")
