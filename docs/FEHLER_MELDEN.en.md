# Report a bug

[Deutsch](FEHLER_MELDEN.md)

## Where

On the GitHub page of Visbox: tab “Issues”, button
[“New issue”](../../../issues/new/choose). Choose “Report a bug” there. For an idea there is
“Wish or suggestion”. You need a GitHub account, and everything you write is public.

Do not report a **security vulnerability** there. Use the private channel instead:
[`SECURITY.md`](../SECURITY.md) (German).

## What to include

1. What you expected and what happened instead, with the message word for word.
2. The steps that lead to the bug, as few as possible.
3. Operating system and graphics card.
4. The version: `visbox --version`
5. The self-test. It starts nothing and says what is missing, in German. This line (Linux,
   macOS) replaces your home directory with `~` and your user name in other paths:

   ```
   visbox --selbsttest | sed "s#$HOME#~#g; s#/$(id -un)#/<user>#g"
   ```

   On Windows: `visbox --selbsttest`, and replace the user name with `<user>` by hand.

## What to leave out

- No paths containing a user name. Copy only the output, not the command line (it shows your
  user and computer name), and read it through before you submit it.
- No real project data: no models, plans or images from commissions, no names of offices,
  clients or projects, not in file names or screenshots either.
