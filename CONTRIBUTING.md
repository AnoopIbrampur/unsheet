# Contributing

Use Python 3.11+ and Node.js 22 for the optional browser tests and JavaScript syntax checks.

1. Run `make setup`, then `make dev`.
2. Check the affected path in the browser with synthetic files.
3. Run `make lint` and `make test`.
4. Regenerate example files with `make demo` when changing the fixture builders. Keep independently computed expectations independent of the engine.

A transformation change should cover valid configuration, invalid inputs, and standalone Python parity. Keep error messages actionable and avoid placing cell contents in logs. Keep uploaded files, recordings, SQLite databases, and credentials out of commits.

## Browser checks

```sh
npm ci --prefix tests/browser
npx --prefix tests/browser playwright install chromium
npm test --prefix tests/browser
```

Set `UNSHEET_CHROME_PATH` to use an installed browser. Pass `-- --screenshots` to the test command to refresh the screenshots. To regenerate the synthetic recording, run `node tests/browser/record-demo.cjs` after installing the browser dependencies. The recorder renders a synthetic spreadsheet in a canvas and captures that canvas only.
