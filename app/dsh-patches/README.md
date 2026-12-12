# Patched files of bundled packages

Files here replace the same path in a package that the release bundles. The release build (`packaging/tools/build_pack.py`,
the `as` item of the `dsh` component in `packaging/sources.example.json`) puts each file over the original.

| File | Replaces | Package | License |
|---|---|---|---|
| `pi-ai/transform-messages.js` | `node_modules/@earendil-works/pi-ai/dist/api/transform-messages.js` | [@earendil-works/pi-ai](https://github.com/earendil-works/pi) 0.87.1 | MIT (the package's `package.json`) |

Change (Sync-Strata 0.2.0): when the R setting (tail skip) is switched in the middle of a conversation, the earlier turns
are still treated as the same conversation, so the thinking does not appear in the reply. The original file has no license
header; the package is under the MIT license.
