# x-reset

A free, open-source, API-free Python CLI tool to wipe an X (Twitter) account back to a clean slate while keeping your username and account age.

## Features

- **Posts, Replies & Reposts**: Deletes your posts and replies, and undoes reposts.
- **Likes**: Unlikes all liked posts.
- **Bookmarks**: Clears all saved bookmarks.
- **Following**: Mass-unfollows every account you follow.
- **Followers**: Soft-removes followers without blocking them.
- **Zero API Cost**: Automates your own logged-in Chromium browser via Playwright. No paid X API keys, no passwords stored.
- **Rate-Limit Aware**: Uses randomized human-like delays, periodic cooldowns, and automatic toast detection.
- **EN / FR UI Support**: Works with both English and French X interfaces.

## Requirements

- Python 3.9+
- Playwright (`chromium`)

## Installation

```bash
git clone https://github.com/makingapp99/x-reset.git
cd x-reset
pip install -r requirements.txt
playwright install chromium
```

## Usage

Wipe everything:

```bash
python x_reset.py --user your_handle --all
```

Or run specific modules only:

```bash
python x_reset.py --user your_handle --posts --replies --likes
```

### CLI Options

| Flag | Description |
| --- | --- |
| `--user` | Your X handle (with or without `@`) — required |
| `--all` | Run all cleanup modules |
| `--posts` | Delete posts and undo reposts |
| `--replies` | Delete replies |
| `--likes` | Remove all likes |
| `--bookmarks` | Clear all bookmarks |
| `--following` | Unfollow all accounts |
| `--followers` | Remove all followers |
| `--profile-dir` | Custom persistent browser profile path |
| `--headless` | Run headless (not recommended) |

A Chromium window will open at `x.com/login`. Log in manually, then press `Enter` in your terminal to start. Press `Ctrl+C` at any time for a clean stop.

## Disclaimer

- **Irreversible**: Deleted posts and removed followers cannot be restored. Download your X data archive first (`Settings > Your account > Download an archive of your data`).
- **Rate Limits & ToS**: Browser automation may trigger temporary rate limits or violate X's Terms of Service. Use on your own account at your own risk.
- **UI Changes**: X frequently updates its web UI. If a selector breaks, open an issue or PR.
- **Scope**: Direct Messages, Lists, muted/blocked accounts, bio, and profile images are not modified.

## License

MIT
