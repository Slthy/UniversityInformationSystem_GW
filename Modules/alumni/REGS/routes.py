from flask import current_app, render_template
from . import regs_bp

@regs_bp.route("/", methods=["GET"])
def index():
    """Render the alumni REGS landing page."""
    current_app.logger.info("Alumni REGS landing page accessed.")
    return render_template("alumni/index.html")
