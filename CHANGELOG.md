# Changelog

Releases are tagged `vX.Y.Z`. `v0.1.x` is internal testing; `v1.0.0` is the first pilot release.

## Unreleased

### Platform

- A family's messages are answered in the order they were sent, even when their webhooks are picked up out of order.
- The GitHub checks run with a read-only token and use actions pinned to exact versions.
- The code slip marks its Urdu and Punjabi text with their language, so screen readers read it correctly.
- Voice notes are on by default after consent; the sign-up question about voice notes is removed.
- The staff portal no longer exports patient data: the study and Audit Log CSV downloads, their
  permissions and the study codes are removed. The Audit Log shows case numbers and family references only.
- The Patient Registry shows how many numbers are registered and labels its default list
  "Needs action or registered today".

## 0.1.1 (2026-12-29)

### Platform

- Notice headings are sent in the family's language, and the code slip is redone.
- Punjabi as a third language, with new recordings in English, Urdu and Punjabi.
- Families in a check are told before an update stops the chatbots.
- Study consent is asked separately from the chatbot's consent.
- System status shows which chatbots are not working.
- Help is cut down to the tasks that have a video.

### Paediatrics

- Temperature is asked before fever, and updated questions on vomiting. The new wording awaits clinical review.
- Updated emergency words.
- Children outside 2 to 59 months cannot be registered.

## 0.1.0 (2026-12-27)

- First release on Shalamar's server.
