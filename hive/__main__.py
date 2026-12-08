"""`python -m hive`."""

import sys

if sys.argv[1:2] == ["merge-driver"]:  # git runs it for every file it merges: no more than it needs
    from hive.core.merge import main as merge_main

    raise SystemExit(merge_main(sys.argv[2:]))

from hive.cli.main import main  # noqa: E402

raise SystemExit(main())
