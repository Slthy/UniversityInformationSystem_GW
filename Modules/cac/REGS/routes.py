from flask import current_app, render_template
from . import regs_bp

@regs_bp.route("/", methods=["GET"])
def index():
    """Render the CAC REGS landing page."""
    current_app.logger.info("CAC REGS landing page accessed.")
    return render_template("cac/index.html")
