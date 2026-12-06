// Add/remove buttons of the cart and the counter of the navigation bar.
//
// The asset registry serves this file on every page, so it only wires one
// delegated click listener and exposes cart_button_html() for the pages that
// render their cards on the client (explore). A button is any element with
// data-cart-toggle and data-dataset-id; data-in-cart holds its state.

const cartState = {
    ids: null,

    // IDs of the datasets in the cart, read once from the counter that the
    // base template renders with the server-side state.
    datasetIds() {
        if (this.ids === null) {
            const counter = document.getElementById('cart-count');
            const initial = counter ? JSON.parse(counter.dataset.datasetIds || '[]') : [];
            this.ids = new Set(initial);
        }
        return this.ids;
    },

    contains(datasetId) {
        return this.datasetIds().has(Number(datasetId));
    },
};

function cart_button_label(inCart) {
    return inCart ? 'Remove from cart' : 'Add to cart';
}

function cart_button_html(datasetId) {
    const inCart = cartState.contains(datasetId);
    const style = inCart ? 'btn-outline-danger' : 'btn-outline-success';
    return `<button type="button" class="btn ${style} btn-sm" style="border-radius: 5px;"
                    data-cart-toggle data-dataset-id="${Number(datasetId)}" data-in-cart="${inCart}">
                ${cart_button_label(inCart)}
            </button>`;
}

function render_cart_button(button, inCart) {
    button.dataset.inCart = String(inCart);
    button.classList.toggle('btn-outline-danger', inCart);
    button.classList.toggle('btn-outline-success', !inCart);
    button.textContent = cart_button_label(inCart);
}

function render_cart_count(count) {
    const counter = document.getElementById('cart-count');
    if (counter) {
        counter.textContent = count;
    }
}

function render_cart_page(datasetId, inCart) {
    // On /cart a removed dataset leaves the list.
    const item = document.querySelector(`[data-cart-item="${datasetId}"]`);
    if (!item || inCart) return;
    item.remove();
    const remaining = document.querySelectorAll('[data-cart-item]').length;
    const summary = document.getElementById('cart-summary');
    if (summary) {
        summary.textContent = `${remaining} ${remaining === 1 ? 'dataset' : 'datasets'} in your cart`;
    }
    const empty = document.getElementById('cart-empty');
    if (empty && remaining === 0) {
        empty.style.display = 'block';
    }
}

function toggle_cart(button) {
    const datasetId = Number(button.dataset.datasetId);
    const inCart = button.dataset.inCart === 'true';
    button.disabled = true;

    fetch(`/cart/${datasetId}`, {method: inCart ? 'DELETE' : 'POST'})
        .then(response => {
            if (!response.ok) {
                throw new Error(`Cart request failed with status ${response.status}`);
            }
            return response.json();
        })
        .then(data => {
            if (data.in_cart) {
                cartState.datasetIds().add(datasetId);
            } else {
                cartState.datasetIds().delete(datasetId);
            }
            document.querySelectorAll(`[data-cart-toggle][data-dataset-id="${datasetId}"]`)
                .forEach(other => render_cart_button(other, data.in_cart));
            render_cart_count(data.count);
            render_cart_page(datasetId, data.in_cart);
        })
        .catch(error => console.error(error))
        .finally(() => {
            button.disabled = false;
        });
}

document.addEventListener('click', event => {
    const button = event.target.closest('[data-cart-toggle]');
    if (button) {
        event.preventDefault();
        toggle_cart(button);
    }
});
