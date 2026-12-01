class FakenodoService:
    """Behaviour of the fictitious Zenodo.

    It does not extend ``BaseService`` because fakenodo has no model of its own:
    a table would need a migration that production would also run.
    """

    def get_all_depositions(self) -> list[dict]:
        """Return the stored depositions, like Zenodo's deposition list."""
        # Infrastructure only (#14): depositions cannot be created yet.
        return []
