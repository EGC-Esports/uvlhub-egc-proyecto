from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_user, logout_user
from splent_framework.utils.form_helpers import form_error

from app.features.auth import auth_bp
from app.features.auth.forms import LoginForm, SignupForm, TwoFactorLoginForm
from app.features.auth.services import (
    LOGIN_METHOD_RECOVERY,
    AuthenticationService,
    TwoFactorLoginService,
    TwoFactorService,
)
from app.features.profile.services import UserProfileService

authentication_service = AuthenticationService()
two_factor_service = TwoFactorService()
two_factor_login_service = TwoFactorLoginService()
user_profile_service = UserProfileService()


@auth_bp.route("/signup/", methods=["GET", "POST"])
def show_signup_form():
    if current_user.is_authenticated:
        return redirect(url_for("public.index"))

    form = SignupForm()
    if form.validate_on_submit():
        email = form.email.data
        if not authentication_service.is_email_available(email):
            return form_error("auth/signup_form.html", form, {"email": [f"{email} in use"]})

        user = authentication_service.create_with_profile(**form.data)
        login_user(user, remember=True)
        return redirect(url_for("public.index"))

    return render_template("auth/signup_form.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("public.index"))

    form = LoginForm()
    if request.method == "POST" and form.validate_on_submit():
        user = authentication_service.authenticate(form.email.data, form.password.data)
        if user is None:
            return form_error("auth/login_form.html", form, {"credentials": ["Invalid credentials"]})

        remember = bool(form.remember_me.data)
        if user.two_factor_enabled:
            # Sin login_user todavía: ni sesión ni cookie de "remember me"
            # hasta que se valide el segundo factor.
            two_factor_login_service.start(user, remember)
            return redirect(url_for("auth.login_two_factor"))

        two_factor_login_service.clear()
        login_user(user, remember=remember)
        return redirect(url_for("public.index"))

    return render_template("auth/login_form.html", form=form)


@auth_bp.route("/login/2fa", methods=["GET", "POST"])
def login_two_factor():
    if current_user.is_authenticated:
        return redirect(url_for("public.index"))

    user = two_factor_login_service.pending_user()
    if user is None:
        flash("Log in with your email and password first.", "info")
        return redirect(url_for("auth.login"))

    form = TwoFactorLoginForm()
    if request.method == "POST" and form.validate_on_submit():
        method = two_factor_service.verify_login_code(user, form.code.data)
        if method is not None:
            two_factor_login_service.complete(user)
            if method == LOGIN_METHOD_RECOVERY:
                remaining = two_factor_service.remaining_recovery_codes(user)
                flash(
                    f"You logged in with a recovery code, which can no longer be used. "
                    f"Remaining recovery codes: {remaining}.",
                    "warning",
                )
                return redirect(url_for("profile.my_profile"))
            return redirect(url_for("public.index"))

        if not two_factor_login_service.register_failed_attempt():
            flash("Too many invalid codes. Log in again.", "error")
            return redirect(url_for("auth.login"))
        return render_template(
            "auth/login_two_factor.html", form=form, error="Invalid authentication or recovery code."
        )

    return render_template("auth/login_two_factor.html", form=form)


@auth_bp.route("/logout")
def logout():
    two_factor_login_service.clear()
    logout_user()
    return redirect(url_for("public.index"))
