# BookBridge store release

This directory contains the storefront deployed to PythonAnywhere on 7 December 2026. The project root holds the earlier course prototype. [Open the store](https://ceg6657.pythonanywhere.com/) · [Launch and acceptance record](../docs/store-launch-2026-12-07.md)

## Run the release tests

From this directory, use Python 3.12 and a virtual environment. The tests create their own temporary databases and staff account.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

## PythonAnywhere deployment

Place this directory at `~/bookbridge-store`. From that directory run `python3.12 -m pip install --target runtime -r requirements.txt` to install the dependencies for the web worker. The original deployment uses the versions listed in this directory.

`prepare.py` reads the owner's existing private staff registry at `~/.bookbridge-public/staff-users.json`. The registry is a JSON object mapping staff usernames to Werkzeug password hashes. Once the registry contains the `owner` account, run `python3.12 prepare.py`, use `pythonanywhere_wsgi.py` as the web app's WSGI configuration and reload the app. The host retains its private database and session key in `~/.bookbridge-store/`.

At first startup the release loads the store's 1,000 catalogue entries with zero confirmed stock. Staff record the copies actually received before marking an order ready. [门店操作说明](上线说明.txt)
