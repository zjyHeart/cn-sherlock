import sys

if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.reconfigure(encoding="utf-8")

    from cnsherlock.cli import app

    app(args=sys.argv[1:] or ["web"])
