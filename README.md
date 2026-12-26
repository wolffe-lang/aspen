# aspen

`tree(1)` in [Wolf](https://github.com/wolffe-lang/wolf-lang): a recursive
directory lister that aims to match tree 2.3.2's output.

A port of [C Aspen](https://github.com/tenseleyFlow/aspen) (MIT), which
used tree 2.3.2 (GPL-2.0-or-later) as a reference. This port is
GPL-3.0-or-later.

The C implementation is pinned in `aspen.pin` and may be read and cited
by `file:line`. This port depends on wolf-std. A separate static build is
available for [PAX](https://github.com/wolffe-lang/pax).

## The oracles

- **C aspen at `aspen.pin`**: its golden suite, byte for byte against a
  tree 2.3.2 on stdout, stderr and exit status, is the oracle of record;
  where C aspen records a deviation from tree (`tests/golden/deviations.sh`
  there), the deviation is the law. The goldens are never edited.
- **`tree` 2.3.2**, the distribution's package, run as a black box, the
  backstop: the same version on an Arch Linux x86-64 host (`tree 2.3.2-1`), in
  CI's container, and from Homebrew on macOS. tree's source is never read
  directly.

In a container of its own (`ci/oracle.Containerfile`, as a non-root
user): `tools/golden` runs C aspen's golden suite as it is against this
binary; `tools/oracle` runs tree and aspen over generated fixtures
(`tests/fixtures/mkfixtures`) for every invocation in
`tests/oracle/sets.tsv`; `tools/fuzz` runs C aspen's fuzzer's random trees
over its whole flag pool; each prints `N agree / M differ / K not-yet`.
`tools/tzoracle` runs every set that prints a time under each `TZ` of
`tests/oracle/tz.tsv` (unset, empty, zone names and files, POSIX rules,
`TZDIR`, the 2026 DST edges of five zones, leap-second zones), against
tree or, with `--ref`, against another aspen build.
`tools/collation` measures what the dictionary locale's order changes.

## Status

Aspen aims to match tree 2.3.2 and C Aspen in the C and C.UTF-8 locales.
The test suites cover most of tree's option surface: the listing and its
filters (`-a -d -l -f
-x -L -R -P -I --gitignore --gitfile --ignore-case --matchdirs --prune
--info --infofile --filelimit --condense --fromfile --fromtabfile
--fflinks --noreport --charset -o`), the columns (`-q -N -Q -p -u -g -s
-h --si --du -D --timefmt -F --inodes --device --metafirst`), the sorts
(`-v -t -c -U -r --dirsfirst --filesfirst --sort`), the graphics (`-i -A
-S -n -C --compress`, `LS_COLORS`/`TREE_COLORS`/`CLICOLOR`/`NO_COLOR`), and
the formats (`-X -J -H -T --nolinks --hintro --houtro --hyperlink --scheme
--authority`), with `--opt-toggle`, `--help`, C aspen's deviations and
its own `--threads` and `--asp-diff` (two trees compared, tested against
C aspen itself: `tools/aspdiff`). What it does not do, named:

- `--acl` and `--selinux` (tree's, on linux) are refused by name, status
  2: they read a file's extended attributes, which wolf has no call for;
- names sort by byte in every locale: tree uses the locale's collation,
  so a dictionary locale such as glibc's en_US.UTF-8 orders some names
  differently (29 of C aspen's 286 golden cases, every one by order
  alone: `tools/collation`); macOS's en_US.UTF-8 collates by byte;
- a name that is not UTF-8 cannot be opened or stat'ed (wolf-lang#687);
- a leap-second time zone (a `right/` zone: tree applies its correction,
  27 seconds in 2026) is refused by name, status 2, when a time column is
  asked (`-D`, `--timefmt`): the times come from wolf-std's `std.time`,
  whose pinned release cannot apply leap seconds yet. A listing with no
  time column never reads the zone.

## Line glyphs

aspen draws tree's UTF-8 lines (`├──`, `└──`, `│`) exactly where tree
does: when the locale the environment names (`LC_ALL`, else `LC_CTYPE`,
else `LANG`) has the UTF-8 codeset and is installed where the C library
loads it from (`src/locale`; the choice is `src/lines`' `name` and
`pick`). Otherwise it draws ASCII (`|--`, `` `-- ``). `C.UTF-8` is no
exception: glibc ships it as locale data, and with
`/usr/lib/locale/C.utf8` removed tree draws ASCII under `LANG=C.UTF-8`
too. `TREE_CHARSET=UTF-8` (or `--charset UTF-8`) draws the UTF-8 lines
in any locale, and `TREE_CHARSET=ascii` the ASCII ones. PAX's login
exports no `LANG` and ships no locale data, so aspen draws ASCII there,
as tree would (wolffe-lang/pax#184); exporting `LANG=C.UTF-8` alone does
not change that while `/usr/lib/locale/C.utf8` is absent, and
`TREE_CHARSET=UTF-8` is the override meanwhile.

## Install the experimental release

Download an archive and its matching `.sha256` file from the
[release page](https://github.com/wolffe-lang/aspen/releases/tag/v0.1.0).
Choose `x86_64-unknown-linux-gnu` on a glibc Linux x86-64 system, or
`aarch64-apple-darwin` on an Apple Silicon Mac. In the download directory:

```sh
host=x86_64-unknown-linux-gnu   # or aarch64-apple-darwin
archive=aspen-0.1.0-$host.tar.gz
shasum -a 256 -c "$archive.sha256"  # or sha256sum -c "$archive.sha256"
tar -xzf "$archive"
mkdir -p "$HOME/.local/bin"
install -m 755 "aspen-0.1.0-$host/aspen" "$HOME/.local/bin/aspen"
"$HOME/.local/bin/aspen" --version
```

Stop if the checksum does not match. The executable prints `aspen v0.1.0`.
Keep the archive for `LICENSE`, `THIRD-PARTY-NOTICES` and `BUILD.json`.
The archive does not replace `tree` or include a static PAX executable.
The corresponding project source is the tagged tree, including the build
scripts and toolchain pins. The archive records the exact source commit,
compiler and notices used to build it.

## Build

The toolchain is fetched by digest (`wolf-toolchain.toml`): wolf 0.2.42,
lupin 0.1.63, wolf-std `d58f9e1c`.

```sh
tools/fetch-toolchain
tools/build --release              # target/release/aspen
tools/mkaspen target/mkaspen       # static x86-64 Linux, for PAX
tools/check-test                   # the unit tests on three lanes
tools/fetch-c-aspen                # C aspen at aspen.pin, for the oracles
tools/in-container tools/golden    # and the other harnesses, in podman or docker
```

## License

GPL-3.0-or-later (`LICENSE`), with separate training-data permission
(`LICENSE-TRAINING-DATA`). The distribution notices credit the MIT-licensed C
Aspen port input and the linked Wolf standard library and runtime. The tree
2.3.2 oracle is not part of the distribution.
