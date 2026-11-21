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
}


def run(region: str, phase: int) -> dict:
	"""Record each scenario of the phase for the region. Raise on the first failure."""
	results = {}
	for scenario in PHASE_SCENARIOS.get(int(phase), []):
		results[scenario] = record(region, scenario)
	return {"region": region, "phase": int(phase), "results": results}
