# Security

## Report a weakness

Please do not open an issue for it. Use GitHub's private form:
[report a vulnerability](https://github.com/duckin-alabcoat/lamplighter/security/advisories/new). Only the maintainer sees it.
Say what somebody could do with the weakness and how to see it happen, and leave out your own tokens and addresses.

The newest version is the one that gets fixes.

## What to expect of Lamplighter

- **It has no password.** Anyone on the home network can open its pages and change the lights. That is by design, and it is
  why the pages must never be on the internet. In Home Assistant, only people signed in there can open them.
- It refuses requests that another website makes a browser send, and names it was not told about.
- It sends nothing to the internet.
- A Home Assistant token is kept in a file that only the program's own user can read. It is never shown again or logged.
