"""Browser-driven end-to-end tests for the cart interface (WI-6.2, #27).

Runs against the live app and the selenium grid started by
``docker compose -f docker/docker-compose.dev.yml up``, so it uses the
seeded development database. Run with::

    rosemary test cart --e2e

Every test starts from a new browser, so the anonymous cart (kept in the
session cookie) starts empty. The test that logs in uses the seeded
``user2@example.com`` and empties its persistent cart before and after, so it
leaves the shared database as it found it.
"""

import base64
from io import BytesIO
from zipfile import ZipFile

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from tests.selenium_support import close_driver, get_host_for_selenium_testing, initialize_driver

pytestmark = pytest.mark.e2e

DATASET_TITLE = "Sample dataset 1"
DATASET_DOI = "10.1234/dataset1"
DATASET_TWO_DOI = "10.1234/dataset2"
DATASET_FILES = [
    {"file1.uvl", "file2.uvl", "file3.uvl"},
    {"file4.uvl", "file5.uvl", "file6.uvl"},
]
USER_EMAIL = "user2@example.com"
USER_PASSWORD = "1234"

CART_COUNTER = (By.ID, "cart-count")
DATASET_PAGE_BUTTON = (By.ID, "dataset-cart-button")
CART_DOWNLOAD_BUTTON = (By.ID, "cart-download-button")


def wait_for_counter(driver, count):
    WebDriverWait(driver, 15).until(EC.text_to_be_present_in_element(CART_COUNTER, str(count)))
    assert driver.find_element(*CART_COUNTER).text.strip() == str(count)


def wait_for_button_state(driver, locator, in_cart):
    expected = "true" if in_cart else "false"
    WebDriverWait(driver, 15).until(EC.text_to_be_present_in_element_attribute(locator, "data-in-cart", expected))
    label = "Remove from cart" if in_cart else "Add to cart"
    assert driver.find_element(*locator).text.strip() == label


def explore_card_button(driver, title):
    """The cart button of the explore card whose title is ``title``."""
    WebDriverWait(driver, 20).until(
        EC.presence_of_element_located((By.XPATH, f'//div[@id="results"]//h3/a[normalize-space()="{title}"]'))
    )
    card = driver.find_element(
        By.XPATH, f'//div[@id="results"]//div[@class="card"][.//h3/a[normalize-space()="{title}"]]'
    )
    button = card.find_element(By.CSS_SELECTOR, "[data-cart-toggle]")
    # The card may sit below the fold (newer datasets, such as the seeded
    # Esports one, come first). Bootstrap sets "scroll-behavior: smooth" on
    # <html>, so a plain scrollIntoView (and chromedriver's own one before a
    # click) only starts an animation and the click lands where the button
    # used to be. Jump instantly and wait until the button is really on screen.
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', behavior: 'instant'});", button)
    WebDriverWait(driver, 15).until(lambda browser: button_in_viewport(browser, button))
    WebDriverWait(driver, 15).until(EC.element_to_be_clickable(button))
    return button


def button_in_viewport(driver, element):
    """Whether ``element`` is fully inside the visible part of the window."""
    return driver.execute_script(
        """
        const rect = arguments[0].getBoundingClientRect();
        return rect.top >= 0 && rect.left >= 0
            && rect.bottom <= window.innerHeight && rect.right <= window.innerWidth;
        """,
        element,
    )


def empty_cart(driver, host):
    """Remove every dataset of the current cart through the JSON endpoints."""
    driver.get(f"{host}/cart")
    driver.execute_async_script("""
        const done = arguments[arguments.length - 1];
        fetch('/cart/items')
            .then(response => response.json())
            .then(data => Promise.all(data.dataset_ids.map(id => fetch(`/cart/${id}`, {method: 'DELETE'}))))
            .then(() => done(true), () => done(false));
        """)


def log_in(driver, host):
    driver.get(f"{host}/login")
    driver.find_element(By.NAME, "email").send_keys(USER_EMAIL)
    driver.find_element(By.NAME, "password").send_keys(USER_PASSWORD)
    driver.find_element(By.ID, "submit").click()
    WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.CSS_SELECTOR, 'a[href="/logout"]')))


def test_navigation_shows_the_cart_link_and_an_empty_counter():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()
        driver.get(f"{host}/cart")

        wait_for_counter(driver, 0)
        assert driver.find_element(By.ID, "cart-link").get_attribute("href").endswith("/cart")
        assert driver.find_element(By.ID, "cart-empty").is_displayed()
        assert driver.find_elements(By.CSS_SELECTOR, "[data-cart-item]") == []
    finally:
        close_driver(driver)


def test_download_models_downloads_every_dataset_in_the_cart():
    driver = initialize_driver()
    host = get_host_for_selenium_testing()
    try:
        empty_cart(driver, host)

        for index, doi in enumerate((DATASET_DOI, DATASET_TWO_DOI), start=1):
            driver.get(f"{host}/doi/{doi}/")
            wait_for_button_state(driver, DATASET_PAGE_BUTTON, in_cart=False)
            driver.find_element(*DATASET_PAGE_BUTTON).click()
            wait_for_counter(driver, index)

        driver.get(f"{host}/cart")
        download_button = WebDriverWait(driver, 15).until(EC.element_to_be_clickable(CART_DOWNLOAD_BUTTON))
        assert "Download models" in download_button.text
        assert download_button.get_attribute("href").endswith("/cart/download")
        download_button.click()

        WebDriverWait(driver, 15).until(lambda browser: browser.get_cookie("file_download_cookie") is not None)

        download = driver.execute_async_script("""
            const done = arguments[arguments.length - 1];
            fetch('/cart/items')
                .then(response => response.json())
                .then(cart => fetch('/cart/download').then(async response => {
                    const reader = new FileReader();
                    reader.onload = () => done({
                        datasetIds: cart.dataset_ids,
                        status: response.status,
                        contentType: response.headers.get('Content-Type'),
                        contentDisposition: response.headers.get('Content-Disposition'),
                        archive: reader.result.split(',')[1]
                    });
                    reader.onerror = () => done({error: 'Could not read the downloaded archive'});
                    reader.readAsDataURL(await response.blob());
                }))
                .catch(error => done({error: String(error)}));
            """)

        assert "error" not in download
        assert download["status"] == 200
        assert download["contentType"] == "application/zip"
        assert "filename=datasets.zip" in download["contentDisposition"]
        assert len(download["datasetIds"]) == len(DATASET_FILES)

        with ZipFile(BytesIO(base64.b64decode(download["archive"]))) as archive:
            expected_files = {
                f"dataset_{dataset_id}/{filename}"
                for dataset_id, filenames in zip(download["datasetIds"], DATASET_FILES)
                for filename in filenames
            }
            assert set(archive.namelist()) == expected_files
    finally:
        try:
            empty_cart(driver, host)
        finally:
            close_driver(driver)


def test_add_from_explore_remove_from_dataset_page_and_from_the_cart_page():
    driver = initialize_driver()
    try:
        host = get_host_for_selenium_testing()

        # Explore: add the dataset from its card.
        driver.get(f"{host}/explore")
        button = explore_card_button(driver, DATASET_TITLE)
        assert button.text.strip() == "Add to cart"
        button.click()
        wait_for_counter(driver, 1)
        assert explore_card_button(driver, DATASET_TITLE).text.strip() == "Remove from cart"

        # Dataset page: it shows as already in the cart; remove it and add it back.
        driver.get(f"{host}/doi/{DATASET_DOI}/")
        wait_for_button_state(driver, DATASET_PAGE_BUTTON, in_cart=True)
        wait_for_counter(driver, 1)
        driver.find_element(*DATASET_PAGE_BUTTON).click()
        wait_for_button_state(driver, DATASET_PAGE_BUTTON, in_cart=False)
        wait_for_counter(driver, 0)
        driver.find_element(*DATASET_PAGE_BUTTON).click()
        wait_for_button_state(driver, DATASET_PAGE_BUTTON, in_cart=True)
        wait_for_counter(driver, 1)

        # Cart page: it is listed and removing it empties the cart.
        driver.find_element(By.ID, "cart-link").click()
        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.CSS_SELECTOR, "[data-cart-item]")))
        items = driver.find_elements(By.CSS_SELECTOR, "[data-cart-item]")
        assert len(items) == 1
        assert DATASET_TITLE in items[0].text
        assert driver.find_element(By.ID, "cart-summary").text.strip() == "1 dataset in your cart"

        items[0].find_element(By.CSS_SELECTOR, "[data-cart-toggle]").click()
        WebDriverWait(driver, 15).until(EC.visibility_of_element_located((By.ID, "cart-empty")))
        wait_for_counter(driver, 0)
        assert driver.find_elements(By.CSS_SELECTOR, "[data-cart-item]") == []
        assert driver.find_element(By.ID, "cart-summary").text.strip() == "0 datasets in your cart"
    finally:
        close_driver(driver)


def test_anonymous_cart_is_kept_after_logging_in():
    """The clicks happen before logging in on purpose.

    After a login with the seeded password, Chrome opens its leaked-password
    bubble and the next click on the page only dismisses it. So the test adds
    as a visitor, logs in, and from then on only reads (and cleans up through
    fetch, which the bubble does not block).
    """
    driver = initialize_driver()
    host = get_host_for_selenium_testing()
    try:
        driver.get(f"{host}/doi/{DATASET_DOI}/")
        wait_for_button_state(driver, DATASET_PAGE_BUTTON, in_cart=False)
        driver.find_element(*DATASET_PAGE_BUTTON).click()
        wait_for_counter(driver, 1)

        log_in(driver, host)

        driver.get(f"{host}/cart")
        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.CSS_SELECTOR, "[data-cart-item]")))
        items = driver.find_elements(By.CSS_SELECTOR, "[data-cart-item]")
        assert any(DATASET_TITLE in item.text for item in items)
        # The counter shows the persistent cart, which now holds the merged dataset.
        wait_for_counter(driver, len(items))
    finally:
        try:
            empty_cart(driver, host)
        finally:
            close_driver(driver)
