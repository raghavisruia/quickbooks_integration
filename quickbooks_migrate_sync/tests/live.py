"""Live check against the sandbox for one region and one phase.

Command:
  bench --site quickbooks.localhost execute quickbooks_migrate_sync.tests.live.run \
      --kwargs "{'region': 'US', 'phase': 1}"
"""

from quickbooks_migrate_sync.tests.record import run as record

PHASE_SCENARIOS = {
	1: ["company_info"],
	2: ["company", "masters"],
	3: ["company", "masters"],
	4: ["company", "masters", "opening"],
	5: ["company", "masters", "opening", "history"],
	6: ["company", "masters", "opening", "history", "cdc_recent"],
	7: ["company", "masters", "opening", "history", "cdc_recent", "outbound", "two_way"],
	8: ["company", "masters", "opening", "history", "cdc_recent", "outbound", "two_way", "outbound_region"],
	9: ["company", "masters", "opening", "history", "cdc_recent", "outbound", "two_way", "outbound_region"],
	10: ["company", "masters", "opening", "history", "cdc_recent", "outbound", "two_way", "outbound_region"],
}


# The live write checks use the records of the US sandbox (SPEC 13: the US comes first in phases 2
# to 7). Phase 8 adds the other regions.
US_ONLY = ("outbound", "two_way")
# The live write check of the other regions (phase 8).
NOT_US = ("outbound_region",)


def run(region: str, phase: int) -> dict:
	"""Record each scenario of the phase for the region. Raise on the first failure."""
	results = {}
	for scenario in PHASE_SCENARIOS.get(int(phase), []):
		if scenario in US_ONLY and region != "US":
			continue
		if scenario in NOT_US and region == "US":
			continue
		results[scenario] = record(region, scenario)
	return {"region": region, "phase": int(phase), "results": results}
