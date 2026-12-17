import sys

from cnsherlock.cli import app

if __name__ == "__main__":
    app(args=sys.argv[1:] or ["web"])
