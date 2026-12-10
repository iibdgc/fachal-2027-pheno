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

## Field‑specific hooks

The cleaning engine now supports a **field‑hooks registry**.  A hook is a function that returns a custom resolver (and optional clustering rows) for a particular column.  Hooks are looked up by the column name before the generic resolver selection.  This makes it easy to add bespoke cleaning rules without affecting other fields.

### `dis_behavior` hook



The `dis_behavior` field now has several extra syntactic rules applied after the standard *category* cleaning:

1. **Trim trailing periods** – any period at the end of the string is removed.
2. **Case enforcement** – letters **A**, **B**, **L** are forced to upper‑case; the letter **p** is forced to lower‑case.
3. **Comma to space** – commas are replaced by a single space, turning comma‑delimited values into space‑delimited ones.
4. **Space before letters** – any occurrence of **A**, **B**, **L**, or **p** that is not at the start of the string is preceded by a space.
5. **Semicolon cleanup** – periods and spaces that precede a semicolon are trimmed, and a single space is ensured after each semicolon.
6. **Plus‑sign spacing** – a space is inserted before a plus sign that follows a digit (e.g., `"12+"` becomes `"12 +"`).

When one of these rules changes a value the reported rule name is `dis_behavior_syntax` with action `normalize`.

To add future field‑specific logic, simply add an entry to the `FIELD_HOOKS` dictionary in `cleaning.py`.

### `race_other` hook

The `race_other` field is cleaned with a focused, syntax‑only routine:

1. Collapse whitespace.
2. Convert decimal or percent weights to simple fractions (`0.5` → `1/2`, `25%` → `1/4`).
3. Split on `, ; : / &` or the word `and`.
4. Move any fraction to the front of its component.
5. Apply per‑token synonym mappings from `rules/value_synonyms.csv`.
6. Sort components by fraction (largest first) then alphabetically.
7. No validation of fraction totals – rows may contain any mix of weighted and unweighted descriptors.
8. Return a Title‑cased, comma‑space‑joined string.


