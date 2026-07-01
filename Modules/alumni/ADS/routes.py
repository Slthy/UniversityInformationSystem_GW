from flask import current_app, flash, render_template
from flask_babel import _
from utils.decorators import login_required, role_required
from . import ads_bp

# TODO
# view transcript for alumni
@ads_bp.route("view_transcript/<int:student_id>")
@login_required
@role_required('alumni', 'system_admin')
def view_transcript(student_id):
    """Render the alumni transcript view placeholder for the requested student."""
    current_app.logger.info("Alumni transcript view accessed for student %s.", student_id)
    flash(_("Transcript viewing feature is under development."), "info")
    return render_template("alumni/view_transcript.html")

# TODO
# readmit to PhD program
@ads_bp.route('/readmit_phd/<int:student_id>', methods=['POST'])   
@login_required
@role_required('alumni', 'system_admin')
def readmit_phd(student_id):
    """Render the alumni PhD readmission placeholder after a submission attempt."""
    current_app.logger.info("Alumni readmit PhD endpoint accessed for student %s.", student_id)
    flash(_("PhD readmission feature is under development."), "info")
    return render_template('alumni/readmit_phd.html', student_id=student_id)
