"""Labelled variants of the frozen systems, kept outside the frozen paths (provenance.FROZEN_PATHS).

A variant never changes the code or prompts of the three compared systems. It is switched on only by its own entry
point, and it records itself in the run's meta. The default code paths (clinforma.run, experiments/evaluate.py, the
demo) never import this package.
"""
