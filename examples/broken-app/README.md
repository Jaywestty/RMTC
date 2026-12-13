# Broken sample app

A tiny web app whose README forgets a required step, used to test README Truth Checker.

## Setup

1. Install the dependencies:

   ```bash
   pip install -r requirements.txt
   ```

2. Start the server:

   ```bash
   python app.py
   ```

3. Open <http://127.0.0.1:8000/>.

The app actually needs `DATABASE_URL`, but this README never says so - that is the bug
the tool should find.
