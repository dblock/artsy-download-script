# Download High-Resolution Images from Artsy.net

[![Test](https://github.com/dblock/artsy-download-script/actions/workflows/test.yml/badge.svg)](https://github.com/dblock/artsy-download-script/actions/workflows/test.yml)
[![Lint](https://github.com/dblock/artsy-download-script/actions/workflows/lint.yml/badge.svg)](https://github.com/dblock/artsy-download-script/actions/workflows/lint.yml)

A command-line tool that downloads full-size images of an artwork from [artsy.net](https://www.artsy.net). It looks up the artwork's zoomable images with the Artsy GraphQL API, then downloads and stitches together their highest-resolution tiles.

## Installation

Requires Python 3.11 or newer.

```sh
make env
```

## Usage

Pass the URL of any artwork, such as [this one](https://www.artsy.net/artwork/johannes-vermeer-view-of-delft-netherlands-after-the-fire).

```sh
make download URL=https://www.artsy.net/artwork/johannes-vermeer-view-of-delft-netherlands-after-the-fire
```

Images are saved to the current directory as `<artwork>.<image>.<format>`, for example `johannes-vermeer-view-of-delft-netherlands-after-the-fire.0.jpg`. Run `env/bin/python download.py --help` for options, such as `--output-dir`. Without a URL, the script prompts for one.

## Image Copyright

Artsy does not permit downloading of all images. See Artsy's [Terms of Use](https://www.artsy.net/terms) for which images may be downloaded and how they may be used.

## Contributing

Run the tests and lint before opening a pull request.

```sh
make test
make lint
```

Tests fake the network. To also download a real artwork from artsy.net, run `ARTSY_LIVE=1 make test`.
