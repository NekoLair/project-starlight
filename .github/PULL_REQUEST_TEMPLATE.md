## Summary

- What does this PR fix or improve?
- Related issue (if any): `#`

## Checklist

- [ ] No copyrighted game assets (`.pak`, `.sig`, `.uasset`, `.uexp`, `.locres`, `extracted/`, `build/`) are included.
- [ ] All placeholders (`{0}`, `%s`) and UE4 RichText tags (`<col_sys>`, `</>`) are preserved on single lines.
- [ ] Edited strings follow `docs/TRANSLATION_GUIDE.md` and UI line-length budgets.
- [ ] Ran `python -m unittest discover -s tests -v` (all tests pass).
- [ ] Ran `python -m imas_ss_tl validate --strict --check-glossary` on all modified catalog directories (`0` errors, `0` warnings).
