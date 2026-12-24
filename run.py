"""Start the website with:  python run.py   then open http://127.0.0.1:5000

To let other devices on the same Wi-Fi open it:  python run.py --lan
To start again with fresh demo data, stop the program and delete the "data" folder.
"""
import socket
import sys

from web.app import DATA_FOLDER, create_app
from web.demo import create_demo


def local_ip():
    """Find this computer's address on the local network. No data is actually sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 80))
            return probe.getsockname()[0]
        except OSError:
            return "127.0.0.1"


if __name__ == "__main__":
    lan = "--lan" in sys.argv
    if not DATA_FOLDER.exists():
        print("First start: creating the demo companies and tenders. Please wait.")
        create_demo(DATA_FOLDER)
    if lan:
        print(f"Other devices on this network can open:  http://{local_ip()}:5000")
    create_app().run(host="0.0.0.0" if lan else "127.0.0.1", port=5000)
