# Release notes

The GitHub Release of tag `vX.Y.Z` uses `release-notes/vX.Y.Z.md` when it exists
(Italian, French, Québec French, English at the end). Otherwise it uses only the
`## X.Y.Z` section of `CHANGELOG.md`, never the whole file.
`install.md` is appended to both, with `VERSION` replaced by the version number.

Fix the notes of a release that is already out:

    gh release edit vX.Y.Z --notes-file <(tools/release_notes.sh vX.Y.Z)
