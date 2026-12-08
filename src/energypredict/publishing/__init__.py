"""Public data bundle for the read-only cloud dashboard.

The bundle keeps three tiers apart:

- ``predictions``: EnergyPredict's own forecasts (no actual demand values).
- ``metrics``: error metrics aggregated over at least ``min_samples`` points.
- ``observations``: original ENTSO-E data; only published when its licence
  has been confirmed (see docs/cloud-deployment.md).
"""
