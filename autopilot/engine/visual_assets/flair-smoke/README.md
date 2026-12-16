# Flair compatibility smoke test

This isolated package checks whether the MIT-licensed [Flair](https://github.com/Pixerate/flair) vector API can supply deterministic, timestamped SVG artwork to the Violin Prince video renderer.

## What it verifies

- Loads Flair's actual `equalizer` music vector effect from the published catalogue.
- Confirms its motion definition passes Flair's own SVG validation.
- Samples the same effect at 0 ms and 250 ms; output for a repeated 250 ms sample must be byte-identical, while the two different timestamps must differ.
- Exports the effect as a standalone animated SVG with Flair's Node export API.

Run:

```bash
npm install --no-audit --no-fund
npm test
```

The package is intentionally separate from `animation2d/package.json`. It does not add Flair to the production renderer's dependency graph and does not alter publishing, scheduled slots, the private voice path, or the existing HyperFrames composition.

This is a vector/SVG smoke test, not approval of Flair's WebGL shader catalogue and not yet an end-to-end MP4/PNG capture test. Those require a separate render proof before any production integration.
