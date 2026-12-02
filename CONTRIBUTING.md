# Contributing

Thank you for your help. This project is small. Keep each change focused.

## Before you start

1. Install the dependencies. See [README.md](README.md).
2. Use gpx_overlay 0.3.0 or later. The TCX tests need it.
3. Install `fitparse` to run the FIT tests.
4. Check that FFmpeg has the `libx264` encoder. The other codecs need
   `libx265`, `libvpx-vp9`, or `prores_ks`.
5. Open an issue before you start a large change.

## Run the tests

Run the automatic tests:

```bash
python -m unittest discover -s tests -v
```

The tests use `examples/files`. Most data is synthetic. The two FIT files from
2025 and 2026 are real recordings. The tests need no network. The video test
needs FFmpeg with `libx264`. The FIT tests need `fitparse`. The TCX tests need
gpx_overlay 0.3.0 or later.

## Run the example commands

Check the parsed summary:

```bash
python fitcompare_video.py examples/files/ride_a.gpx \
    examples/files/ride_b.gpx --dump
python fitcompare_video.py examples/files/2025-09-13_20373014192.fit \
    examples/files/2026-09-12_24334158539.fit --dump
python fitcompare_video.py examples/files/ride_a.gpx \
    examples/files/ride_b.gpx examples/files/ride_c.gpx \
    examples/files/ride_d.gpx --dump
```

Render one preview frame to check the layout:

```bash
python fitcompare_video.py examples/files/ride_a.gpx \
    examples/files/ride_b.gpx --preview 300 \
    --preview-out /tmp/files-preview.png
```

Render a short video:

```bash
python fitcompare_video.py examples/files/ride_a.gpx \
    examples/files/ride_b.gpx --background black --codec h264 \
    --width 640 --height 360 --fps 10 --clip-length 3 \
    --output /tmp/files.mp4
```

Check the match. The common part of the two GPX files must be near 3.4 km. The
common part of the four GPX files must be near 3.4 km. The common part of the
two FIT files must be near 10.2 km. Check the messages in the terminal. Check
that the output files exist.

The `docs/example-files.png` file is a grey layout check. The
`docs/example-real.jpg`, `docs/example-four.jpg`, and
`docs/example-real-files.jpg` files use the free photos in
`examples/backgrounds`. Regenerate all images only after an intended visual
change:

```bash
python examples/make_examples.py
```

Do not change the files in `examples/files` by hand. The GPX files and
`demo.fit` are generated. Change `examples/make_examples.py`, then run it. The
two dated FIT files are real recordings. Do not change them.

## Add a test

1. Put the test in `tests/test_fitcompare_video.py`.
2. Use `unittest`.
3. Do not use the network. Use a temporary folder or the example files.
4. Run the full test set after the change.

## Make a pull request

1. Fork the repository and create a branch.
2. Make your change.
3. Run the automatic tests and the preview command.
4. Fill in the pull request template. Say which tests you ran and the result.
5. Wait for the `test` check. It must pass before merge.

The repository owner can push directly to `main`. Other contributors use a pull
request.

## Review

1. A pull request needs one approval.
2. The `test` check must pass. It covers the automatic tests and the smoke test.
3. Resolve each review thread.
4. The repository owner can bypass these rules.

## Security

Do not open a public issue for a security problem. Read
[SECURITY.md](SECURITY.md).

## Style

1. Use short sentences in text.
2. Keep the code style of `fitcompare_video.py`.
3. Do not add a dependency unless the change needs it.
4. Update `README.md` when you change an option or the output.
5. Keep the shared CLI path in the core. The functions `validate_args`,
   `configure_style`, `print_race`, `print_dump`, `file_output_bases`, and
   `render_race` are public for wrappers. Do not copy them into a wrapper.
