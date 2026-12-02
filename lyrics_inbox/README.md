# lyrics_inbox

Drop one `.txt` file per song here for the unattended daily routine
(`pipeline/daily_run.py`). Everything in this folder except this README and the
sample is gitignored, so your lyrics never get committed.

Format: the first line is a header, the rest are the lyrics in sung order,
with every repeat written out.

```
# Song title | Artist | optional YouTube URL
[Verse]
first sung line
second sung line

[Chorus]
...
```

If the URL is blank, the routine searches YouTube for `title artist` and takes
the first hit. Finished files are moved to `lyrics_inbox/done/`.

See `example.txt.sample` (rename to `.txt` to try it).
