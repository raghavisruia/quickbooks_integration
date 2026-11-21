"""Region modules (SPEC 7.6). Phase 2 selects the module name. Phase 8 adds the modules."""

REGION_BY_COUNTRY = {"US": "US", "GB": "GB", "CA": "CA", "AU": "AU"}
GENERIC = "Generic"


def select_region_module(country: str | None) -> str:
	"""The region module for a QBO CompanyInfo.Country value. Unknown countries use Generic."""
	return REGION_BY_COUNTRY.get((country or "").strip().upper(), GENERIC)
