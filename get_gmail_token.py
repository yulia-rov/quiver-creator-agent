"""Run once on your computer (in Warp):  pip install google-auth-oauthlib && python get_gmail_token.py
Sign in as yulia@beachheadapps.com. Prints a refresh token -> put it into GitHub secret GMAIL_REFRESH_TOKEN.
Needs client_secret.json (OAuth client, type 'Desktop app') in the same folder."""
from google_auth_oauthlib.flow import InstalledAppFlow
flow = InstalledAppFlow.from_client_secrets_file("client_secret.json", [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.modify"])  # modify = may move bounce emails to Trash
creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
print("\nGMAIL_REFRESH_TOKEN =", creds.refresh_token)
