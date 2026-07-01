from flask import current_app, render_template
from . import apps_bp

@apps_bp.route("/", methods=["GET"])
def index():
    current_app.logger.info("Student APPS landing page accessed.")
    return render_template("student/index.html")
