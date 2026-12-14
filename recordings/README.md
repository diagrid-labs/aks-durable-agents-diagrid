# Fallback recordings

If you are running these demos in front of people, record them first. Live
infrastructure fails in ways you cannot fix while anyone is watching, and
[running-the-demos.md](../docs/running-the-demos.md) makes a recording the
fallback of last resort for each one.

One file per demo, named so you can find it under pressure:

- `demo-1-kill-and-drain.mp4`
- `demo-2-scale-with-keda.mp4`
- `demo-3-audit-trail.mp4`

Record the terminal panes as they will be on the day, at the font size they
will be on the day. A recording that looks different from the live version is
worse than none: people notice the switch.

Keep them out of git — they are large and this repo is public. `.gitignore`
excludes everything here but this file.
