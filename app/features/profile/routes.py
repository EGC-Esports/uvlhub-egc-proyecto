from flask import abort, flash, make_response, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required
from splent_framework.utils.form_helpers import form_error, form_success

from app.features.auth.services import SERVER_SESSION_KEY, AuthenticationService, TwoFactorService, UserSessionService
from app.features.profile import profile_bp
from app.features.profile.forms import TwoFactorActionForm, TwoFactorCodeForm, UserProfileForm
from app.features.profile.qr import generate_qr_data_uri
from app.features.profile.services import UserProfileService

authentication_service = AuthenticationService()
two_factor_service = TwoFactorService()
user_session_service = UserSessionService()
user_profile_service = UserProfileService()


def _no_store(response):
    """Evita que el navegador o proxies cacheen secretos TOTP o códigos de recuperación."""
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


def _has_csrf_error(form) -> bool:
    """Detecta fallos de CSRF sin fallar cuando WTF_CSRF_ENABLED está desactivado."""
    csrf_field = getattr(form, "csrf_token", None)
    return bool(csrf_field and csrf_field.errors)


def _render_profile_summary(
    page: int = 1,
    *,
    recovery_codes: list[str] | None = None,
    enable_form: TwoFactorCodeForm | None = None,
    disable_form: TwoFactorCodeForm | None = None,
    status_code: int = 200,
):
    summary = user_profile_service.summary_for_user(current_user.id, page)
    user_sessions = user_session_service.get_by_user(current_user)
    current_session = user_session_service.current(current_user)
    two_factor_enabled = bool(current_user.two_factor_enabled)
    two_factor_pending = not two_factor_enabled and bool(current_user.totp_secret)

    totp_qr_data_uri = None
    totp_manual_secret = None
    remaining_recovery_codes = None

    if two_factor_pending:
        totp_qr_data_uri = generate_qr_data_uri(current_user.get_totp_uri())
        totp_manual_secret = current_user.totp_secret
    elif two_factor_enabled:
        remaining_recovery_codes = two_factor_service.remaining_recovery_codes(current_user)

    response = make_response(
        render_template(
            "profile/summary.html",
            user_profile=current_user.profile,
            user=current_user,
            two_factor_enabled=two_factor_enabled,
            two_factor_pending=two_factor_pending,
            totp_qr_data_uri=totp_qr_data_uri,
            totp_manual_secret=totp_manual_secret,
            recovery_codes=recovery_codes,
            remaining_recovery_codes=remaining_recovery_codes,
            user_sessions=user_sessions,
            current_session=current_session,
            session_action_form=TwoFactorActionForm(),
            setup_form=TwoFactorActionForm(),
            cancel_form=TwoFactorActionForm(),
            enable_form=enable_form or TwoFactorCodeForm(),
            disable_form=disable_form or TwoFactorCodeForm(),
            **summary,
        ),
        status_code,
    )
    if two_factor_pending or recovery_codes is not None:
        return _no_store(response)
    return response


@profile_bp.route("/profile/edit", methods=["GET", "POST"])
@login_required
def edit_profile():
    profile = authentication_service.get_authenticated_user_profile()
    if not profile:
        return redirect(url_for("public.index"))

    # obj=profile prefills the form on GET; on POST it backfills any field
    # absent from the submitted data, so a partial edit keeps stored values.
    form = UserProfileForm(obj=profile)
    if request.method == "POST":
        result, errors = user_profile_service.update_profile(profile.id, form)
        if errors:
            return form_error("profile/edit.html", form, errors)
        return form_success("profile.edit_profile", "Profile updated successfully")

    return render_template("profile/edit.html", form=form)


@profile_bp.route("/profile/summary")
@login_required
def my_profile():
    page = request.args.get("page", 1, type=int)
    return _render_profile_summary(page=page)


@profile_bp.route("/profile/sessions/<int:session_id>/close", methods=["POST"])
@login_required
def close_session(session_id: int):
    form = TwoFactorActionForm()
    if not form.validate_on_submit():
        abort(400)

    active_session = user_session_service.current(current_user)
    if active_session is None:
        flash("Could not verify the current session. No sessions were closed.", "error")
    elif active_session.id == session_id:
        flash("The current session cannot be closed here. Use log out instead.", "error")
    elif user_session_service.revoke_by_id(current_user, session_id):
        flash("Session closed.", "success")
    else:
        flash("Session not found or already closed.", "error")

    return redirect(url_for("profile.my_profile"))


@profile_bp.route("/profile/sessions/close-others", methods=["POST"])
@login_required
def close_other_sessions():
    form = TwoFactorActionForm()
    if not form.validate_on_submit():
        abort(400)

    active_session = user_session_service.current(current_user)
    current_token = session.get(SERVER_SESSION_KEY)
    if active_session is None or not current_token:
        flash("Could not verify the current session. No sessions were closed.", "error")
        return redirect(url_for("profile.my_profile"))

    closed_count = user_session_service.revoke_all(current_user, exclude_token=current_token)
    if closed_count:
        flash(f"Closed {closed_count} other session(s).", "success")
    else:
        flash("There are no other sessions to close", "info")
    return redirect(url_for("profile.my_profile"))


@profile_bp.route("/profile/2fa/setup", methods=["POST"])
@login_required
def setup_two_factor():
    form = TwoFactorActionForm()
    if not form.validate_on_submit():
        abort(400)

    if current_user.two_factor_enabled:
        flash("Two-factor authentication is already enabled.", "info")
        return redirect(url_for("profile.my_profile"))

    two_factor_service.start_setup(current_user)
    flash(
        "Scan the QR code with your authenticator app and enter the 6-digit code to finish enabling 2FA.",
        "info",
    )
    return redirect(url_for("profile.my_profile"))


@profile_bp.route("/profile/2fa/cancel", methods=["POST"])
@login_required
def cancel_two_factor_setup():
    form = TwoFactorActionForm()
    if not form.validate_on_submit():
        abort(400)

    # Solo cancela configuraciones pendientes; nunca desactiva un 2FA ya habilitado.
    if current_user.two_factor_enabled:
        flash("Cannot cancel: two-factor authentication is already enabled. Use disable instead.", "error")
        return redirect(url_for("profile.my_profile"))

    if current_user.totp_secret:
        two_factor_service.disable(current_user)
        flash("Two-factor authentication setup cancelled.", "info")

    return redirect(url_for("profile.my_profile"))


@profile_bp.route("/profile/2fa/enable", methods=["POST"])
@login_required
def enable_two_factor():
    form = TwoFactorCodeForm()
    if not form.validate_on_submit() and _has_csrf_error(form):
        abort(400)

    if current_user.two_factor_enabled:
        flash("Two-factor authentication is already enabled.", "info")
        return redirect(url_for("profile.my_profile"))

    if not current_user.totp_secret:
        flash("Start two-factor authentication setup before verifying a code.", "error")
        return redirect(url_for("profile.my_profile"))

    if not form.validate_on_submit():
        flash("Enter the 6-digit authentication code to enable 2FA.", "error")
        return _render_profile_summary(enable_form=form)

    recovery_codes = two_factor_service.enable(current_user, form.code.data)
    if recovery_codes is None:
        flash("Invalid authentication code. Two-factor authentication remains disabled.", "error")
        return _render_profile_summary(enable_form=form)

    flash("Two-factor authentication enabled successfully.", "success")
    return _render_profile_summary(recovery_codes=recovery_codes)


@profile_bp.route("/profile/2fa/disable", methods=["POST"])
@login_required
def disable_two_factor():
    form = TwoFactorCodeForm()
    if not form.validate_on_submit() and _has_csrf_error(form):
        abort(400)

    if not current_user.two_factor_enabled:
        flash("Two-factor authentication is not enabled.", "info")
        return redirect(url_for("profile.my_profile"))

    if not form.validate_on_submit():
        flash("Enter your current 6-digit authentication code to disable 2FA.", "error")
        return _render_profile_summary(disable_form=form)

    if not two_factor_service.verify_totp(current_user, form.code.data):
        flash("Invalid authentication code. Two-factor authentication remains enabled.", "error")
        return _render_profile_summary(disable_form=form)

    two_factor_service.disable(current_user)
    flash("Two-factor authentication disabled.", "success")
    return redirect(url_for("profile.my_profile"))
