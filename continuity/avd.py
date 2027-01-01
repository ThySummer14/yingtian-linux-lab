"""Shared provenance and result checks for the two emulator-only experiments."""

from deploy.common import file_sha, require


def fingerprint(directory, names):
    return {name: file_sha(directory / name) for name in names}


def pages_for(args):
    if args.sources:
        return (4096, 16384) if args.image_16k else (4096,)
    return (4096,) if args.only_4k else (4096, 16384)


def check_arguments(parser, args):
    if args.sources:
        if args.verify or args.only_4k:
            parser.error("--verify and --only-4k are offline options")
    elif args.image_16k or args.output:
        parser.error("--image-16k and --output require --sources")
    elif args.only_4k and not args.verify:
        parser.error("--only-4k requires an explicit --verify FILE")


def check_info(info, page):
    require(
        info["api"] == "37.2" and info["page_bytes"] == page and info["abi"] == "arm64-v8a",
        "wrong emulator image",
    )
