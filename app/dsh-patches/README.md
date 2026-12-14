# Patched files of bundled packages

Files here replace the same path in a package that the release bundles. The release build (`packaging/tools/build_pack.py`,
the `as` item of the `dsh` component in `packaging/sources.example.json`) puts each file over the original.

| File | Replaces | Package | License |
|---|---|---|---|
| `pi-ai/transform-messages.js` | `node_modules/@earendil-works/pi-ai/dist/api/transform-messages.js` | [@earendil-works/pi-ai](https://github.com/earendil-works/pi) 0.87.1 | MIT (the package's `package.json`) |

| `dsh-llm-pi-ai/index.js` | `node_modules/@deepseek-ai/dsh-llm-pi-ai/lib/index.js` | @deepseek-ai/dsh-llm-pi-ai 0.2.0-rc.2 (bundled with dsh) | MIT (the package's `package.json` and `LICENSE`) |

Change (Sync-Strata 0.2.0, `pi-ai/transform-messages.js`): when the R setting (tail skip) is switched in the middle of a conversation,
the earlier turns are still treated as the same conversation, so the thinking does not appear in the reply. The original file has no
license header; the package is under the MIT license.

Change (Sync-Strata 0.2.1, `dsh-llm-pi-ai/index.js`): when the pictures of a request pass the provider's image budget, the oldest
ones are replaced by text in one batch of at least a quarter of the budget (the `byteQuantum` of dsh's own offload count) instead of
just enough for that request. Each replacement changes an early message, so a local engine reads the conversation again; batching
makes that rarer. One line plus a comment; the rest of the file is the bundled 0.2.0-rc.2 file.
