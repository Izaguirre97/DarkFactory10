# mandates_src

`_shared.md` is the common "Band rules" block. It is appended to the end of each seat file in `fabrica/mandates/`.
To change the shared block, edit this file and resync the four mandates (everything from `## Band rules` to the end of the file): `./sync` does it, `./sync --check` only reports.
`./test_mandates.sh` checks the four files: shared block in sync, word cap (4,250), roles instead of commands and paths, and the lint (`LINT=...`, `VOCABS="a/vocabulary.json b/vocabulary.json"`).
`setup/new-run` copies this folder into the product repository (next to `mandates/`, so `sync` works there too) and refuses to start when the four files are out of sync. The shipped Seats line holds the placeholder `@OWNER/df-SEAT`, which `new-run` refuses: run `./sync --owner HANDLE` (your room account) BEFORE `new-run`; the seats and the message tool read the handles from the product's `mandates/`.
The seats' model is one setting: the file `model` here (one line). `./sync --model ID` writes it and the `Model:` line of the four mandates; `./sync --check` fails when a mandate names another. The operator's scripts (`STANDUP.md` section 2, `seatcheck`) read the model from the mandates' first lines, so nothing else names it. Change it before `new-run`; in a product repository, change it there and commit.
