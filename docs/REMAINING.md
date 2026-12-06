# What remains on `next`

The examples, the guides and the docs are done and checked (`docs/build_guide.py --check`). Where
the build differs from the design is recorded in docs/VERBS.md, "As built". Delete this file when
the list is empty.

- [ ] Retake the pictures: build the examples in your home (`examples/trip.sh ~/hive-trip`,
      `examples/dev.sh ~/acme`, `examples/hive-by-hive.sh ~/hive-by-hive`), then
      `python3 docs/build_guide.py --screenshots`. The ones in docs/img show the old browser view.
- [ ] Not built yet (VERBS.md, "As built"): reads recorded, "used by" a folder, the
      quoted-values check
- [ ] Existing hives written before the vocabulary keep working (`Link` and `Place` files read);
      a one-off script can rewrite them (topic pages, URLs nothing rests on), outside Hive.
- [ ] Internal names still say place (`hive/model/places.py`, `--json`'s `place` field).
