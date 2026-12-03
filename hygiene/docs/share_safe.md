# Share‑safe mode

When `CFG.share_safe` is **True** (the default), the pipeline masks low‑frequency information to protect participant privacy:

* Counts `< CFG.k_share` are displayed as `<5`.
* Percentages derived from such small counts are left blank.
* Fields flagged `hide_values` in `field_registry.csv` never list their levels in the data dictionary or controlled vocabularies.
* Source and batch names are omitted from reports.
* Rare levels are dropped from the data dictionary and controlled vocabularies.

Setting `share_safe = False` disables all of the above masking and is intended for internal analysis only.
