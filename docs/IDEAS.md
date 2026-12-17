# Future ideas

Things we'd like DualHealth to do one day. **None of this is promised or scheduled.** An idea here is a direction,
not a feature: it moves to a release only once it can be done honestly, measured rather than guessed, and tested on
real hardware.

What DualHealth can't do today is in [LIMITATIONS.md](LIMITATIONS.md). Have an idea of your own?
[Open an issue](https://github.com/mihmihhhh/DualHealth/issues) and say what you'd use it for.

Each idea carries one tag:

- **Idea**: worth doing, not started.
- **Exploring**: being looked into; nothing is built yet.
- **Planned**: decided, and waiting for a release.

When an idea ships, move it to the "Shipped" list at the end rather than deleting it.

---

## Universal health checker: every controller, genuine or not

**Idea.** Today DualHealth checks the Sony DualSense only. The aim is a health check for any gamepad that plugs into
a computer: DualShock 4, Xbox, Switch Pro, 8BitDo and other third-party pads, and the cheap look-alikes ("knock-offs")
that copy a well-known controller.

What a universal check could cover on any pad:

- stick drift, dead zones and how round the stick's reach is;
- buttons that double-press, stick or never register;
- triggers: their full travel, and whether they reach the end;
- connection quality over USB and Bluetooth (dropped and late reports);
- battery, where the controller reports it.

What stays specific to each controller (rumble, adaptive triggers, lights, speaker, motion sensors, permanent
calibration) would come in only where that controller's protocol is known.

Open questions:

- **One generic check or one per controller?** A generic check reads what the operating system already exposes for
  any gamepad. It works everywhere but sees less. A per-controller check sees more but takes work for each model.
- **Knock-offs.** Clones often claim to be the original controller but don't behave like it: different reports,
  missing features, odd timing. The useful promise is "this pad behaves differently from a genuine one in these ways"
  rather than a verdict of "fake". A wrong verdict would be unfair to the person who owns the pad.
- **Hardware to test on.** Every new controller has to be checked against a real one, including a known-good one and
  a known-worn one, before its numbers are trusted.

---

## Automatic updates

**Idea.** Today the app can tell you a new version is out, but you download and install it yourself. Later it could
update itself (for example with Sparkle on the Mac), or this stops being needed if the app goes to the App Store or the
Microsoft Store. Suggested in [issue #5](https://github.com/mihmihhhh/DualHealth/issues/5).

Open question: self-updating needs the downloads to be signed, so it probably waits for paid Apple and Microsoft
certificates.

---

## Shipped

Ideas that made it into a release.

- **Backup & sync**: a backup copy in your own iCloud Drive or OneDrive, off by default (0.1.4).
- **Update notice**: an optional notice when a new version is out, off by default (0.1.4).
