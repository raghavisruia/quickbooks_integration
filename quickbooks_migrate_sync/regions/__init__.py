"""Region modules (SPEC 7.6, D32): US, GB, CA, AU, and Generic for each other country."""

REGION_BY_COUNTRY = {"US": "US", "GB": "GB", "CA": "CA", "AU": "AU"}
GENERIC = "Generic"


def select_region_module(country: str | None) -> str:
	"""The region module for a QBO CompanyInfo.Country value. Unknown countries use Generic."""
	return REGION_BY_COUNTRY.get((country or "").strip().upper(), GENERIC)


def module_of(code: str | None):
	"""The Region of a module name. The modules are imported here, at first use."""
	from quickbooks_migrate_sync.regions import au, ca, gb, generic, us

	modules = {m.MODULE.code: m.MODULE for m in (us, gb, ca, au, generic)}
	return modules.get(code or "") or modules[GENERIC]
