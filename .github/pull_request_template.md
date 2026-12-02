# Pull request

## Summary

Describe the change in one or two sentences.

## Changes

1. Add the first change here.

## Testing

1. Run `python -m unittest discover -s tests -v`. All tests must pass.
2. Run the demo bundle with `--offline`. Add the command and the result.
3. Run `examples/files/ride_a.gpx` against `ride_b.gpx` with `--dump`.
4. Add the checks for a layout change here.

The `test` check runs the same command, plus the smoke test, on every pull
request.

## Security

Do not report a security problem in this pull request or in a public issue. Read
[SECURITY.md](SECURITY.md).

## Related issue

Add the issue number, or write "None".

## Review

1. One approval is needed.
2. The `test` check must pass.
3. Resolve each review thread.
4. The repository owner can bypass these rules.
