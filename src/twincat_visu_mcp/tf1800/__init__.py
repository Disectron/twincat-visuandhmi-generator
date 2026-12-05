"""TF1800 (TwinCAT 3 PLC HMI / Visualization, .TcVIS) backend.

Read-only for now: tcvis.py reads element types, names, texts, variable expressions and colours, searches
them and diffs two files. Writing .TcVIS files waits for a property map (which numeric member id is which
property); tcvis.diff() is the tool to build that map from visualisations saved in TcXaeShell.

Tools are named tf1800_* so they sit next to the te2000_* tools.
"""
