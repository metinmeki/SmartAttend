import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    # Debug mode lets a visitor run code on this computer, so it is off by default and,
    # when turned on (FLASK_DEBUG=1), the site is only reachable from this computer.
    debug = os.environ.get("FLASK_DEBUG") == "1"
    host = "127.0.0.1" if debug else "0.0.0.0"
    # 5001 because macOS AirPlay often uses 5000
    app.run(host=host, port=int(os.environ.get("PORT", 5001)), debug=debug)
