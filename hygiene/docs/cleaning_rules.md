# Cleaning rules

Each cell is processed by a *resolver* chosen based on the field kind. The resolvers perform the following steps (in order):

1. **All kinds** – trim whitespace, normalize Unicode, repair mojibake. Empty strings become `null`; common unknown tokens (`NA`, `N/A`, `.`, `#N/B`, …) also become `null`. Sentinels and placeholders are turned into `null` as described in the field registry.
2. **binary** – coerce to `0`/`1`. Accepts variations such as yes/no, true/false, y/n, 1.0, etc., plus synonyms from the registry. Anything else is quarantined.
3. **bool_text** – coerce to the strings `True` or `False`.
4. **year / age / count** –
   - Convert float‑formatted integers to plain integers.
   - Excel serial numbers and full dates in year fields are converted to a year.
   - Out‑of‑range values, a year in an age/count field, decimals and free‑text are quarantined.
   - The token `no` or `none` in a count field becomes `0`.
   - Two‑digit year of birth is expanded only when `CFG.two_digit_yob_to_19xx` is `True`.
5. **category / group_key** – perform a year check, then apply the synonym mapping or merge variant labels. Multi‑value cells separated by `;`, `|`, or `,` are flagged (but not altered).
6. **identifier, free_text, pipeline_text, derived** – only whitespace trimming is applied; `derived` fields are passed through untouched.

The function returns a tuple **(new_value, rule, action)** where `action` can be one of:
- `ok` – no change required
- `normalize` – minor cleaning (e.g., case or spacing)
- `convert` – type conversion (e.g., string to integer)
- `null` – value replaced with a null placeholder
- `quarantine` – value flagged as problematic and left unchanged
- `flag` – a quality‑control flag is recorded without altering the cell

All scripts call `Run.build()`, which runs the full cleaning pipeline and then applies cross‑field checks (see the *Cross‑field checks* page).
