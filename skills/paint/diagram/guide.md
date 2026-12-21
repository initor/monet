# System diagrams

Deliver one self-contained HTML diagram by default. Keep the editable JSON beside it. For a README, a static figure or a diagram inside a larger report, build the SVG instead. Use the requested format when specified.

## Trace the system

1. Identify the question and the boundary. Follow the actual entry point through code, configuration, traces or the supplied design. Distinguish deployed behavior, a proposed change and an illustrative example in the title or surrounding copy.
2. List the named components and the directed links the evidence supports. Label each arrow with the operation, payload or condition. Include the return path, queue handoff, rejection or retry when it matters. Leave out unsupported hops and disclose gaps.
3. Choose `architecture` for topology or a request path. Arrange components from caller to destination. Calls and asynchronous work run above the row, responses and failures below. Use `sequence` when timing or order matters. Each edge becomes one numbered message from top to bottom. The spacing shows order only.
4. Keep the view focused. For a dense graph, order neighbors together, shorten labels and keep only the components needed to answer the question. Preserve exact identifiers where they matter.

## Build from JSON

Start from the closest example. Both show a fictional report export. Replace their data with the verified system. Write a new JSON file outside the plugin.

| Field | Value |
|---|---|
| `title` | A short description of the path or behavior |
| `kind` | `architecture` or `sequence` |
| `nodes` | Nonempty array in left-to-right order. Each node has a unique string `id`, a visible `label` and an optional `role` such as a service boundary. |
| `edges` | Nonempty array. Each edge has `from` and `to` node IDs, a visible `label` and an optional `kind`. For a sequence, use chronological order. |

Use single-line text. An edge defaults to `request`. Set `kind` to `response` for a reply, `async` for a handoff or `failure` for an error branch. Give the failure a specific label such as `503 Unavailable`. Cycles, repeat calls and self-calls are valid. The renderer preserves the links you provide.

Run with Node 22 or newer, without a package install. Use a fresh output path. The builder refuses existing files and symlinks. For example, from an empty output directory these commands render the bundled examples.

```sh
node "${CLAUDE_SKILL_DIR}/diagram/build.mjs" "${CLAUDE_SKILL_DIR}/diagram/examples/architecture.json" export.html
node "${CLAUDE_SKILL_DIR}/diagram/build.mjs" "${CLAUDE_SKILL_DIR}/diagram/examples/sequence.json" retry.svg
```

For your diagram, pass the new JSON path and the desired `.html` or `.svg` path. HTML embeds the same static SVG and adds controls. To include the SVG in a self-contained report, embed its bytes as an SVG data URL in an image with descriptive alt text. This keeps its styles and marker IDs local to that figure. For a small preview, link the image to the full-size SVG and describe the path in its alt text.

## Check the result

- Compare every arrow's endpoints and label with the source. Verify the event order, failure branch and loop direction. Check the legend, crossings and label spacing in the rendered figure.
- Inspect the HTML in a browser at desktop and phone widths. On narrow screens the HTML diagram scrolls horizontally inside its frame. Select a node by clicking it or using its keyboard button. Confirm only connected links stay highlighted. Choose **All** or press Escape to reset. Open **Read as text** and check that the same path is available without interaction.
- A static SVG needs no script. Check its title and description and inspect it at the intended display size. Rebuild after any correction. Report the output paths, what you verified and any remaining uncertainty.
