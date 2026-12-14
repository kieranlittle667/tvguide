# Development

Use Python 3.14. On Windows:

```powershell
python -m venv work/venv
./work/venv/Scripts/python.exe -m pip install -r requirements.txt
./work/venv/Scripts/python.exe -m unittest discover -s tests -v
./work/venv/Scripts/python.exe -m tvguide demo
$env:GUIDE_DATABASE = 'work/demo.sqlite'
./work/venv/Scripts/python.exe -m tvguide serve --port 8787
```

Open http://127.0.0.1:8787. This server binds to loopback and is for local development. Gunicorn is used in Docker on Linux.

The demo contains original fictional channels and programmes. It exists to exercise filters, date boundaries and accessibility, not to demonstrate actual regional coverage.

The app has no frontend build step or runtime JavaScript dependency. The browser-test tools are development tools only. Runtime dependencies are pinned in requirements.txt.

To run the browser suite, run npm ci, then npx playwright install chromium, start the demo preview and run npm run test:browser. Alternatively set CHROME_PATH to an installed Chrome executable. GUIDE_TEST_URL defaults to http://127.0.0.1:8787. These tools are not included in the Docker runtime.
