"""Browser-driven end-to-end tests for auth.

Runs against the live app and the selenium grid started by
``docker compose -f docker/docker-compose.dev.yml up``, so it uses the
seeded development database rather than the test database. Run with::

    rosemary test auth --e2e
"""

import time
import uuid

import pyotp
import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from tests.selenium_support import close_driver, get_host_for_selenium_testing, initialize_driver

pytestmark = pytest.mark.e2e


def test_login_with_seeded_user_reaches_the_dashboard():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        driver.get(f"{host}/login")

        driver.find_element(By.NAME, "email").send_keys("user1@example.com")
        driver.find_element(By.NAME, "password").send_keys("1234")
        driver.find_element(By.ID, "submit").click()

        # The logout control is an icon link, so match on its href rather than
        # on link text.
        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.CSS_SELECTOR, 'a[href="/logout"]')))
        assert driver.current_url.rstrip("/") == host.rstrip("/")
    finally:
        close_driver(driver)


def test_login_with_wrong_password_keeps_the_user_on_the_form():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        driver.get(f"{host}/login")

        driver.find_element(By.NAME, "email").send_keys("user1@example.com")
        driver.find_element(By.NAME, "password").send_keys("definitely-not-the-password")
        driver.find_element(By.ID, "submit").click()

        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.NAME, "password")))
        assert "/login" in driver.current_url
        assert not driver.find_elements(By.CSS_SELECTOR, 'a[href="/logout"]')
    finally:
        close_driver(driver)


# --- Login con segundo factor (WI200-3, #20) -----------------------------------
#
# Cada prueba registra una cuenta nueva desde la interfaz y le activa el 2FA
# desde el perfil, así que no depende de los usuarios sembrados ni los modifica.

TWO_FACTOR_PASSWORD = "secretpass"


def _submit_with_enter(driver, element):
    """Envía el formulario con Enter y espera a que la respuesta sustituya la página.

    Enter va al elemento con el foco y no depende de que el diseño ya esté
    estable, a diferencia de un clic (ver las pruebas de profile).
    """
    WebDriverWait(driver, 15).until(lambda d: d.execute_script("return document.readyState") == "complete")
    element.send_keys(Keys.ENTER)
    WebDriverWait(driver, 15).until(EC.staleness_of(element), "the form was never submitted")


def _fill_and_submit(driver, values: dict[str, str], submit_from: str):
    for name, value in values.items():
        field = driver.find_element(By.NAME, name)
        field.clear()
        field.send_keys(value)
    _submit_with_enter(driver, driver.find_element(By.NAME, submit_from))


def _invalid_totp_code(secret):
    totp = pyotp.TOTP(secret)
    now = time.time()
    window_codes = {totp.at(now - 30), totp.at(now), totp.at(now + 30)}
    return next(str(c) for c in range(100000, 100010) if str(c) not in window_codes)


def _user_with_two_factor(driver, host):
    """Registra una cuenta, activa su 2FA y cierra sesión. Devuelve (email, secreto, códigos)."""
    email = f"tfa-{uuid.uuid4().hex[:10]}@example.com"
    driver.get(f"{host}/signup/")
    _fill_and_submit(
        driver,
        {"name": "Ada", "surname": "Lovelace", "email": email, "password": TWO_FACTOR_PASSWORD},
        submit_from="password",
    )

    driver.get(f"{host}/profile/summary")
    _submit_with_enter(driver, driver.find_element(By.ID, "setup-2fa-button"))
    secret = WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, "totp-manual-secret"))).text
    code_field = driver.find_element(By.ID, "enable-totp-code")
    code_field.send_keys(pyotp.TOTP(secret).now())
    _submit_with_enter(driver, code_field)
    box = WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, "recovery-codes-box")))
    codes = [element.text for element in box.find_elements(By.TAG_NAME, "code")]

    driver.get(f"{host}/logout")
    return email, secret, codes


def _log_in_with_password(driver, host, email):
    driver.get(f"{host}/login")
    _fill_and_submit(driver, {"email": email, "password": TWO_FACTOR_PASSWORD}, submit_from="password")
    WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, "two-factor-login-form")))
    assert driver.current_url.endswith("/login/2fa")
    assert not driver.find_elements(By.CSS_SELECTOR, 'a[href="/logout"]')


def test_login_with_2fa_asks_for_the_code_and_accepts_a_valid_one():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        email, secret, _ = _user_with_two_factor(driver, host)

        _log_in_with_password(driver, host, email)
        _fill_and_submit(driver, {"code": pyotp.TOTP(secret).now()}, submit_from="code")

        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.CSS_SELECTOR, 'a[href="/logout"]')))
        assert driver.current_url.rstrip("/") == host.rstrip("/")
    finally:
        close_driver(driver)


def test_login_with_2fa_rejects_a_wrong_code_and_accepts_a_recovery_code_once():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        email, secret, codes = _user_with_two_factor(driver, host)

        _log_in_with_password(driver, host, email)
        _fill_and_submit(driver, {"code": _invalid_totp_code(secret)}, submit_from="code")
        error = WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, "two-factor-login-error")))
        assert "Invalid authentication or recovery code." in error.text
        assert not driver.find_elements(By.CSS_SELECTOR, 'a[href="/logout"]')

        _fill_and_submit(driver, {"code": codes[0]}, submit_from="code")
        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, "two-factor-card")))
        assert "You logged in with a recovery code" in driver.page_source

        driver.get(f"{host}/logout")
        _log_in_with_password(driver, host, email)
        _fill_and_submit(driver, {"code": codes[0]}, submit_from="code")
        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, "two-factor-login-error")))
        assert not driver.find_elements(By.CSS_SELECTOR, 'a[href="/logout"]')
    finally:
        close_driver(driver)
