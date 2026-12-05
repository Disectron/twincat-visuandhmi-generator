"""TE2000 / TF2000 (TwinCAT HMI) backend.

schema    control and value-type definitions ingested from Beckhoff's own packages (source of truth)
page      page model: tolerant parser + writer in the Designer's file format
lint      schema-driven checks, calibrated on Designer-written 1.14 pages
build     spec -> page, validated against the schema (the model never writes markup by hand)
project   project-wide scan (pages, ids, regions, TE2000 version)
manifest  binding manifest extraction
"""
